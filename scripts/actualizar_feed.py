#!/usr/bin/env python3
"""Genera feed.xml, el sitio estático, capítulos y transcripciones de Flash Tech.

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
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape
from zoneinfo import ZoneInfo

# Permitir imports hermanos al ejecutar como script.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from episode_meta import (  # noqa: E402
    EPISODIOS_META_DIR,
    build_vtt,
    chapters_payload,
    load_guion_paragraphs,
    load_secciones,
    meta_dir,
    episodio_id,
    orden_publicacion,
)
from site_html import (  # noqa: E402
    build_archive_page,
    build_como_se_hace_page,
    build_episode_page,
    build_home,
)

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
SITE_DIR = REPO_DIR / "public"
EPISODIOS_JSON = REPO_DIR / "data" / "episodios.json"
AUDIO_DIR = SITE_DIR / "audio"
COVER_FILE = SITE_DIR / "cover.jpg"
FEED_FILE = SITE_DIR / "feed.xml"
INDEX_FILE = SITE_DIR / "index.html"
CHAPTERS_DIR = SITE_DIR / "chapters"
TRANSCRIPTS_DIR = SITE_DIR / "transcripts"
EPISODIOS_SITE_DIR = SITE_DIR / "episodios"
COMO_SE_HACE_DIR = SITE_DIR / "como-se-hace"
DEFAULT_SRC = Path("/workspace/flash-tech")

MESES = [
    "", "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]
DIAS = [
    "lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo",
]

_DURATION_CACHE: dict[str, float] = {}


def load_episodios() -> dict:
    if not EPISODIOS_JSON.exists():
        return {"episodios": []}
    data = json.loads(EPISODIOS_JSON.read_text(encoding="utf-8"))
    data.setdefault("episodios", [])
    return data


def save_episodios(data: dict) -> None:
    # Orden cronológico ascendente en el JSON; el feed e index van del más nuevo al más viejo.
    data["episodios"] = sorted(data["episodios"], key=orden_publicacion)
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
    key = str(path)
    if key in _DURATION_CACHE:
        return _DURATION_CACHE[key]
    r = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        check=True, capture_output=True, text=True,
    )
    val = float(r.stdout.strip())
    _DURATION_CACHE[key] = val
    return val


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
    out["id"] = episodio_id(ep)
    out["guid"] = f"tag:flashtech.victorsnz.dev,{out['id']}:episodio"
    out["link"] = f"{BASE_URL}/episodios/{out['id']}/"
    return out


def copy_episode_meta(fecha: str, fuente: Path) -> None:
    """Copia metadata opcional desde la carpeta de producción de Ada."""
    src = fuente / fecha
    if not src.is_dir():
        return
    dest = meta_dir(fecha)
    dest.mkdir(parents=True, exist_ok=True)
    for name in (
        "secciones.json",
        "guion.txt",
        "fuentes.md",
        "qc_transcripcion.txt",
        "descripcion-feed.txt",
    ):
        f = src / name
        if f.is_file():
            shutil.copy2(f, dest / name)


def write_chapters_and_transcripts(enriched: list[dict]) -> None:
    CHAPTERS_DIR.mkdir(parents=True, exist_ok=True)
    TRANSCRIPTS_DIR.mkdir(parents=True, exist_ok=True)

    keep_chapters: set[str] = set()
    keep_vtt: set[str] = set()

    for ep in enriched:
        fecha = episodio_id(ep)
        secciones = load_secciones(fecha)
        paragraphs = load_guion_paragraphs(fecha)

        if secciones:
            payload = chapters_payload(secciones, ep["duration_s"])
            out = CHAPTERS_DIR / f"{fecha}.json"
            out.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            keep_chapters.add(out.name)

        vtt = build_vtt(secciones, paragraphs, ep["duration_s"])
        if vtt:
            out = TRANSCRIPTS_DIR / f"{fecha}.vtt"
            out.write_text(vtt, encoding="utf-8")
            keep_vtt.add(out.name)

    for stale in CHAPTERS_DIR.glob("*.json"):
        if stale.name not in keep_chapters:
            stale.unlink()
    for stale in TRANSCRIPTS_DIR.glob("*.vtt"):
        if stale.name not in keep_vtt:
            stale.unlink()


def build_feed(episodios: list[dict], now: str) -> str:
    items = []
    for ep in sorted(episodios, key=orden_publicacion, reverse=True):
        e = enrich(ep)
        desc = xml_escape(e["descripcion"])
        # itunes:title / title del ítem: preferir título de archivo histórico
        title = xml_escape(e["titulo"])
        chapters_file = CHAPTERS_DIR / f"{e['id']}.json"
        transcript_file = TRANSCRIPTS_DIR / f"{e['id']}.vtt"
        extra = []
        if chapters_file.is_file():
            extra.append(
                f'      <podcast:chapters url="{xml_escape(BASE_URL + "/chapters/" + e["id"] + ".json")}" '
                f'type="application/json+chapters"/>'
            )
        if transcript_file.is_file():
            extra.append(
                f'      <podcast:transcript url="{xml_escape(BASE_URL + "/transcripts/" + e["id"] + ".vtt")}" '
                f'type="text/vtt" language="es"/>'
            )
        extra_xml = ("\n" + "\n".join(extra)) if extra else ""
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
      <itunes:image href="{xml_escape(BASE_URL + '/cover.jpg')}"/>{extra_xml}
    </item>""")

    channel_desc = xml_escape(SHOW_DESCRIPTION)
    body = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"
     xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd"
     xmlns:atom="http://www.w3.org/2005/Atom"
     xmlns:content="http://purl.org/rss/1.0/modules/content/"
     xmlns:podcast="https://podcastindex.org/namespace/1.0">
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


