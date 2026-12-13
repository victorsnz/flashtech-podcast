(function () {
  "use strict";
  document.documentElement.classList.add("js");

  var root = document.querySelector("[data-player]");
  if (!root) {
    initCopy();
    initTranscriptSearch(document);
    initTranscriptToggle(document);
    initDetailsMq();
    return;
  }

  var audio = root.querySelector("audio");
  var playBtns = document.querySelectorAll("[data-play]");
  var speedBtn = root.querySelector("[data-speed]");
  var prevBtn = root.querySelector("[data-prev-chapter]");
  var nextBtn = root.querySelector("[data-next-chapter]");
  var track = root.querySelector("[data-track]");
  var fill = root.querySelector("[data-fill]");
  var knob = root.querySelector("[data-knob]");
  var timeCur = root.querySelector("[data-time-cur]");
  var timeDur = root.querySelector("[data-time-dur]");
  var nowEls = document.querySelectorAll("[data-now-chapter]");
  var chapterItems = Array.prototype.slice.call(document.querySelectorAll("[data-chapter]"));
  var mini = document.querySelector("[data-mini-bar]");
  var hero = document.querySelector(".hero");
  var speeds = [1, 1.25, 1.5, 2];
  var speedIdx = 0;
  var chapters = chapterItems.map(function (el, i) {
    return {
      el: el,
      start: parseFloat(el.getAttribute("data-start") || "0"),
      title: el.getAttribute("data-title") || ("Capítulo " + (i + 1)),
      index: i,
    };
  });

  function fmt(t) {
    if (!isFinite(t) || t < 0) t = 0;
    var total = Math.floor(t);
    var m = Math.floor(total / 60);
    var s = total % 60;
    return m + ":" + String(s).padStart(2, "0");
  }

  function currentChapterIndex(t) {
    if (!chapters.length) return -1;
    var idx = 0;
    for (var i = 0; i < chapters.length; i++) {
      if (t >= chapters[i].start) idx = i;
      else break;
    }
    return idx;
  }

  function setNow(idx) {
    if (idx < 0 || !chapters.length) {
      nowEls.forEach(function (el) {
        el.textContent = "";
      });
      return;
    }
    var label =
      "Capítulo " +
      (idx + 1) +
      " de " +
      chapters.length +
      " · " +
      chapters[idx].title;
    nowEls.forEach(function (el) {
      el.innerHTML =
        "Capítulo " +
        (idx + 1) +
        " de " +
        chapters.length +
        " · <b></b>";
      var b = el.querySelector("b");
      if (b) b.textContent = chapters[idx].title;
      else el.textContent = label;
    });
    chapterItems.forEach(function (el, i) {
      var on = i === idx;
      el.classList.toggle("is-current", on);
      if (on) el.setAttribute("aria-current", "true");
      else el.removeAttribute("aria-current");
    });
  }

  function syncProgress() {
    var dur = audio.duration || 0;
    var cur = audio.currentTime || 0;
    var pct = dur > 0 ? (cur / dur) * 100 : 0;
    if (fill) fill.style.width = pct + "%";
    if (knob) knob.style.left = pct + "%";
    if (track) {
      track.setAttribute("aria-valuenow", String(Math.floor(cur)));
      track.setAttribute("aria-valuemax", String(Math.floor(dur) || 0));
    }
    if (timeCur) timeCur.textContent = fmt(cur);
    if (timeDur && isFinite(dur)) timeDur.textContent = fmt(dur);
    setNow(currentChapterIndex(cur));
  }

  function setPlaying(on) {
    playBtns.forEach(function (btn) {
      btn.setAttribute("aria-pressed", on ? "true" : "false");
      btn.setAttribute("aria-label", on ? "Pausar" : "Reproducir");
    });
  }

  playBtns.forEach(function (btn) {
    btn.addEventListener("click", function () {
      if (audio.paused) audio.play();
      else audio.pause();
    });
  });

  audio.addEventListener("play", function () {
    setPlaying(true);
  });
  audio.addEventListener("pause", function () {
    setPlaying(false);
  });
  audio.addEventListener("timeupdate", syncProgress);
  audio.addEventListener("loadedmetadata", syncProgress);
  audio.addEventListener("durationchange", syncProgress);

  if (speedBtn) {
    speedBtn.addEventListener("click", function () {
      speedIdx = (speedIdx + 1) % speeds.length;
      audio.playbackRate = speeds[speedIdx];
      var label = String(speeds[speedIdx]).replace(".", ",") + "×";
      speedBtn.textContent = label;
      speedBtn.setAttribute("aria-label", "Velocidad " + label);
    });
  }

  function seekChapter(delta) {
    if (!chapters.length) return;
    var idx = currentChapterIndex(audio.currentTime || 0);
    var next = Math.max(0, Math.min(chapters.length - 1, idx + delta));
    if (delta < 0 && (audio.currentTime || 0) - chapters[idx].start > 2) {
      next = idx;
    }
    audio.currentTime = chapters[next].start;
    if (audio.paused) audio.play();
  }

  if (prevBtn) prevBtn.addEventListener("click", function () { seekChapter(-1); });
  if (nextBtn) nextBtn.addEventListener("click", function () { seekChapter(1); });

  chapterItems.forEach(function (el) {
    var btn = el.querySelector("[data-seek]");
    if (!btn) return;
    btn.addEventListener("click", function (ev) {
      ev.preventDefault();
      var t = parseFloat(el.getAttribute("data-start") || "0");
      audio.currentTime = t;
      if (audio.paused) audio.play();
    });
  });

  document.querySelectorAll("[data-seek-time]").forEach(function (btn) {
    btn.addEventListener("click", function (ev) {
      ev.preventDefault();
      var t = parseFloat(btn.getAttribute("data-seek-time") || "0");
      if (!isFinite(t)) return;
      audio.currentTime = t;
      if (audio.paused) audio.play();
    });
  });

  function seekFromClientX(clientX) {
    if (!track || !audio.duration) return;
    var rect = track.getBoundingClientRect();
    var ratio = Math.min(1, Math.max(0, (clientX - rect.left) / rect.width));
    audio.currentTime = ratio * audio.duration;
  }

  if (track) {
    track.addEventListener("click", function (ev) {
      seekFromClientX(ev.clientX);
    });
    track.addEventListener("keydown", function (ev) {
      var step = ev.shiftKey ? 15 : 5;
      if (ev.key === "ArrowLeft" || ev.key === "ArrowDown") {
        ev.preventDefault();
        audio.currentTime = Math.max(0, (audio.currentTime || 0) - step);
      } else if (ev.key === "ArrowRight" || ev.key === "ArrowUp") {
        ev.preventDefault();
        audio.currentTime = Math.min(audio.duration || 0, (audio.currentTime || 0) + step);
      } else if (ev.key === "Home") {
        ev.preventDefault();
        audio.currentTime = 0;
      } else if (ev.key === "End") {
        ev.preventDefault();
        audio.currentTime = audio.duration || 0;
      }
    });
  }

  if (mini && hero) {
    var updateMini = function () {
      var past = hero.getBoundingClientRect().bottom < 0;
      mini.classList.toggle("is-visible", past);
    };
    updateMini();
    window.addEventListener("scroll", updateMini, { passive: true });
    window.addEventListener("resize", updateMini);
  }

  // hash #t= for no-js / deep links
  function applyHash() {
    var m = /[#&]t=([\d.]+)/.exec(location.hash || "");
    if (!m) return;
    var t = parseFloat(m[1]);
    if (!isFinite(t)) return;
    var go = function () {
      audio.currentTime = t;
    };
    if (audio.readyState >= 1) go();
    else audio.addEventListener("loadedmetadata", go, { once: true });
  }
  applyHash();
  window.addEventListener("hashchange", applyHash);

  syncProgress();
  initCopy();
  initTranscriptSearch(document);
  initTranscriptToggle(document);
  initDetailsMq();

  function initCopy() {
    document.querySelectorAll("[data-copy]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var text = btn.getAttribute("data-copy") || "";
        var status = btn.parentElement && btn.parentElement.querySelector("[data-copy-status]");
        var done = function () {
          if (status) status.textContent = "Copiado";
          btn.setAttribute("aria-label", "Copiado");
          setTimeout(function () {
            if (status) status.textContent = "";
            btn.setAttribute("aria-label", "Copiar dirección del feed RSS");
          }, 2000);
        };
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(text).then(done).catch(function () {
            fallbackCopy(text, done);
          });
        } else {
          fallbackCopy(text, done);
        }
      });
    });
  }

  function fallbackCopy(text, done) {
    var ta = document.createElement("textarea");
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    try {
      document.execCommand("copy");
      done();
    } catch (e) {}
    document.body.removeChild(ta);
  }

  function initTranscriptSearch(scope) {
    var input = scope.querySelector("[data-transcript-search]");
    var count = scope.querySelector("[data-transcript-count]");
    var paras = scope.querySelectorAll("[data-transcript-body] p");
    if (!input || !paras.length) return;

    var originals = Array.prototype.map.call(paras, function (p) {
      return p.innerHTML;
    });

    function escapeRe(s) {
      return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    }

    input.addEventListener("input", function () {
      var q = input.value.trim();
      var total = 0;
      paras.forEach(function (p, i) {
        p.innerHTML = originals[i];
        if (!q) return;
        var timeBtn = p.querySelector(".tr-time, a.tr-time");
        var timeHtml = timeBtn ? timeBtn.outerHTML : "";
        var textNode = p.cloneNode(true);
        if (timeBtn) {
          var tb = textNode.querySelector(".tr-time, a.tr-time");
          if (tb) tb.remove();
        }
        var plain = textNode.textContent || "";
        var re = new RegExp(escapeRe(q), "gi");
        var matches = plain.match(re);
        if (matches) total += matches.length;
        var marked = plain.replace(re, function (m) {
          return "<mark>" + m + "</mark>";
        });
        p.innerHTML = timeHtml + marked;
      });
      if (count) {
        if (!q) count.textContent = "";
        else if (total === 1) count.textContent = "1 coincidencia";
        else count.textContent = total + " coincidencias";
      }
    });
  }

  function initTranscriptToggle(scope) {
    var body = scope.querySelector("[data-transcript-body]");
    var btn = scope.querySelector("[data-transcript-more]");
    if (!body || !btn) return;
    var collapsed = true;
    body.classList.add("is-collapsed");
    btn.addEventListener("click", function () {
      collapsed = !collapsed;
      body.classList.toggle("is-collapsed", collapsed);
      btn.textContent = collapsed ? "Ver transcripción completa ▾" : "Ver menos ▴";
    });
  }

  function initDetailsMq() {
    var details = document.querySelector("details.transcript");
    if (!details || !window.matchMedia) return;
    var mq = window.matchMedia("(min-width: 641px)");
    var apply = function () {
      if (mq.matches) details.setAttribute("open", "");
      else details.removeAttribute("open");
    };
    apply();
    if (mq.addEventListener) mq.addEventListener("change", apply);
    else if (mq.addListener) mq.addListener(apply);
  }

  // re-bind helpers for early return path — already defined above when root exists
  window.__flashtechInitCopy = initCopy;
})();
