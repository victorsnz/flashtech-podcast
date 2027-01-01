# Feed público de Flash Tech (repo)

Repo: https://github.com/victorsnz/flashtech-podcast — copia de trabajo en `/workspace/flash-tech/feed-repo`.
La carpeta vieja `/workspace/flash-tech/feed-publico/` queda como respaldo; **no usarla más**.

Sitio estático + feed RSS como **Worker con assets** (plan gratuito, sin pagos) en:

- Página: https://flashtech.victorsnz.dev/
- Feed: https://flashtech.victorsnz.dev/feed.xml
- Reserva: https://flashtech.victor-sanchez.workers.dev/

## Estructura

- `public/` — assets desplegados: `index.html`, `feed.xml`, `cover.jpg` (1024×1024), `_headers`, `audio/*.mp3` (voz de Gemini, sin `*elena*`).
- `data/episodios.json` — metadatos del feed.
- `scripts/actualizar_feed.py` — suma un episodio y regenera feed e índice.
- `scripts/deploy_feed.py` — despliegue manual de reserva (ver abajo).
- `worker/flashtech.js` — deja pasar a `env.ASSETS` y responde `206` en `Range` de `/audio/*`.
- `wrangler.toml` — reproduce el Worker `flashtech` (cuenta `7d4ea07f92e69b62e9a9cee3e7c84941`, `run_worker_first = ["/audio/*"]`, dominio propio, workers.dev).
- `.github/workflows/deploy.yml` — Actions: en push a `main` valida y hace `wrangler deploy`.

## Publicar el episodio del día (SOLO con el ok de Victor)

```bash
cd /workspace/flash-tech/feed-repo
python3 scripts/actualizar_feed.py --agregar --fecha AAAA-MM-DD \
  --descripcion "Una o dos oraciones, del contenido real del guion."
python3 scripts/actualizar_feed.py --validar
git add -A && git commit -m "Episodio AAAA-MM-DD"
git -c http.extraheader="Authorization: basic $(printf 'x-access-token:%s' "$GITHUB_FLASHTECH_TOKEN" | base64 -w0)" push origin main
```

Nunca imprimir el token ni guardarlo en `.git/config` ni en la URL del remote (el remote es `https://github.com/victorsnz/flashtech-podcast.git`, sin credenciales).
Después del push, Actions despliega solo. Verificar el run con la API de GitHub
(`GET /repos/victorsnz/flashtech-podcast/actions/runs`, con el mismo token) y con curl:

- `/` → 200 `text/html`; `/feed.xml` → 200 `application/rss+xml`; `/cover.jpg` → 200 `image/jpeg`
- un MP3 → 200 `audio/mpeg`, y `Range: bytes=0-1023` → 206 con `Content-Range`

## Despliegue manual de reserva (si Actions o el token fallan)

`scripts/deploy_feed.py` arma el manifiesto (`--preparar`) y sube los assets con el JWT de sesión (`--subir`), usando el conector `user-Cloudflare` (`execute`) para `assets-upload-session` y el `PUT` del script. Es el procedimiento anterior (sesión → subir buckets → PUT multipart con `main_module: flashtech.js`, binding `ASSETS`, `run_worker_first: ["/audio/*"]`, `compatibility_date` `2026-12-01`). Los temporales (`worker/manifest.json`, JWT) están en `.gitignore`.

**No tocar:** el Worker `portfolio`; los CNAME `gym` / `home` / `status`; el AAAA del ápex `victorsnz.dev`. **No crear** suscripciones pagas (`r2_paid` u otras).

## Notas

- `itunes:owner` usa el email de Outlook de Victor (confirmado).
- Cada MP3 debe pesar menos de 25 MiB (límite de assets de Workers).
- El Range en `/audio/*` pasa por el Worker porque el pipeline de assets responde 200 con el archivo entero.

## Episodios especiales (feed aparte)

