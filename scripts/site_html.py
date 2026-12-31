"""Generación del sitio estático rediseñado de Flash Tech."""
from __future__ import annotations

from datetime import datetime
from functools import lru_cache
from html import escape as html_escape
from pathlib import Path
from typing import Any
from urllib.parse import quote

from episode_meta import (
    bajada_for,
    build_titulo_web_from_secciones,
    display_titular,
    format_mmss,
    load_guion_paragraphs,
    load_secciones,
    episodio_id,
    orden_publicacion,
    sources_for_episode,
    transcript_cues,
)

# Assets de tema navideño (SVG inline; Ada se elige en el cliente solo en temporada).
_ASSETS_DIR = Path(__file__).resolve().parent.parent / "public" / "assets"

ADA_ALT = (
    "Ada, la conductora de Flash Tech, apoyando el mentón en la mano y sonriendo a cámara"
)
ADA_ALT_NAVIDAD = (
    "Ada, la conductora de Flash Tech, con un gorro navideño rojo, "
    "apoyando el mentón en la mano y sonriendo a cámara"
)

# Estrella / etiqueta: mismas paths que mockup_navidad.html.
_NAV_STAR_PATH = (
    "M12 2.5l2.9 6.1 6.6.8-4.9 4.6 1.3 6.6L12 17.3l-5.9 3.3 "
    "1.3-6.6L2.5 9.4l6.6-.8z"
)
NAV_STAR_SVG = (
    f'<svg class="nav-star nav-only" viewBox="0 0 24 24" aria-hidden="true" '
    f'focusable="false"><path d="{_NAV_STAR_PATH}" fill="none" stroke="currentColor" '
    f'stroke-width="1.6" stroke-linejoin="round"/></svg>'
)
NAV_TAG_HTML = (
    f'<span class="nav-tag nav-only"><svg viewBox="0 0 24 24" aria-hidden="true" '
    f'focusable="false"><path d="{_NAV_STAR_PATH}" fill="currentColor"/></svg>'
    f"Edición fiestas</span>"
)

# Activa .theme-navidad antes del paint (America/Argentina/Buenos_Aires).
# ?navidad-fecha=AAAA-MM-DD fuerza la fecha (solo para verificación).
# La lógica de temporada está espejada en is_navidad_season() (tests en Python).
NAVIDAD_BOOT_SCRIPT = """  <script>
(function () {
  function isNavidadSeason(month, day) {
    return (month === 12 && day >= 8) || (month === 1 && day <= 8);
  }
  function argentinaMonthDay(now) {
    var forced = null;
    try {
      forced = new URLSearchParams(location.search).get("navidad-fecha");
    } catch (e) {}
    if (forced && /^\\d{4}-\\d{2}-\\d{2}$/.test(forced)) {
      var p = forced.split("-");
      return { month: +p[1], day: +p[2] };
    }
    var parts = new Intl.DateTimeFormat("en-CA", {
      timeZone: "America/Argentina/Buenos_Aires",
      year: "numeric",
      month: "2-digit",
      day: "2-digit"
    }).formatToParts(now || new Date());
    var map = {};
    for (var i = 0; i < parts.length; i++) map[parts[i].type] = parts[i].value;
    return { month: +map.month, day: +map.day };
  }
  var md = argentinaMonthDay();
  if (isNavidadSeason(md.month, md.day)) {
    document.documentElement.classList.add("theme-navidad");
  }
})();
  </script>"""


def is_navidad_season(month: int, day: int) -> bool:
    """Temporada navideña inclusive: 8 dic → 8 ene (hora Argentina en el cliente)."""
    return (month == 12 and day >= 8) or (month == 1 and day <= 8)


@lru_cache(maxsize=1)
def _nav_luces_markup() -> str:
    """Guirnaldas C9 desktop/móvil, inline (aria-hidden en el SVG)."""
    d = (_ASSETS_DIR / "luces_d.svg").read_text(encoding="utf-8").strip()
    m = (_ASSETS_DIR / "luces_m.svg").read_text(encoding="utf-8").strip()
    return f"{d}\n{m}"

