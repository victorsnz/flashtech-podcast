/**
 * Routing tests for worker/flashtech.js.
 *
 * Emulates Workers Static Assets with html_handling=auto-trailing-slash:
 * fetching .../index.html returns 307 → .../, which must not re-enter a
 * Worker rewrite that asks for index.html again.
 */
import { describe, it } from "node:test";
import assert from "node:assert/strict";
import worker from "../worker/flashtech.js";

const ORIGIN = "https://flashtech.victorsnz.dev";

/** Fake ASSETS binding that mirrors auto-trailing-slash redirects. */
function fakeAssets(files = {}) {
  return {
    async fetch(input) {
      const req = input instanceof Request ? input : new Request(input);
      const url = new URL(req.url);
      let path = url.pathname;

      if (path.endsWith("/index.html")) {
        const canonical = path.slice(0, -"index.html".length);
        return new Response(null, {
          status: 307,
          headers: { Location: canonical },
        });
      }

      if (!path.endsWith("/") && files[`${path}/`] !== undefined) {
        return new Response(null, {
          status: 307,
          headers: { Location: `${path}/` },
        });
      }

      if (files[path] !== undefined) {
        const body = files[path];
        return new Response(body, {
          status: 200,
          headers: {
            "Content-Type": typeof body === "string" ? "text/html" : "application/octet-stream",
            "Content-Length": String(
              typeof body === "string" ? Buffer.byteLength(body) : body.byteLength
            ),
          },
        });
      }

      return new Response("not found", { status: 404 });
    },
  };
}

function envWith(files) {
  return { ASSETS: fakeAssets(files) };
}

async function followRedirects(path, env, { maxHops = 5 } = {}) {
  const hops = [];
  let current = path;
  for (let i = 0; i < maxHops; i++) {
    const res = await worker.fetch(new Request(`${ORIGIN}${current}`), env);
    hops.push({
      path: current,
      status: res.status,
      location: res.headers.get("Location"),
      contentType: res.headers.get("Content-Type"),
      body: res.status === 200 ? await res.text() : null,
    });
    if (res.status < 300 || res.status >= 400) return hops;
    const loc = res.headers.get("Location");
    if (!loc) return hops;
    current = new URL(loc, ORIGIN).pathname;
  }
  hops.push({ loop: true });
  return hops;
}

describe("episode clean URLs", () => {
  const html = "<!doctype html><title>ep</title>";
  const files = {
    "/episodios/2026-12-13/": html,
  };

  it("bare /episodios/DATE redirects once to trailing slash, then 200", async () => {
    const hops = await followRedirects("/episodios/2026-12-13", envWith(files));
    assert.equal(hops.length, 2);
    assert.equal(hops[0].status, 307);
    assert.equal(hops[0].location, "/episodios/2026-12-13/");
    assert.equal(hops[1].status, 200);
    assert.match(hops[1].contentType, /^text\/html; charset=utf-8$/i);
    assert.equal(hops[1].body, html);
  });

  it("trailing-slash episode page returns 200 HTML (no redirect loop)", async () => {
    const hops = await followRedirects("/episodios/2026-12-13/", envWith(files));
    assert.equal(hops.length, 1);
    assert.equal(hops[1]?.loop, undefined);
    assert.equal(hops[0].status, 200);
    assert.match(hops[0].contentType, /^text\/html; charset=utf-8$/i);
  });

  it("legacy rewrite to index.html would 307-loop (documents the bug)", async () => {
    // Simulate the old Worker behavior against the same ASSETS fake.
    const assets = fakeAssets(files);
    const path = "/episodios/2026-12-13/";
    const rewritten = `${ORIGIN}/episodios/2026-12-13/index.html`;
    const first = await assets.fetch(new Request(rewritten));
    assert.equal(first.status, 307);
    assert.equal(first.headers.get("Location"), path);

    // Client follows Location back to the clean URL; old Worker would rewrite
    // again → same 307. Two hops already prove the loop condition.
    const second = await assets.fetch(new Request(rewritten));
    assert.equal(second.status, 307);
    assert.equal(second.headers.get("Location"), path);
  });
});