Los especiales que usan canciones de terceros como cortinas van en un **feed aparte**, `https://flashtech.victorsnz.dev/especiales.xml`, que **nunca se envía a Spotify**. El feed principal `feed.xml` no los incluye y no cambia.

- `data/especiales.json` — metadatos de los especiales.
- `data/especiales/AAAA-MM-DD/` — `guion.txt`, `fuentes.md`, `secciones.json` (mismo contrato que los diarios) y `descripcion-feed.txt`.
- `public/especiales.xml` — RSS con iTunes y Podcasting 2.0 (chapters y VTT), mismo owner y carátula 3000×3000 que el feed principal, y `<itunes:block>Yes</itunes:block>` en el canal.
- `public/especiales/` — listado; `public/especiales/AAAA-MM-DD/` — página del especial (reproductor, capítulos, transcripción y fuentes).
- `public/especiales/chapters/` y `public/especiales/transcripts/` — capítulos y VTT.
- `public/audio/especial-AAAA-MM-DD.mp3` — audio, bajo `/audio/` para que el Worker responda Range con 206.
- `public/assets/especiales/` — banner del especial.
- La home tiene una sección **Especiales** entre `<!-- especiales:start -->` y `<!-- especiales:end -->`. Se vuelve a insertar sola cuando se regenera la home.
- `scripts/especiales.py` — generación y validación.

### Agregar un especial (solo local; publicar requiere el ok de Victor)

Dejá en `/workspace/flash-tech/AAAA-MM-DD/` el MP3 `flash-tech-AAAA-MM-DD-producido.mp3`, `guion.txt`, `fuentes.md` y `secciones.json` (con los `inicio` en segundos, sacados de una transcripción local con faster-whisper, y las urls tomadas de `fuentes.md`).

```bash
cd /workspace/flash-tech/feed-repo
python3 scripts/actualizar_feed.py --especial --fecha AAAA-MM-DD \
  --descripcion "Descripción del especial." \
  --titulo "Flash Tech Especial — ..." \
  --titulo-web "Titular corto" \
  --pubdate "Fri, 20 Nov 2026 12:00:00 -0300" \
  --banner /workspace/flash-tech/brand/banner.jpg
python3 scripts/actualizar_feed.py --validar
python3 -m unittest discover -s tests
git diff -- public/feed.xml   # tiene que salir vacío
```

Si se omite `--pubdate`, se usa el mediodía ART del día del especial (o se conserva el pubDate anterior si ya existía). `--regenerar-especiales` rehace `especiales.xml`, las páginas y la sección de la home sin tocar el feed principal. Los GUID de los especiales son `tag:flashtech.victorsnz.dev,AAAA-MM-DD:especial`.

### Especial con video (fin de año 2026)

El especial de fin de año 2026 está publicado en el feed principal (`/episodios/2026-fin-de-anio/`) y además aparece en la sección **Especiales** de la web con su video.

- En `data/especiales.json` lleva `"slug": "2026-fin-de-anio"` (página `/especiales/2026-fin-de-anio/`, metadatos en `data/especiales/2026-fin-de-anio/`), `"en_feed": false` (no se agrega a `especiales.xml`, porque ya está en `feed.xml`) y `"video": "/video/especiales/2026-fin-de-anio.mp4"`.
- El video (161 MB) no entra en los assets del Worker (máximo 25 MiB). Vive en el bucket R2 **privado** `flashtech-media` (binding `MEDIA`), sin acceso público r2.dev ni dominio propio. El Worker lo sirve en `/video/*` con Range (206), HEAD, ETag/304 y 416.
- Subir o reemplazar el video: `wrangler r2 object put flashtech-media/video/especiales/2026-fin-de-anio.mp4 --file <mp4> --content-type video/mp4 --remote` (el MP4 tiene que tener faststart).
- El token de despliegue de Actions necesita permiso sobre R2 para publicar un Worker con binding R2; si el bucket no existe o R2 no está habilitado en la cuenta, el deploy falla.
