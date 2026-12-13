/**
 * Flash Tech static site Worker.
 *
 * HTML, the RSS feed and the cover are served as static assets (the
 * `_headers` file applies). Audio goes through this Worker first so we can
 * honor HTTP Range requests: the assets pipeline alone answers Range with a
 * 200 and the whole file, which breaks some players.
 * See https://developers.cloudflare.com/workers/static-assets/billing-and-limitations/
 */
export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const path = url.pathname;

    // Rutas limpias de episodio: /episodios/AAAA-MM-DD → .../index.html
    const episodeMatch = path.match(/^\/episodios\/(\d{4}-\d{2}-\d{2})\/?$/);
    if (episodeMatch) {
      const target = new URL(request.url);
      target.pathname = `/episodios/${episodeMatch[1]}/index.html`;
      const assetResponse = await env.ASSETS.fetch(new Request(target, request));
      return withHtmlType(assetResponse);
    }

    // /como-se-hace y /como-se-hace/ → .../index.html
    if (path === "/como-se-hace" || path === "/como-se-hace/") {
      const target = new URL(request.url);
      target.pathname = "/como-se-hace/index.html";
      const assetResponse = await env.ASSETS.fetch(new Request(target, request));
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

    if (path.startsWith("/chapters/") && path.endsWith(".json")) {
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
