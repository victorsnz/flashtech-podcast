#!/usr/bin/env python3
"""Genera feed.xml e index.html del podcast público de Flash Tech.

Uso:
  python3 actualizar_feed.py --regenerar
  python3 actualizar_feed.py --agregar --fecha 2026-12-02 --descripcion "..."
  python3 actualizar_feed.py --validar

No publica nada: solo escribe archivos en este directorio. El feed y la
página usan BASE_URL (https://flashtech.victorsnz.dev) para cuando se
despliegue; hasta entonces el sitio es estrictamente local.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import format_datetime, parsedate_to_datetime
from html import escape as html_escape
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape
from zoneinfo import ZoneInfo

# Destino previsto del sitio. No se despliega desde este script.
BASE_URL = "https://flashtech.victorsnz.dev"
TZ = ZoneInfo("America/Buenos_Aires")

SHOW_TITLE = "Flash Tech"
SHOW_AUTHOR = "Victor Sanchez"
OWNER_EMAIL = "victor_sanchez@outlook.com"
SHOW_LANGUAGE = "es"
SHOW_CATEGORY = "Technology"
SHOW_SUBTITLE = "Noticias diarias de tecnología, con Ada"
SHOW_DESCRIPTION = (
    "Flash Tech es un podcast diario de noticias de programación, "
    "inteligencia artificial, robótica y tecnología, en español rioplatense, "
    "con Ada. Se produce casi todo con Grok Bot: Ada escribe y produce el "
    "episodio, la voz es de Gemini TTS, Andy se ocupa del arte y Walt del "
    "video, y Victor Sanchez supervisa."
)

REPO_DIR = Path(__file__).resolve().parent.parent
SITE_DIR = REPO_DIR / "public"  # carpeta de assets que se despliega
EPISODIOS_JSON = REPO_DIR / "data" / "episodios.json"
AUDIO_DIR = SITE_DIR / "audio"
COVER_FILE = SITE_DIR / "cover.jpg"
FEED_FILE = SITE_DIR / "feed.xml"
INDEX_FILE = SITE_DIR / "index.html"
DEFAULT_SRC = Path("/workspace/flash-tech")

MESES = [
    "", "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]
DIAS = [
    "lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo",
]


def load_episodios() -> dict:
    if not EPISODIOS_JSON.exists():
        return {"episodios": []}
    data = json.loads(EPISODIOS_JSON.read_text(encoding="utf-8"))
    data.setdefault("episodios", [])
    return data


def save_episodios(data: dict) -> None:
    # Orden cronológico ascendente en el JSON; el feed e index van del más nuevo al más viejo.
    data["episodios"] = sorted(data["episodios"], key=lambda e: e["fecha"])
    EPISODIOS_JSON.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def titulo_por_fecha(fecha: str) -> str:
    d = datetime.strptime(fecha, "%Y-%m-%d")
    dia = DIAS[d.weekday()]
    return f"Flash Tech — {dia} {d.day} de {MESES[d.month]} de {d.year}"


def rfc2822_now() -> str:
    return format_datetime(datetime.now(TZ))


def ffprobe_duration_seconds(path: Path) -> float:
    r = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        check=True, capture_output=True, text=True,
    )
    return float(r.stdout.strip())


def format_duration(seconds: float) -> str:
    total = int(round(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def audio_url(archivo: str) -> str:
    return f"{BASE_URL}/audio/{archivo}"


def enrich(ep: dict) -> dict:
    """Añade size, duration y rutas a un episodio del JSON."""
    path = AUDIO_DIR / ep["archivo"]
    if not path.is_file():
        raise FileNotFoundError(f"Falta el audio: {path}")
    out = dict(ep)
    out["path"] = path
    out["length"] = path.stat().st_size
    out["duration_s"] = ffprobe_duration_seconds(path)
    out["duration"] = format_duration(out["duration_s"])
    out["url"] = audio_url(ep["archivo"])
    out["guid"] = f"tag:flashtech.victorsnz.dev,{ep['fecha']}:episodio"
    out["link"] = f"{BASE_URL}/#{ep['fecha']}"
    return out


def build_feed(episodios: list[dict], now: str) -> str:
    items = []
    for ep in sorted(episodios, key=lambda e: e["fecha"], reverse=True):
        e = enrich(ep)
        desc = xml_escape(e["descripcion"])
        title = xml_escape(e["titulo"])
        items.append(f"""    <item>
      <title>{title}</title>
      <link>{xml_escape(e['link'])}</link>
      <guid isPermaLink="false">{xml_escape(e['guid'])}</guid>
      <pubDate>{xml_escape(e['pubDate'])}</pubDate>
      <description>{desc}</description>
      <enclosure url="{xml_escape(e['url'])}" length="{e['length']}" type="audio/mpeg"/>
      <itunes:title>{title}</itunes:title>
      <itunes:author>{xml_escape(SHOW_AUTHOR)}</itunes:author>
      <itunes:summary>{desc}</itunes:summary>
      <itunes:duration>{e['duration']}</itunes:duration>
      <itunes:explicit>false</itunes:explicit>
      <itunes:episodeType>full</itunes:episodeType>
      <itunes:image href="{xml_escape(BASE_URL + '/cover.jpg')}"/>
    </item>""")

    channel_desc = xml_escape(SHOW_DESCRIPTION)
    body = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"
     xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd"
     xmlns:atom="http://www.w3.org/2005/Atom"
     xmlns:content="http://purl.org/rss/1.0/modules/content/">
  <channel>
    <title>{xml_escape(SHOW_TITLE)}</title>
    <link>{xml_escape(BASE_URL)}</link>
    <language>{SHOW_LANGUAGE}</language>
    <copyright>{xml_escape("© 2026 " + SHOW_AUTHOR)}</copyright>
    <description>{channel_desc}</description>
    <generator>actualizar_feed.py (Flash Tech)</generator>
    <lastBuildDate>{xml_escape(now)}</lastBuildDate>
    <atom:link href="{xml_escape(BASE_URL + '/feed.xml')}" rel="self" type="application/rss+xml"/>
    <itunes:author>{xml_escape(SHOW_AUTHOR)}</itunes:author>
    <itunes:subtitle>{xml_escape(SHOW_SUBTITLE)}</itunes:subtitle>
    <itunes:summary>{channel_desc}</itunes:summary>
    <itunes:owner>
      <itunes:name>{xml_escape(SHOW_AUTHOR)}</itunes:name>
      <itunes:email>{xml_escape(OWNER_EMAIL)}</itunes:email>
    </itunes:owner>
    <itunes:explicit>false</itunes:explicit>
    <itunes:type>episodic</itunes:type>
    <itunes:category text="{xml_escape(SHOW_CATEGORY)}"/>
    <itunes:image href="{xml_escape(BASE_URL + '/cover.jpg')}"/>
    <image>
      <url>{xml_escape(BASE_URL + '/cover.jpg')}</url>
      <title>{xml_escape(SHOW_TITLE)}</title>
      <link>{xml_escape(BASE_URL)}</link>
    </image>
{chr(10).join(items)}
  </channel>
</rss>
"""
    return body


