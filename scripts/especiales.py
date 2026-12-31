#!/usr/bin/env python3
"""Episodios especiales de Flash Tech: feed aparte `especiales.xml` y páginas /especiales/.

Los especiales (por ejemplo, los que usan canciones de terceros como cortinas)
viven en un feed propio que NUNCA se envía a Spotify. Este módulo no toca
`public/feed.xml` ni `data/episodios.json`.

Archivos:
  data/especiales.json                  metadatos de los especiales
  data/especiales/AAAA-MM-DD/           guion.txt, fuentes.md, secciones.json, descripcion-feed.txt
  public/especiales.xml                 feed RSS de especiales
  public/especiales/index.html          listado
  public/especiales/AAAA-MM-DD/         página del especial
  public/especiales/chapters/*.json     capítulos Podcasting 2.0
  public/especiales/transcripts/*.vtt   transcripciones
  public/audio/especial-AAAA-MM-DD.mp3  audio (bajo /audio/ para que el Worker responda Range 206)
  public/assets/especiales/*.jpg        banners opcionales
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import format_datetime, parsedate_to_datetime
from html import escape as html_escape
from pathlib import Path
from typing import Any
from urllib.parse import quote
from xml.sax.saxutils import escape as xml_escape
from zoneinfo import ZoneInfo

import episode_meta as em
from episode_meta import build_vtt, chapters_payload
import site_html as sh

REPO_DIR = Path(__file__).resolve().parent.parent
SITE_DIR = REPO_DIR / "public"
DATA_DIR = REPO_DIR / "data"
ESPECIALES_JSON = DATA_DIR / "especiales.json"
ESPECIALES_META_DIR = DATA_DIR / "especiales"
AUDIO_DIR = SITE_DIR / "audio"
ESPECIALES_XML = SITE_DIR / "especiales.xml"
ESPECIALES_SITE_DIR = SITE_DIR / "especiales"
ESP_CHAPTERS_DIR = ESPECIALES_SITE_DIR / "chapters"
ESP_TRANSCRIPTS_DIR = ESPECIALES_SITE_DIR / "transcripts"
ESP_ASSETS_DIR = SITE_DIR / "assets" / "especiales"
INDEX_FILE = SITE_DIR / "index.html"
MAIN_FEED_FILE = SITE_DIR / "feed.xml"
COVER_FILE = SITE_DIR / "cover.jpg"

BASE_URL = "https://flashtech.victorsnz.dev"
TZ = ZoneInfo("America/Buenos_Aires")

SHOW_AUTHOR = "Victor Sanchez"
OWNER_EMAIL = "victor_sanchez@outlook.com"
FEED_TITLE = "Flash Tech Especiales"
FEED_SUBTITLE = "Episodios especiales de Flash Tech, con Ada"
FEED_DESCRIPTION = (
    "Episodios especiales de Flash Tech, el podcast de noticias de tecnología con Ada. "
    "Los especiales pueden usar canciones como cortinas y tienen su propio feed, "
    "separado del feed diario."
)

HOME_START = "<!-- especiales:start -->"
HOME_END = "<!-- especiales:end -->"

META_FILES = ("secciones.json", "guion.txt", "fuentes.md", "qc_transcripcion.txt", "descripcion-feed.txt")


# ---------------------------------------------------------------- datos

def especial_id(esp: dict) -> str:
    """Identificador de página, capítulos y VTT del especial. Por defecto es la fecha;
    un especial publicado el mismo día que otro ítem puede llevar un "slug" propio."""
    return str(esp.get("slug") or esp["fecha"])


def en_feed(esp: dict) -> bool:
    """False para un especial que ya está en el feed principal y solo se muestra en la web."""
    return esp.get("en_feed", True) is not False


def meta_dir(fecha: str) -> Path:
    return ESPECIALES_META_DIR / fecha


def load_especiales() -> dict:
    if not ESPECIALES_JSON.exists():
        return {"especiales": []}
    data = json.loads(ESPECIALES_JSON.read_text(encoding="utf-8"))
    data.setdefault("especiales", [])
    return data


def save_especiales(data: dict) -> None:
    data["especiales"] = sorted(data["especiales"], key=orden_especial)
    ESPECIALES_JSON.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_secciones(fecha: str) -> list[dict[str, Any]]:
    path = meta_dir(fecha) / "secciones.json"
    if not path.is_file():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError(f"{path}: se esperaba una lista")
    return [em.normalize_seccion(s) for s in raw]


def load_guion_paragraphs(fecha: str) -> list[str]:
    """Párrafos del guion; se descartan las marcas de producción tipo [PAUSA 5]."""
    path = meta_dir(fecha) / "guion.txt"
    if not path.is_file():
        return []
    text = path.read_text(encoding="utf-8")
    paras = []
    for p in re.split(r"\n\s*\n", text.strip()):
        lines = [ln for ln in p.splitlines() if not re.fullmatch(r"\s*\[PAUSA[^\]]*\]\s*", ln)]
        p = " ".join(ln.strip() for ln in lines if ln.strip())
        if p:
            paras.append(p)
    return paras


def ffprobe_duration_seconds(path: Path) -> float:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        check=True, capture_output=True, text=True,
    )
    return float(r.stdout.strip())


def format_duration(seconds: float) -> str:
    total = int(round(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def orden_especial(esp: dict) -> tuple:
    """Orden cronológico: fecha y, a igual fecha, pubDate."""
    try:
        ts = parsedate_to_datetime(esp["pubDate"]).timestamp()
    except Exception:
        ts = 0.0
    return (esp["fecha"], ts)


def enrich(esp: dict) -> dict:
    out = dict(esp)
    out["id"] = especial_id(esp)
    path = AUDIO_DIR / esp["archivo"]
    if not path.is_file():
        raise FileNotFoundError(f"Falta el audio del especial: {path}")
    out["length"] = path.stat().st_size
    out["duration_s"] = ffprobe_duration_seconds(path)
    out["duration"] = format_duration(out["duration_s"])
    out["url"] = f"{BASE_URL}/audio/{esp['archivo']}"
    out["guid"] = f"tag:flashtech.victorsnz.dev,{out['id']}:especial"
    out["link"] = f"{BASE_URL}/especiales/{out['id']}/"
    out["chapters_url"] = f"{BASE_URL}/especiales/chapters/{out['id']}.json"
    out["transcript_url"] = f"{BASE_URL}/especiales/transcripts/{out['id']}.vtt"
    return out


def titulo_web(esp: dict, secciones: list[dict] | None = None) -> str:
    if esp.get("titulo_web"):
        return str(esp["titulo_web"]).strip()
    return esp.get("titulo") or "Flash Tech Especial"


# ---------------------------------------------------------------- feed

def build_especiales_feed(especiales: list[dict], now: str) -> str:
    items = []
    for raw in sorted((x for x in especiales if en_feed(x)), key=orden_especial, reverse=True):
        e = enrich(raw)
        title = xml_escape(e["titulo"])
        desc = xml_escape(e["descripcion"])
        extra = []
        if (ESP_CHAPTERS_DIR / f"{e['id']}.json").is_file():
            extra.append(
                f'      <podcast:chapters url="{xml_escape(e["chapters_url"])}" type="application/json+chapters"/>'
            )
        if (ESP_TRANSCRIPTS_DIR / f"{e['id']}.vtt").is_file():
            extra.append(
                f'      <podcast:transcript url="{xml_escape(e["transcript_url"])}" type="text/vtt" language="es"/>'
            )
        extra_xml = ("\n" + "\n".join(extra)) if extra else ""
        img = e.get("imagen")
        img_xml = (
            f'\n      <itunes:image href="{xml_escape(BASE_URL + "/" + img)}"/>' if img else
            f'\n      <itunes:image href="{xml_escape(BASE_URL + "/cover.jpg")}"/>'
        )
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
      <itunes:episodeType>full</itunes:episodeType>{img_xml}{extra_xml}
    </item>""")
    desc = xml_escape(FEED_DESCRIPTION)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"
     xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd"
     xmlns:atom="http://www.w3.org/2005/Atom"
     xmlns:content="http://purl.org/rss/1.0/modules/content/"
     xmlns:podcast="https://podcastindex.org/namespace/1.0">
  <channel>
    <title>{xml_escape(FEED_TITLE)}</title>
    <link>{xml_escape(BASE_URL + '/especiales/')}</link>
    <language>es</language>
    <copyright>{xml_escape("© 2026 " + SHOW_AUTHOR)}</copyright>
    <description>{desc}</description>
    <generator>actualizar_feed.py --especial (Flash Tech)</generator>
    <lastBuildDate>{xml_escape(now)}</lastBuildDate>
    <atom:link href="{xml_escape(BASE_URL + '/especiales.xml')}" rel="self" type="application/rss+xml"/>
    <itunes:author>{xml_escape(SHOW_AUTHOR)}</itunes:author>
    <itunes:subtitle>{xml_escape(FEED_SUBTITLE)}</itunes:subtitle>
    <itunes:summary>{desc}</itunes:summary>
    <itunes:owner>
      <itunes:name>{xml_escape(SHOW_AUTHOR)}</itunes:name>
      <itunes:email>{xml_escape(OWNER_EMAIL)}</itunes:email>
    </itunes:owner>
    <itunes:explicit>false</itunes:explicit>
    <itunes:type>episodic</itunes:type>
    <itunes:block>Yes</itunes:block>
    <itunes:category text="Technology"/>
    <itunes:image href="{xml_escape(BASE_URL + '/cover.jpg')}"/>
    <image>
      <url>{xml_escape(BASE_URL + '/cover.jpg')}</url>
      <title>{xml_escape(FEED_TITLE)}</title>
      <link>{xml_escape(BASE_URL + '/especiales/')}</link>
    </image>
{chr(10).join(items)}
  </channel>