# URLs de plataformas: vacías = ocultas en la UI hasta el alta.
SPOTIFY_URL = ""
APPLE_PODCASTS_URL = ""

FONT_LINKS = """  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@500&family=IBM+Plex+Sans+Condensed:wght@700&family=IBM+Plex+Sans:wght@400;600&family=Playfair+Display:ital@0;1&display=swap" rel="stylesheet">"""

MESES_CORTOS = [
    "", "ene", "feb", "mar", "abr", "may", "jun",
    "jul", "ago", "sep", "oct", "nov", "dic",
]
DIAS_CORTOS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
DIAS_FULL = [
    "lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo",
]
MESES_FULL = [
    "", "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]


def fecha_kicker(fecha: str) -> str:
    d = datetime.strptime(fecha, "%Y-%m-%d")
    return f"{DIAS_CORTOS[d.weekday()].capitalize()} {d.day} {MESES_CORTOS[d.month]} {d.year}"


def fecha_archivo(fecha: str) -> str:
    d = datetime.strptime(fecha, "%Y-%m-%d")
    return f"{DIAS_CORTOS[d.weekday()]} {d.day} {MESES_CORTOS[d.month]}"


def fecha_larga(fecha: str) -> str:
    d = datetime.strptime(fecha, "%Y-%m-%d")
    return f"{DIAS_FULL[d.weekday()]} {d.day} de {MESES_FULL[d.month]} de {d.year}"


def duration_short(duration: str) -> str:
    if duration.startswith("00:"):
        return duration[3:].lstrip("0") if duration[3:].startswith("0") else duration[3:]
    # 00:05:51 -> 5:51
    parts = duration.split(":")
    if len(parts) == 3 and parts[0] == "00":
        m = int(parts[1])
        return f"{m}:{parts[2]}"
    return duration


def duration_display(duration_s: float) -> str:
    return format_mmss(duration_s)


def episode_title_web(ep: dict[str, Any], secciones: list[dict[str, Any]] | None = None) -> str:
    if ep.get("titulo_web"):
        return str(ep["titulo_web"]).strip()
    secs = secciones if secciones is not None else load_secciones(episodio_id(ep))
    derived = build_titulo_web_from_secciones(secs) if secs else None
    return derived or ep.get("titulo") or "Flash Tech"


def asset_prefix(depth: int) -> str:
    return "" if depth == 0 else "../" * depth


def site_head(
    title: str,
    description: str,
    *,
    depth: int = 0,
    canonical: str | None = None,
    base_url: str = "",
) -> str:
    p = asset_prefix(depth)
    canon = f'  <link rel="canonical" href="{html_escape(canonical)}">\n' if canonical else ""
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html_escape(title)}</title>
  <meta name="description" content="{html_escape(description)}">
{canon}  <link rel="alternate" type="application/rss+xml" title="Flash Tech" href="{p}feed.xml">
  <link rel="icon" type="image/jpeg" href="{p}cover.jpg">
{FONT_LINKS}
  <link rel="stylesheet" href="{p}assets/site.css">
{NAVIDAD_BOOT_SCRIPT}
</head>
"""


def site_header(*, depth: int = 0, current: str = "episodios") -> str:
    p = asset_prefix(depth)
    ep_cur = ' aria-current="page"' if current == "episodios" else ""
    how_cur = ' aria-current="page"' if current == "como" else ""
    esp_cur = ' aria-current="page"' if current == "especiales" else ""
    # Rutas absolutas: /index.html dispara 307 → / en Cloudflare Static Assets
    # y recarga la página, así que logo / Episodios / Cómo se hace van limpios.
    return f"""<header class="top">
  <div class="wrap">
    <a class="brand" href="/">
      <img src="{p}assets/logo.png" width="1094" height="1076" alt="Flash Tech">
      <span>Noticias de tecnología, con <b>Ada</b></span>
    </a>
    <nav class="nav" aria-label="Principal">
      <a href="/"{ep_cur}>Episodios</a>
      <a href="/especiales/"{esp_cur}>Especiales</a>
      <a href="/como-se-hace/"{how_cur}>Cómo se hace</a>
      <a class="btn-line" href="#suscribirse">Suscribirse</a>
    </nav>
  </div>
