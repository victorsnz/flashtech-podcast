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
