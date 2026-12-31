"""Carga y normaliza metadata de episodios (secciones, guion, fuentes)."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

REPO_DIR = Path(__file__).resolve().parent.parent
EPISODIOS_META_DIR = REPO_DIR / "data" / "episodios"

TIPO_LABELS = {
    "apertura": "Apertura",
    "noticia": "Noticia",
    "vulnerabilidades": "Vulnerabilidades",
    "chismecito": "Chismecito",
    "efemeride": "Efeméride",
    "efeméride": "Efeméride",
    "cierre": "Cierre",
}

TIPO_SLUG = {
    "apertura": "apertura",
    "noticia": "noticia",
    "vulnerabilidades": "vulnerabilidades",
    "chismecito": "chismecito",
    "efemeride": "efemeride",
    "efeméride": "efemeride",
    "cierre": "cierre",
}


def episodio_id(ep: dict) -> str:
    """Identificador de archivos, página y GUID. Por defecto es la fecha; un ítem extra
    publicado el mismo día que un diario (p. ej. un especial con la cortina propia en el
    feed principal) lleva un "slug" propio para no pisar al diario."""
    return str(ep.get("slug") or ep["fecha"])


def orden_publicacion(ep: dict) -> tuple:
    """Orden cronológico: fecha y, a igual fecha, pubDate."""
    from email.utils import parsedate_to_datetime
    try:
        ts = parsedate_to_datetime(ep["pubDate"]).timestamp()
    except Exception:
        ts = 0.0
    return (ep["fecha"], ts)


def meta_dir(fecha: str) -> Path:
    return EPISODIOS_META_DIR / fecha


def read_text_if_exists(path: Path) -> str | None:
    if path.is_file():
        return path.read_text(encoding="utf-8")
    return None


def load_secciones(fecha: str) -> list[dict[str, Any]]:
    path = meta_dir(fecha) / "secciones.json"
    if not path.is_file():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError(f"{path}: se esperaba una lista")
    return [normalize_seccion(s) for s in raw]


def normalize_seccion(raw: dict[str, Any]) -> dict[str, Any]:
    tipo_raw = str(raw.get("tipo") or "").strip()
    tipo_key = tipo_raw.casefold()
    slug = TIPO_SLUG.get(tipo_key, re.sub(r"[^a-z0-9]+", "-", tipo_key).strip("-") or "otro")
    label = TIPO_LABELS.get(tipo_key, tipo_raw[:1].upper() + tipo_raw[1:] if tipo_raw else "Sección")

    urls = normalize_urls(raw.get("urls"), fallback_fuente=raw.get("fuente"))

    out: dict[str, Any] = {
        "inicio": float(raw.get("inicio") or 0),
        "tipo": "efemeride" if slug == "efemeride" else slug,
        "tipo_label": label,
        "titular": str(raw.get("titular") or "").strip(),
        "fuente": str(raw.get("fuente") or "").strip(),
        "urls": urls,
    }
    if raw.get("cifra") not in (None, ""):
        out["cifra"] = str(raw["cifra"]).strip()
    if raw.get("titular_web"):
        out["titular_web"] = str(raw["titular_web"]).strip()
    return out


def normalize_urls(urls: Any, fallback_fuente: Any = None) -> list[dict[str, str]]:
    """Acepta el contrato nuevo [{label,url}] y strings sueltos como fallback."""
    out: list[dict[str, str]] = []
    if isinstance(urls, list):
        for item in urls:
            if isinstance(item, str) and item.strip():
                u = item.strip()
                out.append({"label": domain_of(u) or u, "url": u})
            elif isinstance(item, dict):
                u = str(item.get("url") or "").strip()
                if not u:
                    continue
                label = str(item.get("label") or domain_of(u) or u).strip()
                out.append({"label": label, "url": u})
    elif isinstance(urls, str) and urls.strip():
        u = urls.strip()
        out.append({"label": domain_of(u) or u, "url": u})
    return out


def domain_of(url: str) -> str:
    try:
        host = urlparse(url).netloc.lower()
    except Exception:
        return ""
    if host.startswith("www."):
        host = host[4:]
    return host


def load_guion_paragraphs(fecha: str) -> list[str]:
    text = read_text_if_exists(meta_dir(fecha) / "guion.txt")
    if not text:
        return []
    paras = [p.strip() for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
    return paras


def parse_fuentes_md(fecha: str) -> list[dict[str, str]]:
    """Parsea fuentes.md legacy a una lista de {publisher, title, url, domain}."""
    text = read_text_if_exists(meta_dir(fecha) / "fuentes.md")
    if not text:
        return []
    items: list[dict[str, str]] = []
    # Bloques numerados o etiquetados (Chismecito:/Efeméride:)
    blocks = re.split(r"\n(?=\d+\.\s|Chismecito:|Efeméride:|Efemeride:)", text)
    for block in blocks:
        block = block.strip()
        if not block or block.startswith("#"):
            continue
        lines = [ln.rstrip() for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue
        head = lines[0]
        head = re.sub(r"^\d+\.\s*", "", head)
        head = re.sub(r"^(Chismecito|Efeméride|Efemeride):\s*", "", head, flags=re.I)
        publisher = head
        title = head
        if " — " in head:
            publisher, title = head.split(" — ", 1)
        elif " - " in head:
            publisher, title = head.split(" - ", 1)
        urls = []
        for ln in lines[1:]:
            m = re.search(r"https?://\S+", ln)
            if m:
                urls.append(m.group(0).rstrip(").,;"))
        if not urls:
            continue
        url = urls[0]
        items.append(
            {
                "publisher": publisher.strip(),
                "title": title.strip(),
                "url": url,
                "domain": domain_of(url),
            }
        )
    return items


def sources_for_episode(fecha: str, secciones: list[dict[str, Any]] | None = None) -> list[dict[str, str]]:
    """Fuentes para la web: urls de secciones (contrato nuevo) o fuentes.md."""
    secciones = secciones if secciones is not None else load_secciones(fecha)
    from_sections: list[dict[str, str]] = []
    seen: set[str] = set()
    for sec in secciones:
        for u in sec.get("urls") or []:
            url = u.get("url") or ""
            if not url or url in seen:
                continue
            seen.add(url)
            from_sections.append(
                {
                    "publisher": u.get("label") or domain_of(url),
                    "title": u.get("label") or domain_of(url),
                    "url": url,
                    "domain": domain_of(url),
                }
            )
    if from_sections:
        return from_sections
    return parse_fuentes_md(fecha)


def display_titular(sec: dict[str, Any]) -> str:
    return (sec.get("titular_web") or sec.get("titular") or "").strip()


def build_titulo_web_from_secciones(secciones: list[dict[str, Any]], max_parts: int = 4) -> str | None:
    news = [
        display_titular(s)
        for s in secciones
        if s.get("tipo") in {"noticia", "vulnerabilidades"} and display_titular(s)
    ]
    if not news:
        return None
    parts = news[:max_parts]
    if len(parts) == 1:
        return parts[0]
    if len(parts) == 2:
        return f"{parts[0]} y {parts[1]}"
    return ", ".join(parts[:-1]) + f" y {parts[-1]}"


def bajada_for(ep: dict[str, Any], max_chars: int = 280) -> str:
    fecha = episodio_id(ep)
    desc_file = read_text_if_exists(meta_dir(fecha) / "descripcion-feed.txt")
    text = (desc_file or ep.get("descripcion") or "").strip()
    if len(text) <= max_chars:
        return text
    cut = text[: max_chars - 1]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip(".,;:") + "…"


def format_mmss(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    m, s = divmod(total, 60)
    if m >= 60:
        h, m = divmod(m, 60)
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def format_vtt_ts(seconds: float) -> str:
    total_ms = max(0, int(round(seconds * 1000)))
    ms = total_ms % 1000
    total_s = total_ms // 1000
    h, rem = divmod(total_s, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"


def chapters_payload(secciones: list[dict[str, Any]], duration_s: float | None = None) -> dict[str, Any]:
    chapters = []
    for sec in secciones:
        ch: dict[str, Any] = {
            "startTime": round(float(sec["inicio"]), 3),
            "title": display_titular(sec),
            "toc": True,
        }
        urls = sec.get("urls") or []
        if urls:
            ch["url"] = urls[0]["url"]
        chapters.append(ch)
    payload: dict[str, Any] = {"version": "1.2.0", "chapters": chapters}
    if duration_s is not None:
        payload["chapters"] = chapters  # duration opcional no forma parte del schema base
    return payload


def build_vtt(secciones: list[dict[str, Any]], paragraphs: list[str], duration_s: float) -> str | None:
    """WebVTT alineado por índice sección↔párrafo del guion."""
    if not paragraphs:
        return None
    lines = ["WEBVTT", ""]
    if secciones:
        n = min(len(secciones), len(paragraphs))
        for i in range(n):
            start = float(secciones[i]["inicio"])
            if i + 1 < len(secciones):
                end = float(secciones[i + 1]["inicio"])
            else:
                end = max(start + 1.0, float(duration_s))
            if end <= start:
                end = start + 1.0
            text = paragraphs[i].replace("\n", " ").strip()
            if not text:
                continue
            lines.append(f"{format_vtt_ts(start)} --> {format_vtt_ts(end)}")
            lines.append(text)
            lines.append("")
        # Párrafos sobrantes al final
        if len(paragraphs) > n:
            start = float(secciones[-1]["inicio"]) if secciones else 0.0
            end = max(start + 1.0, float(duration_s))
            extra = " ".join(p.replace("\n", " ").strip() for p in paragraphs[n:] if p.strip())
            if extra:
                lines.append(f"{format_vtt_ts(start)} --> {format_vtt_ts(end)}")
                lines.append(extra)
                lines.append("")
    else:
        # Degradado: un cue con todo el guion
        text = " ".join(p.replace("\n", " ").strip() for p in paragraphs if p.strip())
        if not text:
            return None
        lines.append(f"{format_vtt_ts(0)} --> {format_vtt_ts(max(1.0, float(duration_s)))}")
        lines.append(text)
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def transcript_cues(
    secciones: list[dict[str, Any]], paragraphs: list[str]
) -> list[dict[str, Any]]:
    """Cues para el bloque de transcripción de la web."""
    cues: list[dict[str, Any]] = []
    if secciones and paragraphs:
        n = min(len(secciones), len(paragraphs))
        for i in range(n):
            cues.append(
                {
                    "start": float(secciones[i]["inicio"]),
                    "text": paragraphs[i].strip(),
                }
            )
        return cues
    for p in paragraphs:
        cues.append({"start": None, "text": p.strip()})
    return cues