</rss>
"""


# ---------------------------------------------------------------- sitio

def _banner_html(esp: dict, depth: int, cls: str = "esp-banner") -> str:
    banner = esp.get("banner")
    if not banner:
        return ""
    p = sh.asset_prefix(depth)
    alt = esp.get("banner_alt") or titulo_web(esp)
    return (
        f'<img class="{cls}" src="{p}{html_escape(banner)}" width="1920" height="1080" '
        f'alt="{html_escape(alt)}" loading="lazy">'
    )


def _cta(e: dict) -> str:
    return "Ver el especial en video →" if e.get("video") else "Escuchar el especial →"


def render_video(e: dict, depth: int) -> str:
    """Reproductor de video propio (el archivo se sirve desde R2 en /video/*)."""
    if not e.get("video"):
        return ""
    p = sh.asset_prefix(depth)
    poster = f' poster="{p}{html_escape(e["banner"])}"' if e.get("banner") else ""
    src = html_escape(e["video"])
    return f"""<figure class="esp-video">
        <video controls preload="metadata" playsinline{poster} width="1920" height="1080" aria-label="Video: {html_escape(titulo_web(e))}">
          <source src="{src}" type="video/mp4">
          Tu navegador no reproduce video HTML5. <a href="{src}">Descargar el video</a>
        </video>
      </figure>"""


def render_home_especiales(especiales: list[dict]) -> str:
    if not especiales:
        return ""
    cards = []
    for raw in sorted(especiales, key=orden_especial, reverse=True):
        e = enrich(raw)
        href = f"especiales/{e['id']}/"
        banner = _banner_html(e, 0, "esp-card-img")
        cards.append(f"""    <article class="esp-card">
      <a class="esp-card-media" href="{href}" aria-label="Escuchar {html_escape(titulo_web(e))}">{banner}</a>
      <div class="esp-card-body">
        <p class="esp-kicker">Especial · {html_escape(sh.fecha_larga(e['fecha']))} · {html_escape(em.format_mmss(e['duration_s']))}</p>
        <h3><a href="{href}">{html_escape(titulo_web(e))}</a></h3>
        <p class="esp-desc">{html_escape(e['descripcion'])}</p>
        <p class="esp-links"><a class="esp-btn" href="{href}">{_cta(e)}</a></p>
      </div>
    </article>""")
    return f"""{HOME_START}
<section class="especiales wrap" id="especiales" aria-labelledby="h-especiales">
  <div class="esp-head">
    <h2 id="h-especiales">Especiales</h2>
    <p class="h2-sub">Episodios especiales con su propio feed: <a href="especiales.xml">especiales.xml</a> · <a href="especiales/">ver todos</a></p>
  </div>
  <div class="esp-grid">
{chr(10).join(cards)}
  </div>
</section>
{HOME_END}
"""


def inject_home(especiales: list[dict]) -> None:
    """Inserta o reemplaza la sección Especiales en la home, sin tocar el resto."""
    if not INDEX_FILE.is_file():
        return
    html = INDEX_FILE.read_text(encoding="utf-8")
    block = render_home_especiales(especiales)
    pattern = re.compile(re.escape(HOME_START) + r".*?" + re.escape(HOME_END) + r"\n?", re.S)
    if pattern.search(html):
        html = pattern.sub(lambda _m: block, html, count=1)
    elif block:
        marker = '<div class="wrap body">'
        if marker not in html:
            raise SystemExit("No encuentro dónde insertar la sección Especiales en index.html")
        html = html.replace(marker, block + marker, 1)
    INDEX_FILE.write_text(html, encoding="utf-8")


def build_especial_page(esp: dict, all_esp: list[dict]) -> str:
    e = enrich(esp)
    fecha = e["fecha"]
    eid = e["id"]
    secciones = load_secciones(eid)
    paragraphs = load_guion_paragraphs(eid)
    cues = em.transcript_cues(secciones, paragraphs)
    sources = em.sources_for_episode(eid, secciones) if secciones else []
    if not sources:
        # fuentes.md del especial
        sources = _sources_from_fuentes(eid)
    depth = 2
    audio_href = f"../../audio/{quote(e['archivo'])}"
    canonical = e["link"]
    title = titulo_web(e, secciones)
    dur = em.format_mmss(e["duration_s"])
    # Con video, la miniatura ya es el poster: no se repite el banner al costado.
    banner = "" if e.get("video") else _banner_html(e, depth, "esp-hero-banner")
    hero_cls = "hero esp-hero esp-hero-video" if e.get("video") else "hero esp-hero"
    video_html = ""
    if e.get("video"):
        video_html = (
            "      " + render_video(e, depth)
            + "\n      <p class=\"esp-audio-lbl\">También podés escucharlo en audio:</p>\n      "
        )
    player_ep = dict(e)
    # render_player arma la ruta como {prefijo}audio/{archivo}; con depth=2 da ../../audio/.
    others = [enrich(x) for x in sorted(all_esp, key=orden_especial, reverse=True) if especial_id(x) != eid]
    other_html = ""
    if others:
        lis = "\n".join(
            f'<li><a href="../{html_escape(o["id"])}/"><span class="ar-date">{html_escape(sh.fecha_archivo(o["fecha"]))}</span>'
            f'<span class="ar-tit">{html_escape(titulo_web(o))}</span></a></li>'
            for o in others
        )
        other_html = f'<section aria-labelledby="h-otros"><h3 id="h-otros">Otros especiales</h3><ul class="arch">{lis}</ul></section>'
    feed_url = f"{BASE_URL}/especiales.xml"
    head = sh.site_head(f"Flash Tech Especial — {title}", e["descripcion"], depth=depth, canonical=canonical, base_url=BASE_URL)
    return f"""{head}<body class="especial">
{sh.site_header(depth=depth, current="especiales")}
<section class="{hero_cls}">
  <div class="wrap">
    <div class="hero-main">
      <p class="kicker">Especial<span class="sep">/</span>{html_escape(sh.fecha_larga(fecha))}<span class="sep">/</span>{html_escape(dur)}</p>
      <h1>{html_escape(title)}</h1>
      <p class="lead">{html_escape(e['descripcion'])}</p>
      {video_html}{sh.render_player(player_ep, secciones, depth=depth)}
      <div class="subs"><span class="lbl">Feed de especiales</span><a href="../../especiales.xml">especiales.xml</a><a href="../">Todos los especiales</a></div>
    </div>
    {f'<figure class="esp-hero-fig">{banner}</figure>' if banner else ''}
  </div>
</section>
<div class="wrap body">
  <div>
{sh.render_chapters(secciones, depth=depth, audio_href=audio_href)}
{sh.render_transcript(cues, depth=depth, audio_href=audio_href)}
{sh.render_sources(sources)}
  </div>
<aside>
  {other_html}
  <section class="about" aria-labelledby="h-about-esp">
    <h3 id="h-about-esp">Sobre los especiales</h3>
    <p>Los episodios especiales de Flash Tech tienen su propio feed, separado del diario. <a href="/">Volver a los episodios diarios →</a></p>
  </section>
  <section aria-labelledby="h-rss-esp">
    <h3 id="h-rss-esp">Feed de especiales</h3>
    <div class="rss">
      <code>{html_escape(feed_url)}</code>
      <button type="button" data-copy="{html_escape(feed_url)}" aria-label="Copiar dirección del feed de especiales">Copiar</button>
    </div>
    <p class="rss-status" data-copy-status aria-live="polite"></p>
  </section>
</aside>
</div>
{sh.render_mini_bar()}
{sh.site_footer(depth=depth)}
</body>
</html>
"""


def _sources_from_fuentes(fecha: str) -> list[dict[str, str]]:
    path = meta_dir(fecha) / "fuentes.md"
    if not path.is_file():
        return []
    out, seen = [], set()
    section = ""
    for ln in path.read_text(encoding="utf-8").splitlines():
        if ln.startswith("## "):
            section = ln[3:].strip()
            continue
        m = re.search(r"https?://\S+", ln)
        if not m:
            continue
        url = m.group(0).rstrip(").,;")
        if url in seen:
            continue
        seen.add(url)
        label = ln.strip().lstrip("- ").split(": http")[0].strip() or section
        out.append({"publisher": section or em.domain_of(url), "title": label, "url": url, "domain": em.domain_of(url)})
    return out


def build_especiales_index(all_esp: list[dict]) -> str:
    depth = 1
    items = []
    for raw in sorted(all_esp, key=orden_especial, reverse=True):
        e = enrich(raw)
        items.append(f"""    <article class="esp-card">
      <a class="esp-card-media" href="{e['id']}/">{_banner_html(e, depth, "esp-card-img")}</a>
      <div class="esp-card-body">
        <p class="esp-kicker">Especial · {html_escape(sh.fecha_larga(e['fecha']))} · {html_escape(em.format_mmss(e['duration_s']))}</p>
        <h3><a href="{e['id']}/">{html_escape(titulo_web(e))}</a></h3>
        <p class="esp-desc">{html_escape(e['descripcion'])}</p>
        <p class="esp-links"><a class="esp-btn" href="{e['id']}/">{_cta(e)}</a></p>
      </div>
    </article>""")
    head = sh.site_head("Flash Tech — Especiales", FEED_DESCRIPTION, depth=depth,
                        canonical=f"{BASE_URL}/especiales/", base_url=BASE_URL)
    return f"""{head}<body class="especial">
{sh.site_header(depth=depth, current="especiales")}
<section class="especiales wrap esp-index" aria-labelledby="h-especiales">
  <div class="esp-head">
    <h2 id="h-especiales">Especiales</h2>
    <p class="h2-sub">{html_escape(FEED_DESCRIPTION)} Feed: <a href="../especiales.xml">especiales.xml</a></p>
  </div>
  <div class="esp-grid">
{chr(10).join(items)}
  </div>
</section>
{sh.site_footer(depth=depth)}
</body>
</html>
"""


def write_especiales_outputs() -> int:
    data = load_especiales()
    especiales = data["especiales"]
    if not especiales:
        return 0
    ESP_CHAPTERS_DIR.mkdir(parents=True, exist_ok=True)
    ESP_TRANSCRIPTS_DIR.mkdir(parents=True, exist_ok=True)
    keep_dirs, keep_ch, keep_vtt = set(), set(), set()
    for esp in especiales:
        e = enrich(esp)
        fecha = e["id"]
        secciones = load_secciones(fecha)
        paragraphs = load_guion_paragraphs(fecha)
        if secciones:
            (ESP_CHAPTERS_DIR / f"{fecha}.json").write_text(
                json.dumps(chapters_payload(secciones, e["duration_s"]), ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8")
            keep_ch.add(f"{fecha}.json")
        vtt = build_vtt(secciones, paragraphs, e["duration_s"])
        if vtt:
            (ESP_TRANSCRIPTS_DIR / f"{fecha}.vtt").write_text(vtt, encoding="utf-8")
            keep_vtt.add(f"{fecha}.vtt")
        dest = ESPECIALES_SITE_DIR / fecha
        dest.mkdir(parents=True, exist_ok=True)
        keep_dirs.add(fecha)
    for esp in especiales:
        (ESPECIALES_SITE_DIR / especial_id(esp) / "index.html").write_text(
            build_especial_page(esp, especiales), encoding="utf-8")
    (ESPECIALES_SITE_DIR / "index.html").write_text(build_especiales_index(especiales), encoding="utf-8")
    for stale in ESP_CHAPTERS_DIR.glob("*.json"):
        if stale.name not in keep_ch:
            stale.unlink()
    for stale in ESP_TRANSCRIPTS_DIR.glob("*.vtt"):
        if stale.name not in keep_vtt:
            stale.unlink()
    for child in ESPECIALES_SITE_DIR.iterdir():
        if child.is_dir() and child.name not in keep_dirs | {"chapters", "transcripts"}:
            shutil.rmtree(child)
    # lastBuildDate solo cambia si cambió el contenido del feed.
    previo = ESPECIALES_XML.read_text(encoding="utf-8") if ESPECIALES_XML.is_file() else ""
    m = re.search(r"<lastBuildDate>(.*?)</lastBuildDate>", previo)
    now = m.group(1) if m else format_datetime(datetime.now(TZ))
    nuevo = build_especiales_feed(especiales, now)
    if nuevo != previo:
        if m:
            nuevo = build_especiales_feed(especiales, format_datetime(datetime.now(TZ)))
        ESPECIALES_XML.write_text(nuevo, encoding="utf-8")
    inject_home(especiales)
    print(f"Escritos {ESPECIALES_XML}, /especiales/ y la sección Especiales de la home ({len(especiales)} especiales).")
    return len(especiales)


# ---------------------------------------------------------------- alta

def agregar_especial(
    fecha: str,
    descripcion: str,
    titulo: str | None,
    titulo_web_: str | None,
    pubdate: str | None,
    fuente: Path,
    banner: Path | None,
) -> None:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", fecha or ""):
        raise SystemExit("--especial requiere --fecha YYYY-MM-DD")
    if not descripcion.strip():
        raise SystemExit("Necesito --descripcion (del contenido real del especial).")
    src_dir = fuente / fecha
    src = src_dir / f"flash-tech-{fecha}-producido.mp3"
    if not src.is_file():
        raise SystemExit(f"No encuentro el MP3: {src}")
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    dest_name = f"especial-{fecha}.mp3"
    shutil.copy2(src, AUDIO_DIR / dest_name)

    dest_meta = meta_dir(fecha)
    dest_meta.mkdir(parents=True, exist_ok=True)
    for name in META_FILES:
        f = src_dir / name
        if f.is_file() and f.resolve() != (dest_meta / name).resolve():
            shutil.copy2(f, dest_meta / name)
    (dest_meta / "descripcion-feed.txt").write_text(descripcion.strip() + "\n", encoding="utf-8")

    data = load_especiales()
    existing = [e for e in data["especiales"] if e["fecha"] == fecha]
    prev = existing[0] if existing else {}

    banner_rel = prev.get("banner")
    if banner:
        ESP_ASSETS_DIR.mkdir(parents=True, exist_ok=True)
        bdest = ESP_ASSETS_DIR / f"{fecha}{banner.suffix.lower()}"
        shutil.copy2(banner, bdest)
        banner_rel = f"assets/especiales/{bdest.name}"

    if pubdate:
        pd = pubdate
    elif prev.get("pubDate"):
        pd = prev["pubDate"]
    else:
        # Sin hora conocida: mediodía ART del día del especial.
        d = datetime.strptime(fecha, "%Y-%m-%d").replace(hour=12, tzinfo=TZ)
        pd = format_datetime(d)
    parsedate_to_datetime(pd)  # valida

    d = datetime.strptime(fecha, "%Y-%m-%d")
    entry = {
        "fecha": fecha,
        "titulo": titulo or prev.get("titulo") or f"Flash Tech Especial — {sh.fecha_larga(fecha)}",
        "descripcion": descripcion.strip(),
        "archivo": dest_name,
        "pubDate": pd,
    }
    tw = titulo_web_ or prev.get("titulo_web")
    if tw:
        entry["titulo_web"] = tw.strip()
    if banner_rel:
        entry["banner"] = banner_rel
    if prev.get("banner_alt"):
        entry["banner_alt"] = prev["banner_alt"]
    data["especiales"] = [e for e in data["especiales"] if e["fecha"] != fecha]
    data["especiales"].append(entry)
    save_especiales(data)
    write_especiales_outputs()


# ---------------------------------------------------------------- validación

def validate_especiales() -> int:
    data = load_especiales()
    especiales = data["especiales"]
    if not especiales and not ESPECIALES_XML.exists():
        return 0
    errors: list[str] = []
    if not ESPECIALES_XML.is_file():
        print("Validación especiales: FALLÓ\n - No existe public/especiales.xml")
        return 1
    text = ESPECIALES_XML.read_text(encoding="utf-8")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as e:
        print(f"Validación especiales: FALLÓ\n - XML mal formado: {e}")
        return 1
    ns = {"itunes": "http://www.itunes.com/dtds/podcast-1.0.dtd",
          "atom": "http://www.w3.org/2005/Atom",
          "podcast": "https://podcastindex.org/namespace/1.0"}
    ch = root.find("channel")
    if root.tag != "rss" or ch is None:
        errors.append("Raíz rss/channel incorrecta")
        ch = ch if ch is not None else ET.Element("channel")
    if (ch.findtext("title") or "") != FEED_TITLE:
        errors.append(f"title del canal debería ser {FEED_TITLE!r}")
    self_link = ch.find("atom:link", ns)
    if self_link is None or self_link.get("href") != f"{BASE_URL}/especiales.xml":
        errors.append("atom:link self incorrecto")
    owner = ch.find("itunes:owner/itunes:email", ns)
    if owner is None or (owner.text or "").strip() != OWNER_EMAIL:
        errors.append("itunes:owner distinto del feed principal")
    img = ch.find("itunes:image", ns)
    if img is None or img.get("href") != f"{BASE_URL}/cover.jpg":
        errors.append("itunes:image del canal no es /cover.jpg")
    block = ch.find("itunes:block", ns)
    if block is None or (block.text or "").strip().lower() != "yes":
        errors.append("Falta itunes:block Yes en el canal")
    if "podcastindex.org/namespace/1.0" not in text:
        errors.append("Falta xmlns:podcast")

    items = ch.findall("item")
    en_feed_esp = [e for e in especiales if en_feed(e)]
    if len(items) != len(en_feed_esp):
        errors.append(f"especiales.xml tiene {len(items)} items y especiales.json {len(en_feed_esp)} en el feed")
    by_fecha = {especial_id(e): e for e in en_feed_esp}
    fuera = {especial_id(e) for e in especiales if not en_feed(e)}
    seen = set()
    for eid in sorted(fuera):
        if f":{eid}:especial<" in text or f"/especiales/{eid}/" in text:
            errors.append(f"{eid}: está marcado en_feed=false pero aparece en especiales.xml")
    ids = [especial_id(e) for e in especiales]
    if len(ids) != len(set(ids)):
        errors.append("Hay identificadores de especiales repetidos")
    for e in especiales:
        eid = especial_id(e)
        if not (ESPECIALES_SITE_DIR / eid / "index.html").is_file():
            errors.append(f"{eid}: falta la página /especiales/{eid}/")
        if not (AUDIO_DIR / e["archivo"]).is_file():
            errors.append(f"{eid}: falta el MP3 {e['archivo']}")
        video = e.get("video")
        if video:
            if not re.fullmatch(r"/video/[A-Za-z0-9._/-]+\.mp4", video):
                errors.append(f"{eid}: ruta de video inválida {video}")
            page = ESPECIALES_SITE_DIR / eid / "index.html"
            if page.is_file() and f'<source src="{html_escape(video)}"' not in page.read_text(encoding="utf-8"):
                errors.append(f"{eid}: la página no tiene el reproductor de video")
        if e.get("banner") and not (SITE_DIR / e["banner"]).is_file():
            errors.append(f"{eid}: falta el banner {e['banner']}")
    for item in items:
        guid = (item.findtext("guid") or "").strip()
        m = re.fullmatch(r"tag:flashtech\.victorsnz\.dev,(\d{4}-\d{2}-\d{2}):especial", guid)
        if not m:
            errors.append(f"GUID inesperado: {guid}")
            continue
        fecha = m.group(1)
        seen.add(fecha)
        if guid in [g for g in []]:
            pass
        if fecha not in by_fecha:
            errors.append(f"{guid}: no está en especiales.json")
            continue
        e = by_fecha[fecha]
        enc = item.find("enclosure")
        if enc is None or enc.get("url") != f"{BASE_URL}/audio/{e['archivo']}":
            errors.append(f"{fecha}: enclosure incorrecto")
        if not (AUDIO_DIR / e["archivo"]).is_file():
            errors.append(f"{fecha}: falta el MP3 {e['archivo']}")
        try:
            pd = parsedate_to_datetime(item.findtext("pubDate") or "")
            if pd.utcoffset() != datetime.now(TZ).utcoffset():
                errors.append(f"{fecha}: pubDate no está en hora ART (-0300)")
            if pd.astimezone(TZ).strftime("%Y-%m-%d") != fecha:
                errors.append(f"{fecha}: pubDate no es del día del especial")
        except Exception:
            errors.append(f"{fecha}: pubDate inválido")
        link = (item.findtext("link") or "").strip()
        if link != f"{BASE_URL}/especiales/{fecha}/":
            errors.append(f"{fecha}: link incorrecto {link}")
        if not (ESPECIALES_SITE_DIR / fecha / "index.html").is_file():
            errors.append(f"{fecha}: falta la página /especiales/{fecha}/")
        if load_secciones(fecha):
            c = item.find("podcast:chapters", ns)
            if c is None or c.get("url") != f"{BASE_URL}/especiales/chapters/{fecha}.json":
                errors.append(f"{fecha}: falta podcast:chapters")
            cf = ESP_CHAPTERS_DIR / f"{fecha}.json"
            if not cf.is_file():
                errors.append(f"{fecha}: falta chapters json")
            else:
                try:
                    payload = json.loads(cf.read_text(encoding="utf-8"))
                    if payload.get("version") != "1.2.0" or not payload.get("chapters"):
                        errors.append(f"{fecha}: chapters json inválido")
                except Exception as ex:
                    errors.append(f"{fecha}: chapters json mal formado {ex}")
        if load_secciones(fecha) or load_guion_paragraphs(fecha):
            t = item.find("podcast:transcript", ns)
            if t is None or t.get("url") != f"{BASE_URL}/especiales/transcripts/{fecha}.vtt":
                errors.append(f"{fecha}: falta podcast:transcript")
            vf = ESP_TRANSCRIPTS_DIR / f"{fecha}.vtt"
            if not vf.is_file() or not vf.read_text(encoding="utf-8").startswith("WEBVTT"):
                errors.append(f"{fecha}: falta VTT")

    # El feed principal no debe contener especiales.
    if MAIN_FEED_FILE.is_file():
        main = MAIN_FEED_FILE.read_text(encoding="utf-8")
        for e in especiales:
            if not en_feed(e):
                if f"/especiales/{especial_id(e)}/" in main:
                    errors.append(f"{especial_id(e)}: la página del especial aparece en feed.xml principal")
                continue
            if f":especial<" in main or e["archivo"] in main or f"/especiales/{e['fecha']}/" in main:
                errors.append(f"{e['fecha']}: el especial aparece en feed.xml principal")
                break
    if INDEX_FILE.is_file() and especiales and HOME_START not in INDEX_FILE.read_text(encoding="utf-8"):
        errors.append("La home no tiene la sección Especiales")

    if errors:
        print("Validación especiales: FALLÓ")
        for x in errors:
            print(" -", x)
        return 1
    print(f"Validación especiales: OK ({len(items)} especiales, feed aparte, capítulos/VTT y páginas presentes).")
    return 0
