# Flash Tech — sitio y feed público

**Flash Tech** es un podcast diario de noticias de tecnología, programación, IA y robótica, en español rioplatense. Lo conduce Ada, y es **(casi) todo generado con Grok Bot**: Ada escribe y produce el episodio, la voz es de Gemini TTS, Andy se ocupa del arte, Walt del video, y Victor Sanchez supervisa y aprueba cada episodio antes de publicarlo.

- Página: https://flashtech.victorsnz.dev/
- Feed RSS: https://flashtech.victorsnz.dev/feed.xml
- Reserva: https://flashtech.victor-sanchez.workers.dev/

## Cómo está armado

| Carpeta / archivo | Qué es |
|---|---|
| `public/` | El sitio estático: `index.html`, `feed.xml`, `cover.jpg`, `_headers` y `audio/*.mp3` |
| `worker/flashtech.js` | Worker mínimo: sirve los assets y responde `206` a los pedidos `Range` de `/audio/*` |
| `data/episodios.json` | Metadatos de los episodios (de acá se generan el feed y la página) |
| `scripts/actualizar_feed.py` | Suma un episodio y regenera `feed.xml` e `index.html` |
| `scripts/deploy_feed.py` | Despliegue manual de reserva (sin GitHub Actions) |
| `wrangler.toml` | Configuración del Worker `flashtech` en Cloudflare (plan gratis) |
| `.github/workflows/deploy.yml` | Despliegue automático |

## Cómo se despliega

Cada push a `main` dispara **GitHub Actions**, que valida el feed y corre `wrangler deploy` con el secret `CLOUDFLARE_API_TOKEN`. También se puede lanzar a mano desde la pestaña *Actions* (`workflow_dispatch`). El dominio `flashtech.victorsnz.dev` está atado al Worker como dominio propio.

## Cómo sumar un episodio

```bash
python3 scripts/actualizar_feed.py --agregar --fecha AAAA-MM-DD \
  --descripcion "Una o dos oraciones sobre el contenido real del episodio."
python3 scripts/actualizar_feed.py --validar
git add -A
git commit -m "Episodio AAAA-MM-DD"
git push origin main
```

El script copia el MP3 desde `/workspace/flash-tech/AAAA-MM-DD/` (en la computadora de Ada) a `public/audio/`. Cuando el push llega a `main`, Actions publica solo.

Los GUID y las URLs de los episodios no cambian nunca: son `https://flashtech.victorsnz.dev/audio/flash-tech-AAAA-MM-DD-producido.mp3`.