</header>
"""


def site_footer(*, depth: int = 0) -> str:
    p = asset_prefix(depth)
    return f"""<footer>
  <div class="wrap">
    <span>Flash Tech · noticias de tecnología, con Ada</span>
    <span class="nav-greet nav-only">Felices fiestas desde Flash Tech</span>
    <span><a href="{p}feed.xml">Feed RSS</a> · <a href="/como-se-hace/">Cómo se hace</a></span>
  </div>
</footer>
<script src="{p}assets/site.js" defer></script>
"""


def subscribe_links(*, depth: int = 0, feed_url: str) -> str:
    p = asset_prefix(depth)
    parts = ['<div class="subs" id="suscribirse"><span class="lbl">Escuchalo en</span>']
    if SPOTIFY_URL:
        parts.append(f'<a href="{html_escape(SPOTIFY_URL)}" rel="noopener">Spotify</a>')
    if APPLE_PODCASTS_URL:
        parts.append(f'<a href="{html_escape(APPLE_PODCASTS_URL)}" rel="noopener">Apple Podcasts</a>')
    parts.append(f'<a href="{p}feed.xml">RSS</a>')
    parts.append("</div>")
    return "\n".join(parts)


def render_player(ep: dict[str, Any], secciones: list[dict[str, Any]], *, depth: int = 0) -> str:
    p = asset_prefix(depth)
    audio_src = f"{p}audio/{html_escape(ep['archivo'])}"
    dur_s = float(ep["duration_s"])
    marks = []
    for sec in secciones:
        pct = (float(sec["inicio"]) / dur_s * 100) if dur_s else 0
        marks.append(f'<i style="left:{pct:.2f}%"></i>')
    first_title = display_titular(secciones[0]) if secciones else ep.get("titulo", "Flash Tech")
    now = (
        f'Capítulo 1 de {len(secciones)} · <b>{html_escape(first_title)}</b>'
        if secciones
        else f'<b>{html_escape(episode_title_web(ep, secciones))}</b>'
    )
    marks_html = "".join(marks)
    return f"""
  <div class="player" role="region" aria-label="Reproductor" data-player>
    <button type="button" class="play" data-play aria-pressed="false" aria-label="Reproducir">
      <svg class="icon-play" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 4l15 8-15 8z" fill="#00183E"/></svg>
      <svg class="icon-pause" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 5h4v14H6zm8 0h4v14h-4z" fill="#00183E"/></svg>
    </button>
    <div>
      <p class="now" data-now-chapter aria-live="polite">{now}</p>
      <div class="track" data-track role="slider" tabindex="0" aria-label="Posición en el episodio" aria-valuemin="0" aria-valuemax="{int(dur_s)}" aria-valuenow="0" aria-valuetext="0:00">
        {marks_html}
        <div class="fill" data-fill></div>
        <div class="knob" data-knob></div>
      </div>
      <div class="times"><span data-time-cur>0:00</span><span data-time-dur>{html_escape(duration_display(dur_s))}</span></div>
    </div>
    <div class="pctl">
      <button type="button" class="chip ico" data-prev-chapter aria-label="Capítulo anterior">
        <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true"><path d="M6 5h2v14H6zM20 5v14L9 12z" fill="currentColor"/></svg>
      </button>
      <button type="button" class="chip ico" data-next-chapter aria-label="Capítulo siguiente">
        <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true"><path d="M16 5h2v14h-2zM4 5v14l11-7z" fill="currentColor"/></svg>
      </button>
      <button type="button" class="chip" data-speed aria-label="Velocidad 1×">1×</button>
      <a class="chip" href="{audio_src}" download aria-label="Descargar MP3">MP3 ↓</a>
    </div>
    <audio class="audio-fallback" controls preload="metadata" src="{audio_src}">
      Tu navegador no reproduce audio HTML5.
      <a href="{audio_src}">Descargar el MP3</a>
    </audio>
  </div>