describe("como-se-hace clean URLs", () => {
  const html = "<!doctype html><title>cómo</title>";
  const files = { "/como-se-hace/": html };

  it("bare /como-se-hace redirects once to trailing slash, then 200", async () => {
    const hops = await followRedirects("/como-se-hace", envWith(files));
    assert.equal(hops.length, 2);
    assert.equal(hops[0].status, 307);
    assert.equal(hops[0].location, "/como-se-hace/");
    assert.equal(hops[1].status, 200);
    assert.match(hops[1].contentType, /^text\/html; charset=utf-8$/i);
  });

  it("trailing-slash /como-se-hace/ returns 200", async () => {
    const hops = await followRedirects("/como-se-hace/", envWith(files));
    assert.equal(hops.length, 1);
    assert.equal(hops[0].status, 200);
  });
});

describe("audio Range still works via Worker", () => {
  it("returns 206 for a byte range on /audio/*.mp3", async () => {
    const bytes = new Uint8Array([0, 1, 2, 3, 4, 5, 6, 7, 8, 9]);
    const env = {
      ASSETS: {
        async fetch() {
          return new Response(bytes, {
            status: 200,
            headers: {
              "Content-Type": "application/octet-stream",
              "Content-Length": String(bytes.byteLength),
            },
          });
        },
      },
    };
    const res = await worker.fetch(
      new Request(`${ORIGIN}/audio/flash-tech-2026-12-13-producido.mp3`, {
        headers: { Range: "bytes=2-5" },
      }),
      env
    );
    assert.equal(res.status, 206);
    assert.equal(res.headers.get("Content-Type"), "audio/mpeg");
    assert.equal(res.headers.get("Content-Range"), "bytes 2-5/10");
    assert.equal(res.headers.get("Accept-Ranges"), "bytes");
    const buf = new Uint8Array(await res.arrayBuffer());
    assert.deepEqual([...buf], [2, 3, 4, 5]);
  });
});

describe("especiales routes", () => {
  const html = "<!doctype html><title>especial</title>";
  const files = {
    "/especiales/": html,
    "/especiales/2026-11-20/": html,
    "/especiales.xml": "<?xml version=\"1.0\"?><rss/>",
  };

  it("bare /especiales redirects once to trailing slash, then 200", async () => {
    const hops = await followRedirects("/especiales", envWith(files));
    assert.equal(hops.length, 2);
    assert.equal(hops[0].status, 307);
    assert.equal(hops[0].location, "/especiales/");
    assert.equal(hops[1].status, 200);
  });

  it("bare /especiales/DATE redirects once, trailing slash returns 200 (no loop)", async () => {
    const hops = await followRedirects("/especiales/2026-11-20", envWith(files));
    assert.equal(hops.length, 2);
    assert.equal(hops[0].location, "/especiales/2026-11-20/");
    assert.equal(hops[1].status, 200);
    const direct = await followRedirects("/especiales/2026-11-20/", envWith(files));
    assert.equal(direct.length, 1);
    assert.equal(direct[0].status, 200);
  });

  it("/especiales.xml is served as RSS", async () => {
    const res = await worker.fetch(new Request(`${ORIGIN}/especiales.xml`), envWith(files));
    assert.equal(res.status, 200);
    assert.match(res.headers.get("Content-Type"), /^application\/rss\+xml/);
  });

  it("returns 206 for a byte range on the special MP3", async () => {
    const bytes = new Uint8Array([0, 1, 2, 3, 4, 5, 6, 7, 8, 9]);
    const env = {
      ASSETS: {
        async fetch() {
          return new Response(bytes, { status: 200, headers: { "Content-Length": "10" } });
        },
      },
    };
    const res = await worker.fetch(
      new Request(`${ORIGIN}/audio/especial-2026-11-20.mp3`, { headers: { Range: "bytes=0-3" } }),
      env
    );
    assert.equal(res.status, 206);
    assert.equal(res.headers.get("Content-Range"), "bytes 0-3/10");
  });
});

