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