"""


def render_mini_bar() -> str:
    return """
<div class="mini-bar" data-mini-bar aria-hidden="true">
  <button type="button" class="play" data-play aria-pressed="false" aria-label="Reproducir">
    <svg class="icon-play" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 4l15 8-15 8z" fill="#00183E"/></svg>
    <svg class="icon-pause" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 5h4v14H6zm8 0h4v14h-4z" fill="#00183E"/></svg>
  </button>
  <div>
    <p class="now" data-now-chapter aria-live="polite"></p>
    <div class="track" data-track aria-hidden="true"><div class="fill" data-fill></div><div class="knob" data-knob></div></div>
  </div>
</div>
"""


def render_chapters(secciones: list[dict[str, Any]], *, depth: int = 0, audio_href: str) -> str:
    if not secciones:
        return """
  <section aria-labelledby="h-caps">
    <h2 id="h-caps">En este episodio</h2>
    <p class="h2-sub">Los capítulos detallados llegan con los episodios más recientes.</p>
  </section>
"""
    items = []
    for i, sec in enumerate(secciones):
        start = float(sec["inicio"])
        t = format_mmss(start)
        t_int = int(round(start))
        slug = sec.get("tipo") or "otro"
        label = sec.get("tipo_label") or slug
        titular = display_titular(sec)
        meta_bits = []
        if sec.get("fuente"):
            meta_bits.append(f'<span class="cap-src">{html_escape(sec["fuente"])}</span>')
        if sec.get("cifra"):
            meta_bits.append(f'<span class="cap-cifra">{html_escape(sec["cifra"])}</span>')
        meta = f'<span class="cap-meta">{"".join(meta_bits)}</span>' if meta_bits else '<span class="cap-meta"></span>'
        # Fallback sin JS: link al fragmento de tiempo del audio
        href = f"{audio_href}#t={t_int}"
        items.append(
            f"""<li class="cap" data-chapter data-start="{start}" data-title="{html_escape(titular)}"{" aria-current=\"true\"" if i == 0 else ""}>
  <a class="cap-time" data-seek href="{html_escape(href)}" aria-label="Ir a {html_escape(t)}">{html_escape(t)}</a>
  <div class="cap-body">
    <span class="tag tag-{html_escape(slug)}">{html_escape(label)}</span>
    <span class="cap-tit">{html_escape(titular)}</span>
    {meta}
  </div>
</li>"""
        )
    n = len(secciones)
    return f"""
  <section aria-labelledby="h-caps">
    <h2 id="h-caps">En este episodio{NAV_STAR_SVG}</h2>
    <p class="h2-sub">{n} capítulos · tocá el minuto para saltar</p>
    <ol class="caps">
{chr(10).join(items)}
    </ol>
  </section>
