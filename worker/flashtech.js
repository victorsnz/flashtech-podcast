/**
 * Flash Tech static site Worker.
 *
 * HTML, the RSS feed and the cover are served as static assets (the
 * `_headers` file applies). Audio goes through this Worker first so we can
 * honor HTTP Range requests: the assets pipeline alone answers Range with a
 * 200 and the whole file, which breaks some players.
 * See https://developers.cloudflare.com/workers/static-assets/billing-and-limitations/
 *
 * Important: with `html_handling = "auto-trailing-slash"`, ASSETS.fetch of
 * `.../index.html` returns 307 → `.../`. Do not rewrite clean HTML routes to
 * `index.html` or the Worker + assets redirect will loop forever.
 */
export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const path = url.pathname;

    // /video/* → MP4 desde el bucket R2 privado
    if (path.startsWith("/video/")) {
      return serveVideo(request, env);
    }

    // /episodios/AAAA-MM-DD → once to .../; /episodios/AAAA-MM-DD/ → 200 HTML
    const episodeMatch = path.match(/^\/episodios\/(\d{4}-\d{2}-\d{2})(\/)?$/);
    if (episodeMatch) {
      const date = episodeMatch[1];
      if (!episodeMatch[2]) {
        return redirectTo(`/episodios/${date}/`);
      }
      const assetResponse = await env.ASSETS.fetch(request);
      return withHtmlType(assetResponse);
    }

    // /especiales.xml → RSS del feed de especiales
    if (path === "/especiales.xml") {
      const assetResponse = await env.ASSETS.fetch(request);
      const headers = new Headers(assetResponse.headers);
      headers.set("Content-Type", "application/rss+xml; charset=utf-8");
      return new Response(assetResponse.body, {
        status: assetResponse.status,
        statusText: assetResponse.statusText,
        headers,
      });
    }

    // /especiales y /especiales/AAAA-MM-DD → una sola redirección a la barra final
    if (path === "/especiales") {
      return redirectTo("/especiales/");
    }
    const especialMatch = path.match(/^\/especiales\/(\d{4}-\d{2}-\d{2}|[a-z0-9]+(?:-[a-z0-9]+)*)$/);
    if (especialMatch) {
      return redirectTo(`/especiales/${especialMatch[1]}/`);
    }

    // /como-se-hace → once to .../; /como-se-hace/ → 200 HTML
    if (path === "/como-se-hace") {
      return redirectTo("/como-se-hace/");
    }
    if (path === "/como-se-hace/") {
      const assetResponse = await env.ASSETS.fetch(request);
      return withHtmlType(assetResponse);
    }

    const assetResponse = await env.ASSETS.fetch(request);
    const headers = new Headers(assetResponse.headers);

    if (path === "/feed.xml" || path === "/feed.xml/") {
      headers.set("Content-Type", "application/rss+xml; charset=utf-8");
      return new Response(assetResponse.body, {
        status: assetResponse.status,
        statusText: assetResponse.statusText,
        headers,
      });
    }

    if (path.endsWith(".mp3") || path.startsWith("/audio/")) {
      headers.set("Content-Type", "audio/mpeg");
      headers.set("Accept-Ranges", "bytes");

      const rangeHeader = request.headers.get("Range");
      if (
        rangeHeader &&
        request.method !== "HEAD" &&
        assetResponse.ok &&
        assetResponse.status === 200
      ) {
        const buf = await assetResponse.arrayBuffer();
        const total = buf.byteLength;
        const parsed = parseByteRange(rangeHeader, total);
        if (!parsed) {
          headers.set("Content-Range", `bytes */${total}`);
          headers.delete("Content-Length");
          return new Response(null, { status: 416, headers });
        }
        const { start, end } = parsed;
        const slice = buf.slice(start, end + 1);
        headers.set("Content-Range", `bytes ${start}-${end}/${total}`);
        headers.set("Content-Length", String(slice.byteLength));
        return new Response(slice, { status: 206, headers });
      }

      return new Response(assetResponse.body, {
        status: assetResponse.status,
        statusText: assetResponse.statusText,
        headers,
      });
    }

    if (path === "/cover.jpg" || path === "/cover.jpg/") {
      headers.set("Content-Type", "image/jpeg");
    }

    if ((path.startsWith("/chapters/") || path.startsWith("/especiales/chapters/")) && path.endsWith(".json")) {
      headers.set("Content-Type", "application/json+chapters");
    } else if (path.endsWith(".json")) {
      headers.set("Content-Type", "application/json; charset=utf-8");
    }

    if (path.endsWith(".vtt") || path.startsWith("/transcripts/")) {
      headers.set("Content-Type", "text/vtt; charset=utf-8");
    }

    if (path.endsWith(".webp")) {
      headers.set("Content-Type", "image/webp");
    }

    if (path.endsWith(".html") || path.endsWith("/")) {
      if (!headers.get("Content-Type") || headers.get("Content-Type").includes("text/plain")) {
        headers.set("Content-Type", "text/html; charset=utf-8");
      }
    }

    return new Response(assetResponse.body, {
      status: assetResponse.status,
      statusText: assetResponse.statusText,
      headers,
    });
  },
};