def build_index(episodios: list[dict]) -> str:
    cards = []
    for ep in sorted(episodios, key=lambda e: e["fecha"], reverse=True):
        e = enrich(ep)
        # fecha legible
        d = datetime.strptime(e["fecha"], "%Y-%m-%d")
        fecha_txt = f"{DIAS[d.weekday()]} {d.day} de {MESES[d.month]} de {d.year}"
        cards.append(f"""
        <article class="episode" id="{html_escape(e['fecha'])}">
          <header>
            <h3>{html_escape(e['titulo'])}</h3>
            <p class="meta"><time datetime="{html_escape(e['fecha'])}">{html_escape(fecha_txt)}</time>
              · <span>{html_escape(e['duration'][3:] if e['duration'].startswith('00:') else e['duration'])}</span></p>
          </header>
          <p>{html_escape(e['descripcion'])}</p>
          <audio controls preload="none" src="audio/{html_escape(e['archivo'])}">
            Tu navegador no reproduce audio HTML5.
            <a href="audio/{html_escape(e['archivo'])}">Descargar el MP3</a>
          </audio>
          <p class="download"><a href="audio/{html_escape(e['archivo'])}" download>Descargar MP3</a></p>
        </article>""")

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Flash Tech — noticias diarias de tecnología, con Ada</title>
  <meta name="description" content="{html_escape(SHOW_DESCRIPTION)}">
  <link rel="alternate" type="application/rss+xml" title="Flash Tech" href="feed.xml">
  <link rel="icon" type="image/jpeg" href="cover.jpg">
  <style>
    :root {{
      --ink: #071428;
      --navy: #0b1f4a;
      --navy-2: #102a5c;
      --paper: #f4f1ea;
      --muted: #c9d4e8;
      --cyan: #2aa3ff;
      --gold: #e0a11a;
      --white: #f7f4ee;
    }}
    * {{ box-sizing: border-box; }}
    html, body {{ margin: 0; padding: 0; }}
    body {{
      font-family: "Segoe UI", "Helvetica Neue", system-ui, -apple-system, sans-serif;
      background: var(--ink);
      color: var(--white);
      line-height: 1.55;
    }}
    a {{ color: var(--cyan); }}
    a:hover {{ color: var(--gold); }}
    header.hero {{
      background:
        radial-gradient(800px 400px at 80% -10%, rgba(42,163,255,.25), transparent 60%),
        linear-gradient(180deg, var(--navy) 0%, var(--ink) 100%);
      border-bottom: 1px solid rgba(42,163,255,.25);
      padding: 3rem 1.25rem 2.5rem;
    }}
    .wrap {{ max-width: 760px; margin: 0 auto; }}
    .hero-grid {{
      display: grid;
      grid-template-columns: 180px 1fr;
      gap: 1.75rem;
      align-items: center;
    }}
    @media (max-width: 640px) {{
      .hero-grid {{ grid-template-columns: 1fr; text-align: center; }}
      .hero-grid img {{ margin: 0 auto; }}
      .subscribe {{ justify-content: center; }}
    }}
    .cover {{
      width: 180px; height: 180px;
      border-radius: 18px;
      box-shadow: 0 18px 40px rgba(0,0,0,.45);
      display: block;
    }}
    .eyebrow {{
      letter-spacing: .16em;
      text-transform: uppercase;
      font-size: .72rem;
      color: var(--gold);
      margin: 0 0 .4rem;
    }}
    h1 {{
      font-size: clamp(2.2rem, 6vw, 3.4rem);
      line-height: .95;
      margin: 0 0 .6rem;
      letter-spacing: -0.03em;
    }}
    h1 span.flash {{ color: var(--white); }}
    h1 span.tech {{ color: var(--cyan); }}
    .lead {{ margin: 0 0 1.1rem; color: var(--muted); max-width: 36em; }}
    .subscribe {{
      display: flex; flex-wrap: wrap; gap: .6rem; align-items: center;
    }}
    .btn {{
      display: inline-block;
      background: var(--cyan);
      color: var(--ink);
      font-weight: 700;
      text-decoration: none;
      padding: .55rem 1rem;
      border-radius: 999px;
    }}
    .btn:hover {{ background: var(--gold); color: var(--ink); }}
    code, .feed-url {{
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: .85rem;
      background: rgba(255,255,255,.06);
      padding: .35rem .6rem;
      border-radius: 8px;
      word-break: break-all;
    }}
    main {{ padding: 2.25rem 1.25rem 3.5rem; }}
    h2 {{
      font-size: 1.35rem;
      margin: 0 0 1rem;
      letter-spacing: -0.02em;
    }}
    .episode {{
      background: var(--navy);
      border: 1px solid rgba(42,163,255,.18);
      border-radius: 16px;
      padding: 1.2rem 1.25rem 1rem;
      margin: 0 0 1rem;
    }}
    .episode h3 {{ margin: 0 0 .2rem; font-size: 1.05rem; }}
    .meta {{ margin: 0 0 .75rem; color: var(--muted); font-size: .9rem; }}
    audio {{ width: 100%; margin: .4rem 0 .2rem; }}
    .download {{ margin: .2rem 0 0; font-size: .9rem; }}
    .how {{
      margin-top: 2.5rem;
      background: var(--navy-2);
      border-radius: 16px;
      padding: 1.4rem 1.4rem 1.2rem;
    }}
    .how ul {{ padding-left: 1.15rem; }}
    .how li {{ margin: .35rem 0; }}
    footer {{
      padding: 1.5rem 1.25rem 2.5rem;
      color: var(--muted);
      font-size: .9rem;
      border-top: 1px solid rgba(42,163,255,.18);
    }}
  </style>