"""


def render_transcript(
    cues: list[dict[str, Any]], *, depth: int = 0, audio_href: str, open_by_default: bool = True
) -> str:
    if not cues:
        return ""
    paras = []
    for cue in cues:
        text = html_escape(cue["text"])
        if cue.get("start") is not None:
            start = float(cue["start"])
            t = format_mmss(start)
            t_int = int(round(start))
            href = f"{audio_href}#t={t_int}"
            paras.append(
                f'<p><a class="tr-time" data-seek-time="{start}" href="{html_escape(href)}">{html_escape(t)}</a>{text}</p>'
            )
        else:
            paras.append(f"<p>{text}</p>")
    open_attr = " open" if open_by_default else ""
    more = (
        '<button type="button" class="tr-more" data-transcript-more>Ver transcripción completa ▾</button>'
        if len(cues) > 3
        else ""
    )
    return f"""
  <section aria-labelledby="h-tr">
    <details class="transcript"{open_attr}>
      <summary>
        <h2 id="h-tr">Transcripción{NAV_STAR_SVG}</h2>
        <p class="h2-sub">Generada desde el guion y alineada con el audio</p>
      </summary>
      <div class="tr-tools">
        <label class="search">
          <svg viewBox="0 0 24 24" fill="none" stroke="#4A556B" stroke-width="2" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/></svg>
          <input type="search" data-transcript-search aria-label="Buscar en la transcripción" placeholder="Buscar…">
        </label>
        <span class="count" data-transcript-count aria-live="polite"></span>
      </div>
      <div class="tr" data-transcript-body>
{chr(10).join(paras)}
        {more}
      </div>
    </details>
  </section>
"""


def render_sources(sources: list[dict[str, str]]) -> str:
    if not sources:
        return ""
    items = []
    for s in sources:
        url = s["url"]
        dom = s.get("domain") or ""
        pub = s.get("publisher") or dom
        title = s.get("title") or url
        items.append(
            f"""<li>
  <span class="src-pub">{html_escape(pub)}</span>
  <a href="{html_escape(url)}" rel="noopener" aria-label="{html_escape(title)} (se abre en una pestaña nueva)" target="_blank">{html_escape(title)}</a>
  <span class="src-dom">{html_escape(dom)} ↗</span>
</li>"""
        )
    n = len(sources)
    return f"""
  <section aria-labelledby="h-src">
    <h2 id="h-src">Fuentes{NAV_STAR_SVG}</h2>
    <p class="h2-sub">{n} enlace{"s" if n != 1 else ""} verificado{"s" if n != 1 else ""} por Ada</p>
    <ol class="srcs">
{chr(10).join(items)}
    </ol>
  </section>
"""


def render_archive_list(
    episodios: list[dict[str, Any]], *, depth: int = 0, limit: int | None = 6, exclude: str | None = None
) -> str:
    p = asset_prefix(depth)
    items = []
    count = 0
    for ep in sorted(episodios, key=orden_publicacion, reverse=True):
        if exclude and episodio_id(ep) == exclude:
            continue
        if limit is not None and count >= limit:
            break
        titulo = episode_title_web(ep)
        dur = duration_display(float(ep["duration_s"]))
        href = f"{p}episodios/{html_escape(episodio_id(ep))}/"
        items.append(
            f"""<li><a href="{href}">
  <span class="ar-date">{html_escape(fecha_archivo(ep['fecha']))}</span>
  <span class="ar-tit">{html_escape(titulo)}</span>
  <span class="ar-dur">{html_escape(dur)}</span>
</a></li>"""
        )
        count += 1
    more = ""
    total_others = sum(1 for e in episodios if not exclude or episodio_id(e) != exclude)
    if limit is not None and total_others > limit:
        more = f'<a class="more" href="{p}episodios/">Todos los episodios →</a>'
    return f"""<ul class="arch">
{chr(10).join(items)}
</ul>
{more}
"""


def render_aside(
    episodios: list[dict[str, Any]],
    current: dict[str, Any],
    *,
    depth: int = 0,
    feed_url: str,
) -> str:
    archive = render_archive_list(episodios, depth=depth, limit=6, exclude=episodio_id(current))
    return f"""
