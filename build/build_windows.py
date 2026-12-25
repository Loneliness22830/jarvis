"""Збирає інсталятор Jarvis для Windows. Працює на Linux (зокрема в GitHub Actions).

    python build/build_windows.py [--version 1.2.0] [--repo owner/name]

Потрібно: pip install uv, а також пакети nsis та gcc-mingw-w64-x86-64.
Результат: dist/Jarvis-Setup-<версія>.exe
"""
import argparse, glob, hashlib, json, os, shutil, subprocess, sys, tarfile, urllib.request, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".cache"
STAGE = ROOT / "stage"
DIST = ROOT / "dist"
PY = "3.12"
HOME_REPO = "Loneliness22830/jarvis"      # звідси програма бере оновлення
VOICE = "vits-piper-uk_UA-ukrainian_tts-medium-int8"
MODELS = "https://github.com/k2-fsa/sherpa-onnx/releases/download"


def run(*cmd, **kw):
    print("+", " ".join(map(str, cmd)), flush=True)
    subprocess.run([str(c) for c in cmd], check=True, **kw)


def fetch(url, dest):
    if not dest.exists():
        print("download", url, flush=True)
        tmp = dest.with_suffix(dest.suffix + ".part")
        with urllib.request.urlopen(url, timeout=120) as r, open(tmp, "wb") as f:
            shutil.copyfileobj(r, f)
        tmp.rename(dest)
    return dest


def runtime():
    """Python для Windows без зайвого: тести, tkinter, pip не потрібні."""
    pydir = CACHE / "python"
    run("uv", "python", "install", "--install-dir", pydir, "--no-bin", f"cpython-{PY}-windows-x86_64-none")
    src = [p for p in pydir.glob(f"cpython-{PY}*windows*") if not p.is_symlink()][0]
    out = STAGE / "runtime"
    out.mkdir(parents=True)
    for name in ("python3.dll", "python312.dll", "vcruntime140.dll", "vcruntime140_1.dll", "LICENSE.txt"):
        shutil.copy2(src / name, out / name)
    shutil.copytree(src / "DLLs", out / "DLLs", ignore=shutil.ignore_patterns("_test*", "_tkinter*", "tcl*", "tk*", "*.lib", "*.pdb"))
    drop = {"test", "tests", "idlelib", "tkinter", "turtledemo", "ensurepip", "lib2to3", "site-packages",
            "__pycache__", "venv", "pydoc_data", "turtle.py"}
    shutil.copytree(src / "Lib", out / "Lib", ignore=lambda d, names: [n for n in names if n in drop])
    (out / "python312._pth").write_text("Lib\nDLLs\nLib\\site-packages\n..\\app\n", encoding="utf-8")
    return out


def packages(out):
    wheels = CACHE / "wheels"
    wheels.mkdir(parents=True, exist_ok=True)
    run(sys.executable, "-m", "pip", "download", "-q", "--no-deps", "-d", wheels, "--platform", "win_amd64",
        "--only-binary=:all:", "--python-version", PY, "-r", ROOT / "requirements.txt")
    wanted = {}
    for line in (ROOT / "requirements.txt").read_text().splitlines():
        line = line.split("#")[0].strip()
        if line:
            name, ver = line.split("==")
            wanted[name.lower().replace("-", "_")] = ver
    site = out / "Lib" / "site-packages"
    site.mkdir(parents=True)
    for name, ver in wanted.items():
        hits = [w for w in wheels.glob("*.whl") if w.name.lower().startswith(f"{name}-{ver}-")]
        if len(hits) != 1:
            raise SystemExit(f"wheel for {name}=={ver}: {hits}")
        with zipfile.ZipFile(hits[0]) as z:
            z.extractall(site)
    trim(site)
    ps = site / "PySide6"
    for dll in ps.glob("msvcp140*.dll"):          # щоб не вимагати окремо VC++ Redistributable
        shutil.copy2(dll, out / dll.name)
    return site


def trim(site):
    ps = site / "PySide6"
    keep_mod = ("QtCore", "QtGui", "QtWidgets", "QtNetwork")
    keep_dll = {f"Qt6{m[2:]}.dll".lower() for m in keep_mod} | {"pyside6.abi3.dll"}
    for f in list(ps.iterdir()):
        n = f.name.lower()
        if f.is_dir():
            if f.name not in ("plugins", "support"):
                shutil.rmtree(f)
        elif n.endswith(".pyd"):
            if f.stem not in keep_mod:
                f.unlink()
        elif n.endswith(".dll"):
            if n not in keep_dll and not n.startswith(("msvcp140", "vcruntime140", "concrt")):
                f.unlink()
        elif not n.endswith(".py"):
            f.unlink()
    for d in (ps / "plugins").iterdir():
        if d.name not in ("platforms", "styles", "imageformats"):
            shutil.rmtree(d)
    for f in (ps / "plugins").rglob("*.dll"):
        if f.stem not in ("qwindows", "qmodernwindowsstyle", "qico", "qjpeg", "qoffscreen"):
            f.unlink()
    for pat in ("*.data", "sherpa_onnx/include", "numpy/tests", "numpy/*/tests", "numpy/f2py", "numpy/_core/include",
                "numpy/random/_examples", "numpy/_core/lib"):
        for d in site.glob(pat):
            shutil.rmtree(d)
    for pat in ("**/*.pyi", "**/*.lib", "sherpa_onnx/lib/*api.dll", "**/*.pxd", "**/*.a",
                "_sounddevice_data/portaudio-binaries/*asio*", "_sounddevice_data/portaudio-binaries/*32bit*",
                "_sounddevice_data/portaudio-binaries/*arm64*", "_sounddevice_data/portaudio-binaries/*.dylib"):
        for f in site.glob(pat):
            f.unlink()