def write_site(enriched: list[dict]) -> None:
    EPISODIOS_SITE_DIR.mkdir(parents=True, exist_ok=True)
    COMO_SE_HACE_DIR.mkdir(parents=True, exist_ok=True)
    latest_id = max(enriched, key=orden_publicacion)["id"] if enriched else None

    INDEX_FILE.write_text(build_home(enriched, base_url=BASE_URL), encoding="utf-8")
    # La home se reescribe entera: volver a insertar la sección Especiales si hay especiales.
    import especiales as _esp  # import diferido para evitar ciclos
    _esp.inject_home(_esp.load_especiales()["especiales"])
    (COMO_SE_HACE_DIR / "index.html").write_text(
        build_como_se_hace_page(base_url=BASE_URL),
        encoding="utf-8",
    )

    keep_dirs: set[str] = set()
    for ep in enriched:
        dest = EPISODIOS_SITE_DIR / ep["id"]
        dest.mkdir(parents=True, exist_ok=True)
        page = build_episode_page(
            ep,
            enriched,
            base_url=BASE_URL,
            is_latest=(ep["id"] == latest_id),
        )
        (dest / "index.html").write_text(page, encoding="utf-8")
        keep_dirs.add(ep["id"])

    if len(enriched) > 6:
        (EPISODIOS_SITE_DIR / "index.html").write_text(
            build_archive_page(enriched, base_url=BASE_URL),
            encoding="utf-8",
        )
    else:
        archive = EPISODIOS_SITE_DIR / "index.html"
        if archive.exists():
            archive.unlink()

    for child in EPISODIOS_SITE_DIR.iterdir():
        if child.is_dir() and child.name not in keep_dirs:
            shutil.rmtree(child)


def write_outputs(data: dict) -> None:
    now = rfc2822_now()
    enriched = [enrich(ep) for ep in data["episodios"]]
    write_chapters_and_transcripts(enriched)
    FEED_FILE.write_text(build_feed(data["episodios"], now), encoding="utf-8")
    write_site(enriched)
    print(
        f"Escritos {FEED_FILE}, {INDEX_FILE}, /como-se-hace/, "
        f"capítulos/transcripciones y páginas de episodio "
        f"({len(data['episodios'])} episodios)."
    )