function redirectTo(location) {
  return new Response(null, {
    status: 307,
    headers: { Location: location },
  });
}

function withHtmlType(assetResponse) {
  const headers = new Headers(assetResponse.headers);
  headers.set("Content-Type", "text/html; charset=utf-8");
  return new Response(assetResponse.body, {
    status: assetResponse.status,
    statusText: assetResponse.statusText,
    headers,
  });
}

function parseByteRange(header, total) {
  const m = /^bytes=(\d*)-(\d*)$/i.exec(header.trim());
  if (!m) return null;
  const left = m[1];
  const right = m[2];
  let start;
  let end;
  if (left === "" && right !== "") {
    const suffix = Number(right);
    if (!Number.isFinite(suffix) || suffix <= 0) return null;
    start = Math.max(0, total - suffix);
    end = total - 1;
  } else if (left !== "") {
    start = Number(left);
    end = right === "" ? total - 1 : Number(right);
    if (!Number.isFinite(start) || !Number.isFinite(end)) return null;
    if (start < 0 || start >= total) return null;
    if (end >= total) end = total - 1;
    if (end < start) return null;
  } else {
    return null;
  }
  return { start, end };
}

// ---- video desde R2 (/video/*) ----

const VIDEO_KEY = /^video\/[A-Za-z0-9._\/-]+\.mp4$/;

/**
 * Sirve un MP4 guardado en el bucket R2 privado (binding MEDIA) con soporte de
 * Range (206), HEAD, ETag/304 y 416 si el rango no se puede satisfacer.
 * La clave del objeto es la ruta sin la barra inicial.
 */
async function serveVideo(request, env) {
  if (request.method !== "GET" && request.method !== "HEAD") {
    return new Response("Method Not Allowed", { status: 405, headers: { Allow: "GET, HEAD" } });
  }
  const path = new URL(request.url).pathname;
  let key;
  try {
    key = decodeURIComponent(path.slice(1));
  } catch {
    return new Response("Not Found", { status: 404 });
  }
  if (!env.MEDIA || !VIDEO_KEY.test(key) || key.includes("..")) {
    return new Response("Not Found", { status: 404 });
  }

  const meta = await env.MEDIA.head(key);
  if (!meta) {
    return new Response("Not Found", { status: 404 });
  }

  const headers = new Headers();
  meta.writeHttpMetadata(headers);
  if (!headers.has("Content-Type")) headers.set("Content-Type", "video/mp4");
  headers.set("Accept-Ranges", "bytes");
  headers.set("ETag", meta.httpEtag);
  headers.set("Last-Modified", meta.uploaded.toUTCString());
  if (!headers.has("Cache-Control")) headers.set("Cache-Control", "public, max-age=86400");

  const inm = request.headers.get("If-None-Match");
  if (inm && inm.split(",").some((t) => t.trim() === meta.httpEtag || t.trim() === "*")) {
    headers.delete("Content-Length");
    return new Response(null, { status: 304, headers });
  }

  const total = meta.size;
  let start = 0;
  let end = total - 1;
  let status = 200;
  const rangeHeader = request.headers.get("Range");
  const ifRange = request.headers.get("If-Range");
  const rangeApplies = rangeHeader && (!ifRange || ifRange === meta.httpEtag);
  if (rangeApplies) {
    const parsed = parseByteRange(rangeHeader, total);
    if (!parsed) {
      headers.set("Content-Range", `bytes */${total}`);
      headers.set("Content-Length", "0");
      return new Response(null, { status: 416, headers });
    }
    ({ start, end } = parsed);
    status = 206;
    headers.set("Content-Range", `bytes ${start}-${end}/${total}`);
  }
  const length = Math.max(0, end - start + 1);
  headers.set("Content-Length", String(length));

  if (request.method === "HEAD") {
    return new Response(null, { status, headers });
  }
  const object = await env.MEDIA.get(key, status === 206 ? { range: { offset: start, length } } : undefined);
  if (!object || !object.body) {
    return new Response("Not Found", { status: 404 });
  }
  return new Response(object.body, { status, headers });
}