describe("video from R2 (/video/*)", () => {
  const data = new Uint8Array([0, 1, 2, 3, 4, 5, 6, 7, 8, 9]);
  const ETAG = '"abc123"';
  function fakeMedia(objects) {
    const meta = (key) =>
      objects[key] && {
        size: objects[key].byteLength,
        httpEtag: ETAG,
        uploaded: new Date("2026-12-31T20:00:00Z"),
        writeHttpMetadata(h) {
          h.set("Content-Type", "video/mp4");
        },
      };
    return {
      async head(key) {
        return meta(key) || null;
      },
      async get(key, opts) {
        const m = meta(key);
        if (!m) return null;
        let bytes = objects[key];
        if (opts && opts.range) bytes = bytes.slice(opts.range.offset, opts.range.offset + opts.range.length);
        return { ...m, body: new Response(bytes).body };
      },
    };
  }
  const env = () => ({ ASSETS: fakeAssets({}), MEDIA: fakeMedia({ "video/especiales/2026-fin-de-anio.mp4": data }) });
  const url = `${ORIGIN}/video/especiales/2026-fin-de-anio.mp4`;

  it("GET without Range returns 200 with the whole file", async () => {
    const res = await worker.fetch(new Request(url), env());
    assert.equal(res.status, 200);
    assert.equal(res.headers.get("Content-Type"), "video/mp4");
    assert.equal(res.headers.get("Accept-Ranges"), "bytes");
    assert.equal(res.headers.get("Content-Length"), "10");
    assert.equal(res.headers.get("ETag"), ETAG);
    assert.equal((await res.arrayBuffer()).byteLength, 10);
  });

  it("Range returns 206 with Content-Range and the slice", async () => {
    const res = await worker.fetch(new Request(url, { headers: { Range: "bytes=2-5" } }), env());
    assert.equal(res.status, 206);
    assert.equal(res.headers.get("Content-Range"), "bytes 2-5/10");
    assert.equal(res.headers.get("Content-Length"), "4");
    assert.deepEqual([...new Uint8Array(await res.arrayBuffer())], [2, 3, 4, 5]);
  });

  it("open and suffix ranges work", async () => {
    let res = await worker.fetch(new Request(url, { headers: { Range: "bytes=7-" } }), env());
    assert.equal(res.status, 206);
    assert.equal(res.headers.get("Content-Range"), "bytes 7-9/10");
    res = await worker.fetch(new Request(url, { headers: { Range: "bytes=-3" } }), env());
    assert.equal(res.headers.get("Content-Range"), "bytes 7-9/10");
    assert.deepEqual([...new Uint8Array(await res.arrayBuffer())], [7, 8, 9]);
  });

  it("unsatisfiable range returns 416", async () => {
    const res = await worker.fetch(new Request(url, { headers: { Range: "bytes=20-30" } }), env());
    assert.equal(res.status, 416);
    assert.equal(res.headers.get("Content-Range"), "bytes */10");
  });

  it("HEAD returns headers without body", async () => {
    const res = await worker.fetch(new Request(url, { method: "HEAD" }), env());
    assert.equal(res.status, 200);
    assert.equal(res.headers.get("Content-Length"), "10");
    assert.equal((await res.arrayBuffer()).byteLength, 0);
  });

  it("If-None-Match with the ETag returns 304", async () => {
    const res = await worker.fetch(new Request(url, { headers: { "If-None-Match": ETAG } }), env());
    assert.equal(res.status, 304);
  });

  it("missing key, bad extension or traversal return 404", async () => {
    for (const p of ["/video/especiales/nope.mp4", "/video/especiales/x.txt", "/video/../secret.mp4"]) {
      const res = await worker.fetch(new Request(`${ORIGIN}${p}`), env());
      assert.equal(res.status, 404, p);
    }
  });

  it("POST returns 405", async () => {
    const res = await worker.fetch(new Request(url, { method: "POST" }), env());
    assert.equal(res.status, 405);
  });

  it("bare /especiales/SLUG redirects once to trailing slash", async () => {
    const html = "<!doctype html><title>especial</title>";
    const hops = await followRedirects("/especiales/2026-fin-de-anio", envWith({ "/especiales/2026-fin-de-anio/": html }));
    assert.equal(hops.length, 2);
    assert.equal(hops[0].location, "/especiales/2026-fin-de-anio/");
    assert.equal(hops[1].status, 200);
  });
});
