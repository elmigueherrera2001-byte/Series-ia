"""Subida automática a Gofile + guardado del enlace en link.txt + git push.

Uso:
    python3 upload_gofile.py out/video.mp4 --link-file link.txt --push --title "La niña del faro"

Variables opcionales:
    GOFILE_TOKEN   token de cuenta Gofile (sin token se sube como invitado)
    GOFILE_FOLDER  id de carpeta destino (opcional)

El enlace se guarda SIEMPRE en link.txt (una URL por línea, sin duplicados).
Después se hace `git add link.txt`, commit y push. Si el push falla, el enlace
queda guardado y el script devuelve un código de error explicando el motivo.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import requests

API_SERVERS = "https://api.gofile.io/servers"
UPLOAD_FALLBACK = "https://upload.gofile.io/uploadfile"
USER_AGENT = "series-maker/1.0 (Freebuff skill)"


def _headers() -> dict:
    h = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    token = os.environ.get("GOFILE_TOKEN")
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


def _pick_server(session: requests.Session) -> str | None:
    try:
        r = session.get(API_SERVERS, headers=_headers(), timeout=25)
        if r.ok:
            data = r.json().get("data", {})
            servers = data.get("servers") or []
            for s in servers:
                name = s.get("name")
                if name:
                    return name
    except Exception:
        pass
    return None


def upload_to_gofile(file_path: str | Path, log=print, attempts: int = 3) -> dict:
    """Sube un archivo a Gofile y devuelve {url, downloadPage, fileId, ...}."""
    path = Path(file_path)
    if not path.is_file():
        raise SystemExit(f"No existe el archivo a subir: {path}")
    size_mb = path.stat().st_size / (1024 * 1024)
    token = os.environ.get("GOFILE_TOKEN")
    folder = os.environ.get("GOFILE_FOLDER")

    last_err: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            with requests.Session() as s:
                server = _pick_server(s) if not token else None
                targets = []
                if server:
                    targets.append(f"https://{server}.gofile.io/contents/uploadfile")
                targets.append(UPLOAD_FALLBACK)
                for url in targets:
                    log(f"[gofile] subiendo {path.name} ({size_mb:.2f} MB) → {url} (intento {attempt})")
                    with open(path, "rb") as fh:
                        files = {"file": (path.name, fh, "video/mp4")}
                        data = {}
                        if token:
                            data["token"] = token
                        if folder:
                            data["folderId"] = folder
                        r = s.post(url, headers=_headers(), files=files, data=data, timeout=600)
                    try:
                        payload = r.json()
                    except ValueError:
                        raise RuntimeError(f"respuesta no JSON ({r.status_code}): {r.text[:200]}")
                    status = str(payload.get("status", "")).lower()
                    d = payload.get("data") or {}
                    page = d.get("downloadPage") or d.get("link")
                    if status == "ok" and page:
                        return {
                            "url": page,
                            "downloadPage": page,
                            "fileId": d.get("id") or d.get("fileId"),
                            "name": d.get("name") or path.name,
                            "md5": d.get("md5"),
                            "server": server or "upload.gofile.io",
                        }
                    last_err = RuntimeError(f"Gofile respondió status={status!r}: {str(payload)[:200]}")
        except Exception as exc:
            last_err = exc
        if attempt < attempts:
            time.sleep(2.5 * attempt)
    raise RuntimeError(f"No se pudo subir a Gofile: {last_err}")


def save_link(url: str, link_file: str | Path = "link.txt") -> bool:
    """Guarda el enlace en link.txt sin duplicados. Devuelve True si hubo cambios."""
    lf = Path(link_file)
    lines = []
    if lf.exists():
        lines = [ln.strip() for ln in lf.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if url in lines:
        return False
    lines.append(url)
    lf.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return True


def _git(args: list[str], cwd: Path, log=print) -> subprocess.CompletedProcess:
    res = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True)
    if res.stdout.strip():
        log(res.stdout.strip())
    if res.stderr.strip():
        log(res.stderr.strip())
    return res


def git_commit_push(link_file: str | Path = "link.txt", title: str = "", push: bool = True, log=print) -> dict:
    """git add link.txt + commit + push. No hace force ni toca otros archivos."""
    cwd = Path.cwd()
    top = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=str(cwd), capture_output=True, text=True)
    if top.returncode != 0:
        return {"committed": False, "pushed": False, "error": "no es un repositorio git"}
    repo = Path(top.stdout.strip())
    lf = Path(link_file)
    rel = os.path.relpath(lf.resolve(), repo) if lf.is_absolute() else str(lf)

    _git(["add", "--", rel], repo, log)
    staged = subprocess.run(["git", "diff", "--cached", "--quiet", "--", rel], cwd=str(repo))
    committed = False
    if staged.returncode != 0:
        name = subprocess.run(["git", "config", "user.name"], cwd=str(repo), capture_output=True, text=True).stdout.strip()
        email = subprocess.run(["git", "config", "user.email"], cwd=str(repo), capture_output=True, text=True).stdout.strip()
        ident: list[str] = []
        if not name:
            ident += ["-c", "user.name=series-maker"]
        if not email:
            ident += ["-c", "user.email=series-maker@users.noreply.github.com"]
        msg = f"link: {title}" if title else "link: nuevo short publicado"
        res = _git([*ident, "commit", "-m", msg, "--", rel], repo, log)
        if res.returncode != 0:
            return {"committed": False, "pushed": False, "error": f"git commit falló: {res.stderr.strip()}"}
        committed = True
    else:
        log("[git] link.txt sin cambios; no hay commit nuevo")

    if not push:
        return {"committed": committed, "pushed": False, "error": ""}

    res = _git(["push"], repo, log)
    if res.returncode == 0:
        return {"committed": committed, "pushed": True, "error": ""}

    # Puede faltar upstream para la rama actual.
    branch = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=str(repo), capture_output=True, text=True).stdout.strip()
    if branch and branch != "HEAD":
        res2 = _git(["push", "-u", "origin", branch], repo, log)
        if res2.returncode == 0:
            return {"committed": committed, "pushed": True, "error": ""}
        res = res2
    return {"committed": committed, "pushed": False,
            "error": (res.stderr or res.stdout).strip() or "git push falló (revisa credenciales/remoto)"}


def main() -> int:
    ap = argparse.ArgumentParser(description="Sube el Short a Gofile, guarda link.txt y hace push")
    ap.add_argument("file", help="video/archivo a subir")
    ap.add_argument("--link-file", default="link.txt")
    ap.add_argument("--title", default="")
    ap.add_argument("--push", action="store_true", help="commit + git push de link.txt")
    ap.add_argument("--no-git", action="store_true", help="solo subir y guardar link.txt, sin git")
    args = ap.parse_args()

    info = upload_to_gofile(args.file)
    print(f"[gofile] enlace: {info['url']}")
    changed = save_link(info["url"], args.link_file)
    print(f"[link] {args.link_file}: {'actualizado' if changed else 'ya tenía este enlace'}")
    if not args.no_git:
        res = git_commit_push(args.link_file, title=args.title, push=args.push)
        if res.get("error"):
            print(f"[git] {res['error']}", file=sys.stderr)
        if not res.get("pushed") and args.push:
            print("[git] el enlace quedó guardado en link.txt; completa el push manualmente.", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
