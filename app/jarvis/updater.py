"""Оновлення з GitHub Releases. Інсталятор запускається лише після перевірки контрольної суми."""
import hashlib, json, logging, os, re, ssl, sys, tempfile, urllib.error, urllib.request
from pathlib import Path
from . import paths, winapi

log = logging.getLogger("jarvis.updater")
API = "https://api.github.com/repos/{}/releases/latest"


class UpdateError(RuntimeError):
    pass


def parse_repo(text):
    """Приймає 'власник/назва' або посилання на репозиторій."""
    t = re.sub(r"^(?:https?://)?(?:www\.)?github\.com/", "", text.strip()).strip("/")
    m = re.match(r"^([A-Za-z0-9][A-Za-z0-9-]*)/([A-Za-z0-9._-]+?)(?:\.git)?(?:/.*)?$", t)
    return f"{m[1]}/{m[2]}" if m else ""


def version_key(v):
    m = re.match(r"v?(\d+)\.(\d+)(?:\.(\d+))?(-.+)?$", v.strip())
    return (int(m[1]), int(m[2]), int(m[3] or 0), 0 if m[4] else 1) if m else (0, 0, 0, 0)


def _get(url, accept="application/vnd.github+json"):
    req = urllib.request.Request(url, headers={"User-Agent": "Jarvis-Desktop", "Accept": accept})
    return urllib.request.urlopen(req, timeout=20, context=ssl.create_default_context())


def check(repo, current):
    """-> None, якщо новішого немає, або {'version', 'notes', 'url', 'name', 'size', 'sha256', 'page'}"""
    if not repo:
        raise UpdateError("Не вказано репозиторій")
    try:
        with _get(API.format(repo)) as r:
            rel = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise UpdateError("У цьому репозиторії ще немає випусків, або він закритий")
        if e.code in (403, 429):
            raise UpdateError("GitHub просить зачекати, спробуй за годину")
        raise UpdateError(f"GitHub відповів помилкою {e.code}")
    except (OSError, ValueError):
        raise UpdateError("Немає зв'язку з GitHub")
    if version_key(rel.get("tag_name", "")) <= version_key(current):
        return None
    assets = {a["name"]: a for a in rel.get("assets", [])}
    exe = next((a for n, a in assets.items() if re.fullmatch(r"Jarvis-Setup-.+\.exe", n)), None)
    if not exe:
        raise UpdateError("Випуск є, але інсталятора в ньому ще немає")
    sha = (exe.get("digest") or "").removeprefix("sha256:")
    if not sha and (f := assets.get(exe["name"] + ".sha256")):
        with _get(f["browser_download_url"], "*/*") as r:
            sha = r.read(200).decode("ascii", "ignore").split()[0]
    if not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise UpdateError("Випуск без контрольної суми, встановлювати його небезпечно")
    return {"version": rel["tag_name"].lstrip("v"), "notes": rel.get("body") or "", "url": exe["browser_download_url"], "name": exe["name"],
            "size": exe.get("size", 0), "sha256": sha, "page": rel.get("html_url", "")}


def download(info, progress=lambda done, total: None):
    paths.UPDATES.mkdir(parents=True, exist_ok=True)
    for old in paths.UPDATES.glob("*"):
        try:
            old.unlink()
        except OSError:
            pass
    dest = paths.UPDATES / re.sub(r"[^\w.-]", "_", info["name"])
    h, done = hashlib.sha256(), 0
    try:
        with _get(info["url"], "application/octet-stream") as r, open(dest, "wb") as f:
            while chunk := r.read(1 << 18):
                f.write(chunk); h.update(chunk); done += len(chunk)
                progress(done, info["size"])
    except OSError:
        raise UpdateError("Завантаження обірвалося, спробуй ще раз")
    if h.hexdigest() != info["sha256"]:
        dest.unlink(missing_ok=True)
        raise UpdateError("Файл не збігається з тим, що опубліковано. Оновлення скасовано")
    return dest


def writable(folder):
    try:
        with tempfile.TemporaryFile(dir=folder):
            return True
    except OSError:
        return False


def install(path):
    """Запускає тихе оновлення в ту саму папку. Після цього програма має закритися."""
    winapi.shell_open(str(path), f"/S /UPDATE /D={paths.ROOT}", elevated=not writable(paths.ROOT))