def application(version, repo):
    app = STAGE / "app"
    shutil.copytree(ROOT / "app" / "jarvis", app / "jarvis", ignore=shutil.ignore_patterns("__pycache__"))
    (app / "jarvis" / "build_info.json").write_text(json.dumps({"version": version, "repo": repo or ""}))
    CACHE.mkdir(exist_ok=True)
    voice = fetch(f"{MODELS}/tts-models/{VOICE}.tar.bz2", CACHE / f"{VOICE}.tar.bz2")
    vad = fetch(f"{MODELS}/asr-models/silero_vad.onnx", CACHE / "silero_vad.onnx")
    m = STAGE / "models"
    (m / "voice").mkdir(parents=True)
    with tarfile.open(voice) as t:
        for member in t:
            base = os.path.basename(member.name)
            if member.isfile() and (base.endswith(".onnx") or base in ("tokens.txt", "MODEL_CARD")) and "espeak" not in member.name:
                target = "voice.onnx" if base.endswith(".onnx") else base
                (m / "voice" / target).write_bytes(t.extractfile(member).read())
    shutil.copy2(vad, m / "vad.onnx")
    shutil.copy2(ROOT / "THIRD_PARTY.md", STAGE / "THIRD_PARTY.md")


def compile_pyc():
    run("uv", "run", "--no-project", "--python", PY, "python", "-m", "compileall", "-q", "-j", "0",
        "--invalidation-mode", "unchecked-hash", STAGE / "app", STAGE / "runtime" / "Lib")


def launcher(version):
    nums = (version.split("-")[0].split(".") + ["0"] * 4)[:4]
    rc = CACHE / "launcher.rc"
    ico = (ROOT / "build" / "jarvis.ico").as_posix()
    rc.write_text(f"""#include <windows.h>
1 ICON "{ico}"
1 24 "{(ROOT / 'build' / 'jarvis.manifest').as_posix()}"
VS_VERSION_INFO VERSIONINFO FILEVERSION {','.join(nums)} PRODUCTVERSION {','.join(nums)}
BEGIN BLOCK "StringFileInfo" BEGIN BLOCK "040904B0" BEGIN
VALUE "ProductName", "Jarvis"\nVALUE "FileDescription", "Jarvis"\nVALUE "FileVersion", "{version}"\nVALUE "ProductVersion", "{version}"
END END BLOCK "VarFileInfo" BEGIN VALUE "Translation", 0x409, 1200 END END
""")
    run("x86_64-w64-mingw32-windres", rc, "-O", "coff", "-o", CACHE / "launcher.res")
    run("x86_64-w64-mingw32-gcc", "-O2", "-municode", "-mwindows", "-static", "-finput-charset=UTF-8",
        ROOT / "build" / "launcher.c", CACHE / "launcher.res", "-lshell32", "-o", STAGE / "Jarvis.exe")


def installer(version):
    DIST.mkdir(exist_ok=True)
    out = DIST / f"Jarvis-Setup-{version}.exe"
    nums = ".".join((version.split("-")[0].split(".") + ["0"] * 4)[:4])
    size = sum(f.stat().st_size for f in STAGE.rglob("*") if f.is_file()) // 1024
    run("makensis", "-V2", "-INPUTCHARSET", "UTF8", f"-DVERSION={version}", f"-DVERSION4={nums}", f"-DSTAGE={STAGE}",
        f"-DOUT={out}", f"-DSIZE_KB={size}", ROOT / "build" / "installer.nsi")
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    (DIST / f"{out.name}.sha256").write_text(f"{digest}  {out.name}\n")
    print(out, f"{out.stat().st_size / 1e6:.1f} MB", digest)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default=(ROOT / "VERSION").read_text().strip())
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY") or HOME_REPO)
    ap.add_argument("--stage-only", action="store_true")
    a = ap.parse_args()
    shutil.rmtree(STAGE, ignore_errors=True)
    CACHE.mkdir(exist_ok=True)
    out = runtime()
    packages(out)
    application(a.version, a.repo)
    compile_pyc()
    launcher(a.version)
    if not a.stage_only:
        installer(a.version)
