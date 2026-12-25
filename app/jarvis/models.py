"""Завантажує моделі розпізнавання й голосу (раз, після встановлення). Оновлення програми їх не чіпають."""
import logging, os, shutil, tarfile, urllib.error, urllib.request
from pathlib import Path
from . import paths

log = logging.getLogger("jarvis.models")
ASR_NAME = "parakeet-tdt-0.6b-v3"
ASR_URL = ("https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"
           "sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8.tar.bz2")
VOICE_NAME = "supertonic-3"
VOICE_URL = ("https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/"
             "sherpa-onnx-supertonic-3-tts-int8-2026-05-11.tar.bz2")
SIZES = {"asr": 488_000_000, "voice": 129_000_000}       # для підпису на екрані
NEED = {"asr": 1_300_000_000, "voice": 400_000_000}


class Cancelled(Exception):
    pass


def asr_dir():
    return paths.MODELS / ASR_NAME


def asr_files(d=None):
    d = d or asr_dir()
    out = {k: next(iter(sorted(d.glob(f"{k}*.onnx"))), None) for k in ("encoder", "decoder", "joiner")}
    out["tokens"] = d / "tokens.txt"
    return out


def asr_ready():
    d = asr_dir()
    return (d / "ready").exists() and all(f and f.exists() for f in asr_files(d).values())


def voice_dir():
    return paths.MODELS / VOICE_NAME


def voice_files(d=None):
    d = d or voice_dir()
    out = {k: next(iter(sorted(d.glob(f"{k}*.onnx"))), None) for k in ("duration_predictor", "text_encoder", "vector_estimator", "vocoder")}
    out.update({"tts_json": d / "tts.json", "unicode_indexer": d / "unicode_indexer.bin", "voice_style": d / "voice.bin"})
    return out


def voice_ready():
    d = voice_dir()
    return (d / "ready").exists() and all(f and f.exists() for f in voice_files(d).values())


def missing():
    return [k for k, ok in (("asr", asr_ready()), ("voice", voice_ready())) if not ok]


def install(kind, progress, cancelled=lambda: False):
    """kind: 'asr' або 'voice'"""
    if kind == "asr":
        _install(ASR_URL, asr_dir(), asr_files, NEED[kind], progress, cancelled)
    else:
        _install(VOICE_URL, voice_dir(), voice_files, NEED[kind], progress, cancelled)


def _download(url, dest, progress, cancelled):
    """Докачує з місця обриву."""
    for attempt in range(6):
        have = dest.stat().st_size if dest.exists() else 0
        req = urllib.request.Request(url, headers={"User-Agent": "Jarvis-Desktop", **({"Range": f"bytes={have}-"} if have else {})})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                if have and r.status != 206:
                    have = 0
                total = have + int(r.headers.get("Content-Length") or 0)
                with open(dest, "ab" if have else "wb") as f:
                    while chunk := r.read(1 << 18):
                        if cancelled():
                            raise Cancelled
                        f.write(chunk)
                        have += len(chunk)
                        progress("download", have, total)
            if not total or have >= total:
                return
        except urllib.error.HTTPError as e:
            if e.code == 416:                    # уже все завантажено
                return
            if attempt == 5:
                raise
        except (OSError, urllib.error.URLError) as e:
            log.warning("download attempt %d: %s", attempt, e)
            if attempt == 5:
                raise
        if cancelled():
            raise Cancelled
    raise OSError("з'єднання постійно обривається")


def _install(url, target, files, need, progress, cancelled):
    """progress(етап, зроблено, усього)"""
    paths.MODELS.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(paths.MODELS).free < need:
        raise OSError(f"замало місця на диску: потрібно близько {need / 1e9:.1f} ГБ".replace(".", ","))
    archive = paths.MODELS / (target.name + ".tar.bz2")
    _download(url, archive, progress, cancelled)
    tmp = paths.MODELS / (target.name + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir()
    try:
        size = archive.stat().st_size
        with open(archive, "rb") as raw, tarfile.open(fileobj=raw, mode="r:bz2") as t:
            for m in t:
                name = os.path.basename(m.name)
                if not m.isfile() or "test_wavs" in m.name or not name or name.endswith(".md"):
                    continue
                with t.extractfile(m) as src, open(tmp / name, "wb") as dst:   # лише ім'я файлу: архів не вийде за межі папки
                    while chunk := src.read(1 << 20):
                        if cancelled():
                            raise Cancelled
                        dst.write(chunk)
                        progress("unpack", min(raw.tell(), size), size)
    except (tarfile.TarError, EOFError) as e:
        archive.unlink(missing_ok=True)
        shutil.rmtree(tmp, ignore_errors=True)
        raise OSError(f"архів пошкоджено, спробуй ще раз ({e})")
    if not all(f and f.exists() for f in files(tmp).values()):
        archive.unlink(missing_ok=True)
        raise OSError("в архіві бракує файлів моделі")
    (tmp / "ready").write_text("ok")
    shutil.rmtree(target, ignore_errors=True)
    os.replace(tmp, target)
    archive.unlink(missing_ok=True)