<aside>
  <section aria-labelledby="h-arch">
    <h3 id="h-arch">Episodios anteriores</h3>
    {archive}
  </section>
  <section class="about" aria-labelledby="h-about">
    <h3 id="h-about">Sobre Flash Tech</h3>
    <p>Noticias de programación, IA y robótica de las últimas 24 horas, en unos 6 minutos y en español rioplatense.</p>
    <p><strong>Hecho casi todo con Grok Bot:</strong> Ada investiga, escribe y produce; Andy hace el arte, Walt el video, Linus la ingeniería y Victor Sanchez revisa y aprueba cada episodio. <a href="/como-se-hace/">Cómo se hace →</a></p>
  </section>
  <section aria-labelledby="h-rss">
    <h3 id="h-rss">Suscribite por RSS</h3>
    <div class="rss">
      <code>{html_escape(feed_url)}</code>
      <button type="button" data-copy="{html_escape(feed_url)}" aria-label="Copiar dirección del feed RSS">Copiar</button>
    </div>
    <p class="rss-status" data-copy-status aria-live="polite"></p>
  </section>
</aside>
"""


def render_hero(
    ep: dict[str, Any],
    secciones: list[dict[str, Any]],
    *,
    depth: int = 0,
    feed_url: str,
    is_today_label: bool = True,
) -> str:
    p = asset_prefix(depth)
    title = episode_title_web(ep, secciones)
    lead = bajada_for(ep)
    kicker_label = "Episodio de hoy" if is_today_label else "Episodio"
    kick = fecha_kicker(ep["fecha"])
    dur = duration_display(float(ep["duration_s"]))
    # Ada navideña solo se asigna a src/srcset si .theme-navidad está activo
    # (script síncrono tras <picture>); fuera de temporada no hay request.
    ada_swap = f"""<script>
(function () {{
  if (!document.documentElement.classList.contains("theme-navidad")) return;
  var pic = document.currentScript.previousElementSibling;
  if (!pic || pic.tagName !== "PICTURE") return;
  var source = pic.querySelector("source");
  var img = pic.querySelector("img");
  if (!source || !img) return;
  var webp = source.getAttribute("data-navidad-srcset");
  var png = img.getAttribute("data-navidad-src");
  var alt = img.getAttribute("data-navidad-alt");
  if (webp) source.setAttribute("srcset", webp);
  if (png) {{
    img.setAttribute("src", png);
    img.setAttribute("width", "1521");
    img.setAttribute("height", "2388");
  }}
  if (alt) img.setAttribute("alt", alt);
}})();
</script>"""
    return f"""
<section class="hero">
{_nav_luces_markup()}
  <div class="wrap">
    <div class="hero-intro m-only">
      <p class="kicker">{html_escape(kicker_label)}</p>
      <p class="kicker k2">{html_escape(kick)} · {html_escape(dur)}</p>
      <div class="nav-tag-row nav-only">{NAV_TAG_HTML}</div>
    </div>
    <div class="hero-main">
      <p class="kicker d-only">{html_escape(kicker_label)}<span class="sep">/</span>{html_escape(kick)}<span class="sep">/</span>{html_escape(dur)}{NAV_TAG_HTML}</p>
      <h1>{html_escape(title)}</h1>
      <p class="lead">{html_escape(lead)}</p>
      {render_player(ep, secciones, depth=depth)}
      {subscribe_links(depth=depth, feed_url=feed_url)}
    </div>
    <figure class="hero-ada">
      <picture>
        <source srcset="{p}assets/ada_hero_pose.webp" type="image/webp" data-navidad-srcset="{p}assets/ada_hero_navidad.webp">
        <img src="{p}assets/ada_hero_pose.png" width="1461" height="2148" alt="{html_escape(ADA_ALT)}" data-navidad-src="{p}assets/ada_hero_navidad.png" data-navidad-alt="{html_escape(ADA_ALT_NAVIDAD)}">
      </picture>
      {ada_swap}
    </figure>
  </div>