</head>
<body>
  <header class="hero">
    <div class="wrap hero-grid">
      <img class="cover" src="cover.jpg" width="1024" height="1024" alt="Carátula de Flash Tech, noticias de tecnología con Ada">
      <div>
        <p class="eyebrow">Podcast diario</p>
        <h1><span class="flash">Flash</span> <span class="tech">Tech</span></h1>
        <p class="lead">{html_escape(SHOW_DESCRIPTION)}</p>
        <div class="subscribe">
          <a class="btn" href="feed.xml">Feed RSS</a>
          <span class="feed-url">{html_escape(BASE_URL + '/feed.xml')}</span>
        </div>
      </div>
    </div>
  </header>
  <main class="wrap">
    <section aria-labelledby="episodios">
      <h2 id="episodios">Episodios</h2>
      {''.join(cards)}
    </section>
    <section class="how" aria-labelledby="como">
      <h2 id="como">Cómo se hace</h2>
      <p>Flash Tech se produce <strong>casi todo con Grok Bot</strong>. No hay una redacción humana detrás de cada bloque, ni una locutora de estudio: el programa lo arma un equipo de bots, con supervisión de Victor Sanchez.</p>
      <ul>
        <li><strong>Ada</strong> escribe el guion, verifica las noticias y produce el audio del episodio.</li>
        <li>La voz de Ada es <strong>Gemini TTS</strong> (modelo de texto a voz de Google).</li>
        <li><strong>Andy</strong>, también un bot, se ocupa del arte: carátula, identidad y gráficos.</li>
        <li><strong>Walt</strong>, otro bot, arma el video cuando hay episodio en video.</li>
        <li><strong>Victor Sanchez</strong> supervisa el proyecto, elige el rumbo y da el OK.</li>
      </ul>
      <p>Para suscribirte, pegá la dirección del feed en tu app de podcasts (Apple Podcasts, Pocket Casts, AntennaPod, Overcast y otras). El sitio y el feed están pensados para publicarse en {html_escape(BASE_URL)}.</p>
    </section>
  </main>
  <footer>
    <div class="wrap">
      <p>© 2026 Victor Sanchez · Flash Tech · Producido casi todo con Grok Bot.</p>
    </div>
  </footer>
