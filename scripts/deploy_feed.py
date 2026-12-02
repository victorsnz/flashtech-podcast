#!/usr/bin/env python3
"""Prepara (y, con un JWT de sesión, sube) los assets del Worker flashtech.

Este script no llama al conector de Cloudflare. La sesión de upload y el
PUT del script tienen que hacerse con el conector (MCP execute). Los MP3
superan el límite de 8 MiB para inlinear un archivo en execute, así que
la subida de archivos nuevos/cambiados se hace aquí con el JWT de esa sesión.

Uso:
  python3 deploy_feed.py --preparar
  python3 deploy_feed.py --subir --jwt-file /tmp/flashtech-upload.jwt --buckets-file /tmp/buckets.json

Ver LEEME.md para el procedimiento completo de la rutina diaria.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import ssl
import sys
import urllib.error
import urllib.request
from pathlib import Path

ACCOUNT_ID = "7d4ea07f92e69b62e9a9cee3e7c84941"
SCRIPT_NAME = "flashtech"
ZONE_ID = "cc61d8ad25237e67e653d722b0f0bd6f"
BASE_URL = "https://flashtech.victorsnz.dev"
UPLOAD_URL = (
    f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT_ID}"
    f"/workers/assets/upload?base64=true"
)
MAX_FILE = 25 * 1024 * 1024  # 25 MiB, límite de assets de Workers

REPO_DIR = Path(__file__).resolve().parent.parent
SITE_DIR = REPO_DIR / "public"
WORKER_DIR = REPO_DIR / "worker"
MANIFEST_FILE = WORKER_DIR / "manifest.json"
INDEX_FILE = WORKER_DIR / "asset-index.json"
WORKER_JS = WORKER_DIR / "flashtech.js"

MIME = {
    ".html": "text/html;charset=utf-8",
    ".xml": "application/rss+xml; charset=utf-8",
    ".jpg": "image/jpeg",
    ".mp3": "audio/mpeg",
    "": "text/plain",
}

PUBLIC_SKIP = {
    "actualizar_feed.py",
    "deploy_feed.py",
    "episodios.json",
    "LEEME.md",
    "worker",
}


def public_files() -> list[Path]:
    files: list[Path] = []
    for p in sorted(SITE_DIR.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(SITE_DIR)
        if rel.parts[0] == "worker":
            continue
        if p.name in PUBLIC_SKIP or p.name.startswith("."):
            continue
        files.append(p)
    return files


def mime_for(rel: Path) -> str:
    if rel.as_posix() == "feed.xml" or rel.suffix == ".xml":
        return "application/rss+xml; charset=utf-8"
    return MIME.get(rel.suffix, "application/octet-stream")


def file_hash(data: bytes, extension: str) -> str:
    """Hash de Wrangler/Workers: sha256(base64(contenido) + extensión)[:32]."""
    b64 = base64.b64encode(data).decode("ascii")
    return hashlib.sha256((b64 + extension).encode("utf-8")).hexdigest()[:32]


def build_manifest() -> tuple[dict, list[dict]]:
    manifest: dict[str, dict] = {}
    index: list[dict] = []
    overs: list[str] = []
    for p in public_files():
        rel = p.relative_to(SITE_DIR)
        data = p.read_bytes()
        size = len(data)
        if size > MAX_FILE:
            overs.append(f"{rel} ({size} bytes)")
            continue
        path = "/" + rel.as_posix()
        h = file_hash(data, p.suffix)
        manifest[path] = {"hash": h, "size": size}
        index.append({
            "path": path,
            "hash": h,
            "size": size,
            "mime": mime_for(rel),
            "file": str(p),
        })
    if overs:
        raise SystemExit("Archivos sobre el límite de 25 MiB:\n  " + "\n  ".join(overs))
    return manifest, index


def preparar() -> None:
    WORKER_DIR.mkdir(parents=True, exist_ok=True)
    manifest, index = build_manifest()
    MANIFEST_FILE.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    INDEX_FILE.write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")
    print(f"Manifiesto: {MANIFEST_FILE} ({len(index)} archivos, {sum(i['size'] for i in index)} bytes)")
    for i in index:
        print(f"  {i['hash']}  {i['size']:10d}  {i['path']}")
    print()
    print("Siguiente paso (conector Cloudflare, execute):")
    print(f"  POST /accounts/{ACCOUNT_ID}/workers/scripts/{SCRIPT_NAME}/assets-upload-session")
    print(f"  body: {{ \"manifest\": <contenido de {MANIFEST_FILE.name}> }}")
    print("Si buckets está vacío, el jwt es el token de cierre.")
    print("Si hay hashes en buckets, correr:")
    print("  python3 deploy_feed.py --subir --jwt-file <jwt> --buckets-file <buckets.json>")


def post_asset(jwt: str, hash_: str, b64: str, mime: str) -> tuple[int, dict]:
    boundary = "----FlashTechAssetUpload7d4e"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{hash_}"\r\n'
        f"Content-Type: {mime}\r\n"
        f"\r\n"
        f"{b64}\r\n"
        f"--{boundary}--\r\n"
    ).encode("utf-8")
    req = urllib.request.Request(
        UPLOAD_URL,
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {jwt}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
    )
    ctx = ssl.create_default_context()
    try:
        with urllib.request.urlopen(req, context=ctx, timeout=600) as resp:
            raw, status = resp.read(), resp.status
    except urllib.error.HTTPError as e:
        raw, status = e.read(), e.code
    try:
        payload = json.loads(raw.decode("utf-8"))
    except Exception:
        payload = {"raw": raw[:400].decode("utf-8", "replace")}
    return status, payload


def subir(jwt_file: Path, buckets_file: Path | None, out_jwt: Path | None) -> None:
    jwt = jwt_file.read_text().strip()
    if not jwt:
        raise SystemExit("El archivo JWT está vacío")
    if not INDEX_FILE.exists():
        raise SystemExit("Falta asset-index.json; corré --preparar antes.")
    index = {a["hash"]: a for a in json.loads(INDEX_FILE.read_text(encoding="utf-8"))}
    if buckets_file:
        buckets = json.loads(buckets_file.read_text(encoding="utf-8"))
        # buckets is list[list[hash]] or a flat list of hashes
        if buckets and isinstance(buckets[0], list):
            hashes = [h for bucket in buckets for h in bucket]
        else:
            hashes = list(buckets)
    else:
        hashes = [a["hash"] for a in json.loads(INDEX_FILE.read_text(encoding="utf-8"))]
    seen = set()
    ordered = []
    for h in hashes:
        if h not in seen:
            seen.add(h)
            ordered.append(h)
    current = jwt
    for i, h in enumerate(ordered, 1):
        a = index.get(h)
        if not a:
            raise SystemExit(f"Hash {h} no está en asset-index.json")
        print(f"[{i}/{len(ordered)}] {a['path']} ({a['size']} bytes)...", flush=True)
        data = Path(a["file"]).read_bytes()
        b64 = base64.b64encode(data).decode("ascii")
        status, payload = post_asset(current, h, b64, a["mime"])
        success = payload.get("success")
        errors = payload.get("errors")
        result = payload.get("result") or {}
        next_jwt = result.get("jwt") if isinstance(result, dict) else None
        print(f"    status={status} success={success} errors={errors} jwt_updated={bool(next_jwt)}", flush=True)
        if next_jwt:
            current = next_jwt
        if status not in (200, 201, 202) or success is False:
            raise SystemExit("Falló la subida; no sigo.")
    dest = out_jwt or jwt_file
    dest.write_text(current)
    dest.chmod(0o600)
    print(f"Listo. Token de cierre (o el último JWT) guardado en {dest}.")
    print("Siguiente paso: PUT del script flashtech con assets.jwt = ese token,")
    print("bindings ASSETS, compatibility_date, run_worker_first: [\"/audio/*\"].")
    print("No recrear el dominio ni tocar el Worker portfolio ni los DNS protegidos.")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--preparar", action="store_true", help="Genera manifest.json y asset-index.json")
    ap.add_argument("--subir", action="store_true", help="Sube los archivos de --buckets-file con el JWT de sesión")
    ap.add_argument("--jwt-file", type=Path, help="Archivo con el JWT de assets-upload-session (modo 600)")
    ap.add_argument("--buckets-file", type=Path, help="JSON con el array buckets de la sesión")
    ap.add_argument("--out-jwt", type=Path, help="Dónde guardar el JWT de cierre (default: --jwt-file)")
    args = ap.parse_args(argv)
    if args.preparar:
        preparar()
        return 0
    if args.subir:
        if not args.jwt_file:
            raise SystemExit("--subir requiere --jwt-file")
        subir(args.jwt_file, args.buckets_file, args.out_jwt)
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