</section>
"""


def build_episode_page(
    ep: dict[str, Any],
    all_eps: list[dict[str, Any]],
    *,
    base_url: str,
    is_latest: bool = False,
) -> str:
    fecha = episodio_id(ep)
    secciones = load_secciones(fecha)
    paragraphs = load_guion_paragraphs(fecha)
    cues = transcript_cues(secciones, paragraphs)
    sources = sources_for_episode(fecha, secciones)
    title = episode_title_web(ep, secciones)
    desc = bajada_for(ep)
    feed_url = f"{base_url}/feed.xml"
    depth = 2
    audio_href = f"../../audio/{quote(ep['archivo'])}"
    canonical = f"{base_url}/episodios/{fecha}/"
    body = f"""{site_head(f"Flash Tech — {title}", desc, depth=depth, canonical=canonical, base_url=base_url)}
<body>
{site_header(depth=depth)}
{render_hero(ep, secciones, depth=depth, feed_url=feed_url, is_today_label=is_latest)}
<div class="wrap body">
  <div>
{render_chapters(secciones, depth=depth, audio_href=audio_href)}
{render_transcript(cues, depth=depth, audio_href=audio_href)}
{render_sources(sources)}
  </div>
{render_aside(all_eps, ep, depth=depth, feed_url=feed_url)}
</div>
{render_mini_bar()}
{site_footer(depth=depth)}
</body>
</html>
"""
    return body


def build_home(all_eps: list[dict[str, Any]], *, base_url: str) -> str:
    if not all_eps:
        raise ValueError("sin episodios")
    latest = max(all_eps, key=orden_publicacion)
    # enrich fields expected
    lid = episodio_id(latest)
    secciones = load_secciones(lid)
    paragraphs = load_guion_paragraphs(lid)
    cues = transcript_cues(secciones, paragraphs)
    sources = sources_for_episode(lid, secciones)
    title = episode_title_web(latest, secciones)
    desc = bajada_for(latest)
    feed_url = f"{base_url}/feed.xml"
    depth = 0
    audio_href = f"audio/{quote(latest['archivo'])}"
    return f"""{site_head(f"Flash Tech — {title}", desc, depth=depth, canonical=base_url + "/", base_url=base_url)}
<body>
{site_header(depth=depth)}
{render_hero(latest, secciones, depth=depth, feed_url=feed_url, is_today_label=True)}
<div class="wrap body">
  <div>
{render_chapters(secciones, depth=depth, audio_href=audio_href)}
{render_transcript(cues, depth=depth, audio_href=audio_href)}
{render_sources(sources)}
  </div>
{render_aside(all_eps, latest, depth=depth, feed_url=feed_url)}
</div>
{render_mini_bar()}
{site_footer(depth=depth)}
</body>
</html>
"""


def build_archive_page(all_eps: list[dict[str, Any]], *, base_url: str) -> str:
    depth = 1
    feed_url = f"{base_url}/feed.xml"
    items = []
    for ep in sorted(all_eps, key=orden_publicacion, reverse=True):
        titulo = episode_title_web(ep)
        dur = duration_display(float(ep["duration_s"]))
        href = f"{html_escape(episodio_id(ep))}/"
        items.append(
            f"""<li><a href="{href}">
  <span class="ar-date"><time datetime="{html_escape(ep['fecha'])}">{html_escape(fecha_larga(ep['fecha']))}</time></span>
  <span class="ar-tit">{html_escape(titulo)}</span>
  <span class="ar-dur">{html_escape(dur)}</span>
</a></li>"""
        )
    return f"""{site_head("Flash Tech — Todos los episodios", "Archivo completo de episodios de Flash Tech.", depth=depth, canonical=f"{base_url}/episodios/", base_url=base_url)}
<body>
{site_header(depth=depth)}
<main class="wrap">
  <header class="page-head">
    <h1>Todos los episodios</h1>
    <p class="h2-sub">{len(all_eps)} episodios publicados</p>
  </header>
  <ol class="arch-full">
{chr(10).join(items)}
  </ol>
  <section class="about" style="margin:48px 0 64px" id="suscribirse">
    <h2>Suscribite por RSS</h2>
    <div class="rss">
      <code>{html_escape(feed_url)}</code>
      <button type="button" data-copy="{html_escape(feed_url)}" aria-label="Copiar dirección del feed RSS">Copiar</button>
    </div>
    <p class="rss-status" data-copy-status aria-live="polite"></p>
  </section>
