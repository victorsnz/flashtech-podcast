# Flash Tech — sitio y feed público

**Flash Tech** es un podcast diario de noticias de tecnología, programación, IA y robótica, en español rioplatense. Lo conduce Ada, y es **(casi) todo generado con Grok Bot**: Ada escribe y produce el episodio, la voz es de Gemini TTS, Andy se ocupa del arte, Walt del video, y Victor Sanchez supervisa y aprueba cada episodio antes de publicarlo.

- Página: https://flashtech.victorsnz.dev/
- Feed RSS: https://flashtech.victorsnz.dev/feed.xml
- Reserva: https://flashtech.victor-sanchez.workers.dev/

## Cómo está armado

| Carpeta / archivo | Qué es |
|---|---|
| `public/` | Sitio estático: `index.html`, `feed.xml`, `cover.jpg`, `_headers`, `audio/*.mp3`, `assets/`, `chapters/`, `transcripts/`, `episodios/` |
| `worker/flashtech.js` | Worker: MIME, rutas `/episodios/AAAA-MM-DD` y `206` Range en `/audio/*` |
| `data/episodios.json` | Metadatos de los episodios (feed + sitio); admite `titulo_web` opcional |
| `data/episodios/AAAA-MM-DD/` | Metadata por episodio (`secciones.json`, `guion.txt`, `fuentes.md`, …) |
| `scripts/actualizar_feed.py` | Suma un episodio y regenera feed, sitio, capítulos y VTT |
| `scripts/deploy_feed.py` | Despliegue manual de reserva (sin GitHub Actions) |
| `tests/` | Tests del feed, capítulos, VTT y HTML |
| `wrangler.toml` | Configuración del Worker `flashtech` en Cloudflare (plan gratis) |
| `.github/workflows/deploy.yml` | Despliegue automático |

## Cómo se despliega

Cada push a `main` dispara **GitHub Actions**, que valida el feed y corre `wrangler deploy` con el secret `CLOUDFLARE_API_TOKEN`. También se puede lanzar a mano desde la pestaña *Actions* (`workflow_dispatch`). El dominio `flashtech.victorsnz.dev` está atado al Worker como dominio propio.

## Cómo sumar un episodio

```bash
python3 scripts/actualizar_feed.py --agregar --fecha AAAA-MM-DD \
  --descripcion "Una o dos oraciones sobre el contenido real del episodio." \
  --titulo-web "Titular corto para la web (opcional)"
python3 scripts/actualizar_feed.py --validar
python3 -m unittest tests.test_feed_and_site
git add -A
git commit -m "Episodio AAAA-MM-DD"
git push origin main
```

El script copia el MP3 desde `/workspace/flash-tech/AAAA-MM-DD/` (en la computadora de Ada) a `public/audio/`, y si existen copia también `secciones.json`, `guion.txt`, `fuentes.md`, etc. a `data/episodios/AAAA-MM-DD/`. Con eso regenera `feed.xml` (incluye `<podcast:chapters>` y `<podcast:transcript>` cuando hay datos), el home, `/episodios/AAAA-MM-DD/` y los JSON/VTT. Cuando el push llega a `main`, Actions publica solo.

Los GUID y las URLs de los MP3 no cambian nunca: `tag:flashtech.victorsnz.dev,AAAA-MM-DD:episodio` y `https://flashtech.victorsnz.dev/audio/flash-tech-AAAA-MM-DD-producido.mp3`.