def agregar(
    fecha: str,
    descripcion: str,
    titulo: str | None,
    pubdate: str | None,
    fuente: Path,
    titulo_web: str | None = None,
) -> None:
    if not descripcion.strip():
        raise SystemExit("Necesito --descripcion (1 o 2 oraciones, del contenido real del episodio).")
    src = fuente / fecha / f"flash-tech-{fecha}-producido.mp3"
    if not src.is_file():
        raise SystemExit(f"No encuentro el MP3 de Gemini: {src} (se ignoran copias *elena*).")
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    dest_name = f"flash-tech-{fecha}-producido.mp3"
    dest = AUDIO_DIR / dest_name
    shutil.copy2(src, dest)
    copy_episode_meta(fecha, fuente)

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
    if titulo_web:
        entry["titulo_web"] = titulo_web.strip()
    elif existing and existing[0].get("titulo_web"):
        entry["titulo_web"] = existing[0]["titulo_web"]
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
        "podcast": "https://podcastindex.org/namespace/1.0",
    }
    if root.tag != "rss" or root.get("version") != "2.0":
        errors.append("La raíz no es rss version=2.0")
    if root.get("{https://podcastindex.org/namespace/1.0}podcast") is not None:
        pass  # xmlns is attribute, checked below
    if "podcastindex.org/namespace/1.0" not in text:
        errors.append("Falta xmlns:podcast del Podcasting 2.0")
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
    if img is not None and not (img.get("href") or "").endswith("/cover.jpg"):
        errors.append("itunes:image debería apuntar a /cover.jpg")
    self_link = channel.find("atom:link", ns)
    if self_link is None or self_link.get("rel") != "self" or self_link.get("href") != f"{BASE_URL}/feed.xml":
        errors.append("atom:link rel=self incorrecto")

    if "victorsnz.com" in text:
        errors.append("El feed todavía menciona victorsnz.com; debe ser victorsnz.dev")

    if not COVER_FILE.is_file():
        errors.append("Falta public/cover.jpg")
    else:
        # Cabecera JPEG: verificar dimensiones mínimas Apple (1400) leyendo SOF
        raw = COVER_FILE.read_bytes()
        sof = raw.find(b"\xff\xc0")
        if sof < 0:
            sof = raw.find(b"\xff\xc2")
        if sof >= 0:
            h = int.from_bytes(raw[sof + 5 : sof + 7], "big")
            w = int.from_bytes(raw[sof + 7 : sof + 9], "big")
            if w < 1400 or h < 1400:
                errors.append(f"cover.jpg es {w}×{h}; Apple pide ≥1400")
            if w != h:
                errors.append(f"cover.jpg no es cuadrada ({w}×{h})")

    items = channel.findall("item")
    if not items:
        errors.append("El feed no tiene items")

    data = load_episodios()
    by_guid = {f"tag:flashtech.victorsnz.dev,{episodio_id(e)}:episodio": e for e in data["episodios"]}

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
            name = url.rsplit("/", 1)[-1] if url else ""
            path = AUDIO_DIR / name
            if path.is_file() and path.stat().st_size != int(length):
                errors.append(f"{title}: length {length} != tamaño real {path.stat().st_size}")
            if "elena" in name.lower():
                errors.append(f"{title}: el enclosure parece una copia de respaldo Elena")
        if not dur or not all(p.isdigit() for p in dur.split(":")):
            errors.append(f"{title}: itunes:duration inválido: {dur!r}")

        # Capítulos / transcripción si hay secciones o guion
        fecha = None
        if guid.startswith("tag:flashtech.victorsnz.dev,") and guid.endswith(":episodio"):
            fecha = guid[len("tag:flashtech.victorsnz.dev,") : -len(":episodio")]
        if fecha and load_secciones(fecha):
            ch = item.find("podcast:chapters", ns)
            if ch is None:
                errors.append(f"{title}: tiene secciones.json pero falta podcast:chapters")
            else:
                href = ch.get("url") or ""
                if href != f"{BASE_URL}/chapters/{fecha}.json":
                    errors.append(f"{title}: podcast:chapters url incorrecta: {href}")
                if ch.get("type") != "application/json+chapters":
                    errors.append(f"{title}: podcast:chapters type incorrecto")
                local = CHAPTERS_DIR / f"{fecha}.json"
                if not local.is_file():
                    errors.append(f"{title}: falta archivo local {local}")
                else:
                    try:
                        payload = json.loads(local.read_text(encoding="utf-8"))
                        if payload.get("version") != "1.2.0" or not payload.get("chapters"):
                            errors.append(f"{title}: chapters.json inválido")
                    except json.JSONDecodeError as e:
                        errors.append(f"{title}: chapters.json mal formado: {e}")
        if fecha and (load_secciones(fecha) or load_guion_paragraphs(fecha)):
            tr = item.find("podcast:transcript", ns)
            # Guion solo (sin tiempos) también genera VTT degradado
            if load_guion_paragraphs(fecha):
                if tr is None:
                    errors.append(f"{title}: hay guion pero falta podcast:transcript")
                else:
                    href = tr.get("url") or ""
                    if href != f"{BASE_URL}/transcripts/{fecha}.vtt":
                        errors.append(f"{title}: podcast:transcript url incorrecta: {href}")
                    if tr.get("type") != "text/vtt":
                        errors.append(f"{title}: podcast:transcript type incorrecto")
                    if (tr.get("language") or "") != "es":
                        errors.append(f"{title}: podcast:transcript language debería ser es")
                    local = TRANSCRIPTS_DIR / f"{fecha}.vtt"
                    if not local.is_file():
                        errors.append(f"{title}: falta {local}")
                    else:
                        body = local.read_text(encoding="utf-8")
                        if not body.startswith("WEBVTT"):
                            errors.append(f"{title}: VTT no empieza con WEBVTT")

        if guid in by_guid:
            del by_guid[guid]

    if by_guid:
        errors.append("Hay episodios en episodios.json que no están en el feed: " + ", ".join(by_guid))

    if not INDEX_FILE.is_file():
        errors.append("Falta index.html")
    else:
        idx = INDEX_FILE.read_text(encoding="utf-8")
        if 'class="hero"' not in idx:
            errors.append("index.html no parece el rediseño (falta .hero)")
        if "ada_hero_pose" not in idx:
            errors.append("index.html no incluye a Ada")
        if "assets/logo.png" not in idx:
            errors.append("index.html no incluye el logo")
        if 'href="index.html"' in idx or "index.html#como-se-hace" in idx:
            errors.append("index.html todavía enlaza a index.html (rompe en Cloudflare)")
        if 'href="/como-se-hace/"' not in idx:
            errors.append("index.html no enlaza a /como-se-hace/")
        if "Linus" not in idx:
            errors.append("index.html no menciona a Linus en Sobre Flash Tech")

    como = COMO_SE_HACE_DIR / "index.html"
    if not como.is_file():
        errors.append("Falta /como-se-hace/index.html")
    else:
        como_html = como.read_text(encoding="utf-8")
        if 'id="suscribirse"' not in como_html:
            errors.append("/como-se-hace/ no tiene #suscribirse")
        if 'aria-current="page"' not in como_html or 'href="/como-se-hace/"' not in como_html:
            errors.append("/como-se-hace/ no marca Cómo se hace como página actual")
        for name in ("Victor Sanchez", "Ada", "Andy", "Walt", "Linus"):
            if name not in como_html:
                errors.append(f"/como-se-hace/ no menciona a {name}")
        if "index.html#como-se-hace" in como_html or 'href="index.html"' in como_html:
            errors.append("/como-se-hace/ todavía enlaza a index.html")

    for ep in data["episodios"]:
        page = EPISODIOS_SITE_DIR / episodio_id(ep) / "index.html"
        if not page.is_file():
            errors.append(f"Falta página de episodio {page}")

    if len(data["episodios"]) > 6:
        if not (EPISODIOS_SITE_DIR / "index.html").is_file():
            errors.append("Falta /episodios/index.html del archivo completo")
        else:
            arch = (EPISODIOS_SITE_DIR / "index.html").read_text(encoding="utf-8")
            if "index.html#como-se-hace" in arch or 'href="../index.html"' in arch:
                errors.append("/episodios/ todavía enlaza a index.html en la navegación")

    for asset in (
        SITE_DIR / "assets" / "logo.png",
        SITE_DIR / "assets" / "ada_hero_pose.webp",
        SITE_DIR / "assets" / "ada_hero_pose.png",
        SITE_DIR / "assets" / "ada_hero_navidad.webp",
        SITE_DIR / "assets" / "ada_hero_navidad.png",
        SITE_DIR / "assets" / "luces_d.svg",
        SITE_DIR / "assets" / "luces_m.svg",
        SITE_DIR / "assets" / "site.css",
        SITE_DIR / "assets" / "site.js",
    ):
        if not asset.is_file():
            errors.append(f"Falta asset {asset.relative_to(REPO_DIR)}")

    if errors:
        print("Validación: FALLÓ")
        for err in errors:
            print(" -", err)
        return 1
    print(
        f"Validación: OK ({len(items)} episodios, XML bien formado, "
        f"capítulos/transcripciones y sitio presentes)."
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Actualiza el feed y la página de Flash Tech (solo local).")
    ap.add_argument("--regenerar", action="store_true", help="Reescribe feed.xml e index.html desde episodios.json")
    ap.add_argument("--agregar", action="store_true", help="Suma (o actualiza) el episodio de --fecha")
    ap.add_argument("--fecha", help="YYYY-MM-DD")
    ap.add_argument("--descripcion", help="1 o 2 oraciones, del contenido real")
    ap.add_argument("--titulo", default=None)
    ap.add_argument("--titulo-web", default=None, dest="titulo_web", help="Titular corto para la web")
    ap.add_argument("--pubdate", default=None, help="RFC 2822; si se omite, se usa la fecha de modificación del MP3")
    ap.add_argument("--fuente", type=Path, default=DEFAULT_SRC, help="Carpeta raíz con subcarpetas YYYY-MM-DD")
    ap.add_argument("--validar", action="store_true", help="Valida feed.xml y sale con código 0 o 1")
    ap.add_argument("--especial", action="store_true",
                    help="Suma (o actualiza) un episodio ESPECIAL en el feed aparte especiales.xml; no toca feed.xml")
    ap.add_argument("--banner", type=Path, default=None, help="Banner del especial (con --especial)")
    ap.add_argument("--regenerar-especiales", action="store_true",
                    help="Regenera especiales.xml, páginas de especiales y la sección de la home")
    args = ap.parse_args(argv)

    if args.agregar:
        if not args.fecha:
            raise SystemExit("--agregar requiere --fecha YYYY-MM-DD")
        agregar(
            args.fecha,
            args.descripcion or "",
            args.titulo,
            args.pubdate,
            args.fuente,
            titulo_web=args.titulo_web,
        )
        return validate()
    if args.regenerar:
        data = load_episodios()
        if not data["episodios"]:
            raise SystemExit("episodios.json no tiene episodios")
        write_outputs(data)
        return validate()
    if args.especial:
        import especiales as esp
        esp.agregar_especial(
            args.fecha or "",
            args.descripcion or "",
            args.titulo,
            args.titulo_web,
            args.pubdate,
            args.fuente,
            args.banner,
        )
        return validate() | esp.validate_especiales()
    if args.regenerar_especiales:
        import especiales as esp
        esp.write_especiales_outputs()
        return esp.validate_especiales()
    if args.validar:
        import especiales as esp
        return validate() | esp.validate_especiales()
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