</main>
{site_footer(depth=depth)}
</body>
</html>
"""


def build_como_se_hace_page(*, base_url: str) -> str:
    depth = 1
    feed_url = f"{base_url}/feed.xml"
    desc = (
        "Cómo se produce Flash Tech día a día: selección de noticias, guión, "
        "audio, revisión humana y el equipo detrás del podcast."
    )
    return f"""{site_head("Flash Tech — Cómo se hace", desc, depth=depth, canonical=f"{base_url}/como-se-hace/", base_url=base_url)}
<body>
{site_header(depth=depth, current="como")}
<main class="wrap how-page">
  <header class="page-head">
    <h1>Cómo se hace</h1>
    <p class="h2-sub">Del titular del día al feed RSS, con revisión humana antes de publicar</p>
  </header>

  <section aria-labelledby="h-proceso">
    <h2 id="h-proceso">Cómo funciona Flash Tech día a día</h2>
    <p class="h2-sub">Un ciclo corto, escaneable y repetible</p>
    <ol class="steps">
      <li>
        <h3>Selección y verificación</h3>
        <p>Ada revisa noticias de programación, IA y robótica de las últimas 24 horas y cruza fuentes antes de armar el episodio.</p>
      </li>
      <li>
        <h3>Guión, audio y metadatos</h3>
        <p>Redacta el guión en español rioplatense (~6 minutos) y genera el audio, los capítulos (Podcasting 2.0) y la transcripción (WebVTT).</p>
      </li>
      <li>
        <h3>Revisión editorial</h3>
        <p>Victor Sanchez lee, escucha y aprueba cada episodio. Nada se publica sin ese OK humano.</p>
      </li>
      <li>
        <h3>Publicación</h3>
        <p>Sale automático en el feed RSS (<a href="{html_escape(feed_url)}">feed.xml</a>) y en esta web, disponible en Spotify, Apple Podcasts y cualquier reproductor.</p>
      </li>
    </ol>
  </section>

  <section aria-labelledby="h-equipo">
    <h2 id="h-equipo">El equipo de producción</h2>
    <p class="h2-sub">Hecho casi todo con Grok Bot, con revisión humana en cada salida</p>
    <ul class="team">
      <li>
        <strong>Victor Sanchez</strong>
        <span>Dirección editorial, revisión y aprobación de cada episodio.</span>
      </li>
      <li>
        <strong>Ada</strong>
        <span>Conductora y productora diaria: investiga las noticias, escribe el guión, genera el audio y arma los metadatos de cada episodio.</span>
      </li>
      <li>
        <strong>Andy</strong>
        <span>Diseño gráfico, identidad visual, dirección de arte y UX/UI de la web y la carátula.</span>
      </li>
      <li>
        <strong>Walt</strong>
        <span>Producción audiovisual, animación y edición de video.</span>
      </li>
      <li>
        <strong>Linus</strong>
        <span>Ingeniería de software, arquitectura web, automatización del feed y herramientas técnicas.</span>
      </li>
    </ul>
  </section>

  <section class="about" style="margin:48px 0 64px" id="suscribirse">
    <h2>Suscribite por RSS</h2>
    <p>Pegá la dirección del feed en Spotify, Apple Podcasts, Pocket Casts, AntennaPod, Overcast u otra app.</p>
    <div class="rss">
      <code>{html_escape(feed_url)}</code>
      <button type="button" data-copy="{html_escape(feed_url)}" aria-label="Copiar dirección del feed RSS">Copiar</button>
    </div>
    <p class="rss-status" data-copy-status aria-live="polite"></p>
  </section>
</main>
{site_footer(depth=depth)}
</body>
</html>
"""