</body>
</html>
"""


def write_outputs(data: dict) -> None:
    now = rfc2822_now()
    FEED_FILE.write_text(build_feed(data["episodios"], now), encoding="utf-8")
    INDEX_FILE.write_text(build_index(data["episodios"]), encoding="utf-8")
    print(f"Escritos {FEED_FILE} y {INDEX_FILE} ({len(data['episodios'])} episodios).")


def agregar(fecha: str, descripcion: str, titulo: str | None, pubdate: str | None, fuente: Path) -> None:
    if not descripcion.strip():
        raise SystemExit("Necesito --descripcion (1 o 2 oraciones, del contenido real del episodio).")
    src = fuente / fecha / f"flash-tech-{fecha}-producido.mp3"
    if not src.is_file():
        raise SystemExit(f"No encuentro el MP3 de Gemini: {src} (se ignoran copias *elena*).")
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    dest_name = f"flash-tech-{fecha}-producido.mp3"
    dest = AUDIO_DIR / dest_name
    shutil.copy2(src, dest)

    if pubdate:
        pd = pubdate
    else:
        mtime = datetime.fromtimestamp(dest.stat().st_mtime, TZ)
        pd = format_datetime(mtime)

    data = load_episodios()
    existing = [e for e in data["episodios"] if e["fecha"] == fecha]
    entry = {
        "fecha": fecha,
        "titulo": titulo or titulo_por_fecha(fecha),
        "descripcion": descripcion.strip(),
        "archivo": dest_name,
        "pubDate": pd,
    }
    if existing:
        data["episodios"] = [e for e in data["episodios"] if e["fecha"] != fecha]
        print(f"Actualizo el episodio {fecha}.")
    data["episodios"].append(entry)
    save_episodios(data)
    write_outputs(data)


def validate() -> int:
    errors: list[str] = []
    if not FEED_FILE.exists():
        print("No existe feed.xml", file=sys.stderr)
        return 1
    text = FEED_FILE.read_text(encoding="utf-8")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as e:
        print(f"XML mal formado: {e}", file=sys.stderr)
        return 1

    ns = {
        "itunes": "http://www.itunes.com/dtds/podcast-1.0.dtd",
        "atom": "http://www.w3.org/2005/Atom",
    }
    if root.tag != "rss" or root.get("version") != "2.0":
        errors.append("La raíz no es rss version=2.0")
    channel = root.find("channel")
    if channel is None:
        errors.append("Falta channel")
        print("\n".join(errors), file=sys.stderr)
        return 1

    def text_of(el, path):
        n = el.find(path, ns)
        return (n.text or "").strip() if n is not None and n.text else ""

    for field in ("title", "link", "language", "description"):
        if not text_of(channel, field):
            errors.append(f"channel falta {field}")
    if text_of(channel, "language") != "es":
        errors.append(f"language debería ser 'es', es {text_of(channel, 'language')!r}")
    if text_of(channel, "itunes:author") != SHOW_AUTHOR:
        errors.append("itunes:author no es Victor Sanchez")
    explicit = text_of(channel, "itunes:explicit").lower()
    if explicit not in {"false", "no", "clean"}:
        errors.append(f"itunes:explicit inesperado: {explicit!r}")
    cat = channel.find("itunes:category", ns)
    if cat is None or cat.get("text") != SHOW_CATEGORY:
        errors.append("Falta itunes:category Technology")
    img = channel.find("itunes:image", ns)
    if img is None or not (img.get("href") or "").startswith(BASE_URL):
        errors.append("itunes:image href no apunta a BASE_URL")
    self_link = channel.find("atom:link", ns)
    if self_link is None or self_link.get("rel") != "self" or self_link.get("href") != f"{BASE_URL}/feed.xml":
        errors.append("atom:link rel=self incorrecto")

    # El feed no debe mencionar el dominio viejo .com
    if "victorsnz.com" in text:
        errors.append("El feed todavía menciona victorsnz.com; debe ser victorsnz.dev")

    items = channel.findall("item")
    if not items:
        errors.append("El feed no tiene items")

    data = load_episodios()
    by_guid = {f"tag:flashtech.victorsnz.dev,{e['fecha']}:episodio": e for e in data["episodios"]}

    for item in items:
        title = text_of(item, "title")
        guid = text_of(item, "guid")
        pub = text_of(item, "pubDate")
        enc = item.find("enclosure")
        dur = text_of(item, "itunes:duration")
        if not title:
            errors.append("item sin title")
        if not guid:
            errors.append(f"{title}: falta guid")
        if not pub:
            errors.append(f"{title}: falta pubDate")
        else:
            try:
                parsedate_to_datetime(pub)
            except Exception:
                errors.append(f"{title}: pubDate inválido: {pub}")
        if enc is None:
            errors.append(f"{title}: falta enclosure")
            continue
        url, length, typ = enc.get("url"), enc.get("length"), enc.get("type")
        if typ != "audio/mpeg":
            errors.append(f"{title}: type debería ser audio/mpeg, es {typ!r}")
        if not url or not url.startswith(f"{BASE_URL}/audio/"):
            errors.append(f"{title}: enclosure url no está bajo {BASE_URL}/audio/")
        if not length or not length.isdigit() or int(length) <= 0:
            errors.append(f"{title}: enclosure length inválido: {length!r}")
        else:
            # cotejar con el archivo local
            name = url.rsplit("/", 1)[-1] if url else ""
            path = AUDIO_DIR / name
            if path.is_file() and path.stat().st_size != int(length):
                errors.append(f"{title}: length {length} != tamaño real {path.stat().st_size}")
            if "elena" in name.lower():
                errors.append(f"{title}: el enclosure parece una copia de respaldo Elena")
        if not dur or not all(p.isdigit() for p in dur.split(":")):
            errors.append(f"{title}: itunes:duration inválido: {dur!r}")
        if guid in by_guid:
            del by_guid[guid]

    if by_guid:
        errors.append("Hay episodios en episodios.json que no están en el feed: " + ", ".join(by_guid))

    if errors:
        print("Validación: FALLÓ")
        for err in errors:
            print(" -", err)
        return 1
    print(f"Validación: OK ({len(items)} episodios, XML bien formado, tags de podcast presentes).")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Actualiza el feed y la página de Flash Tech (solo local).")
    ap.add_argument("--regenerar", action="store_true", help="Reescribe feed.xml e index.html desde episodios.json")
    ap.add_argument("--agregar", action="store_true", help="Suma (o actualiza) el episodio de --fecha")
    ap.add_argument("--fecha", help="YYYY-MM-DD")
    ap.add_argument("--descripcion", help="1 o 2 oraciones, del contenido real")
    ap.add_argument("--titulo", default=None)
    ap.add_argument("--pubdate", default=None, help="RFC 2822; si se omite, se usa la fecha de modificación del MP3")
    ap.add_argument("--fuente", type=Path, default=DEFAULT_SRC, help="Carpeta raíz con subcarpetas YYYY-MM-DD")
    ap.add_argument("--validar", action="store_true", help="Valida feed.xml y sale con código 0 o 1")
    args = ap.parse_args(argv)

    if args.agregar:
        if not args.fecha:
            raise SystemExit("--agregar requiere --fecha YYYY-MM-DD")
        agregar(args.fecha, args.descripcion or "", args.titulo, args.pubdate, args.fuente)
        return validate()
    if args.regenerar:
        data = load_episodios()
        if not data["episodios"]:
            raise SystemExit("episodios.json no tiene episodios")
        write_outputs(data)
        return validate()
    if args.validar:
        return validate()
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
