"""Де що лежить: дані користувача окремо від програми, щоб оновлення їх не зачіпали."""
import json, os, sys
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent
ROOT = PACKAGE.parent.parent                     # папка, куди встановлено програму
WINDOWS = sys.platform == "win32"


def _base(env, fallback):
    return Path(os.environ.get(env) or Path.home() / fallback)


ROAMING = Path(os.environ["JARVIS_DATA"]) if os.environ.get("JARVIS_DATA") else _base("APPDATA", ".config") / "Jarvis"
LOCAL = Path(os.environ["JARVIS_DATA"]) if os.environ.get("JARVIS_DATA") else _base("LOCALAPPDATA", ".local/share") / "Jarvis"
SETTINGS = ROAMING / "settings.json"
USER_COMMANDS = ROAMING / "commands.json"
REMINDERS = ROAMING / "reminders.json"
LOG = LOCAL / "jarvis.log"
MODELS = LOCAL / "models"
UPDATES = LOCAL / "updates"
BUNDLED_MODELS = Path(os.environ["JARVIS_MODELS"]) if os.environ.get("JARVIS_MODELS") else ROOT / "models"


def ensure():
    for p in (ROAMING, LOCAL, MODELS):
        p.mkdir(parents=True, exist_ok=True)


def write_json(path, data):
    """Спершу в тимчасовий файл, потім заміна: збій посеред запису не зіпсує налаштування."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def read_json(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default
    except (ValueError, OSError):
        try:                                     # зберегти зіпсований файл, а не затерти його
            os.replace(path, str(path) + ".broken")
        except OSError:
            pass
        return default


def build_info():
    info = read_json(PACKAGE / "build_info.json", {}) if (PACKAGE / "build_info.json").exists() else {}
    return info.get("version", "0.0.0-dev"), info.get("repo", "")


def documents():
    if WINDOWS:
        import ctypes
        buf = ctypes.create_unicode_buffer(1024)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0 and buf.value:
            return Path(buf.value)
    return Path.home() / "Documents"


def pictures():
    if WINDOWS:
        import ctypes
        buf = ctypes.create_unicode_buffer(1024)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 39, None, 0, buf) == 0 and buf.value:
            return Path(buf.value)
    return Path.home() / "Pictures"


def desktop():
    if WINDOWS:
        import ctypes
        buf = ctypes.create_unicode_buffer(1024)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 16, None, 0, buf) == 0 and buf.value:
            return Path(buf.value)
    return Path.home() / "Desktop"


def downloads():
    """Папку завантажень могли перенести на інший диск, тому питаємо Windows."""
    if WINDOWS:
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
                return Path(os.path.expandvars(winreg.QueryValueEx(k, "{374DE290-123F-4565-9164-39C4925E467B}")[0]))
        except OSError:
            pass
    return Path.home() / "Downloads"
