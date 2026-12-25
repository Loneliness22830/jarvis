"""Знаходить програму, сайт чи папку за тим, як її назвали вголос."""
import json, logging, re, threading, time
from rapidfuzz import fuzz
from . import paths, winapi
from .uktext import clean

log = logging.getLogger("jarvis.apps")

SYSTEM = {
    "калькулятор": "calc.exe", "блокнот": "notepad.exe", "провідник": "explorer.exe", "мій комп'ютер": "explorer.exe",
    "налаштування": "ms-settings:", "параметри": "ms-settings:", "налаштування віндовс": "ms-settings:",
    "панель керування": "control.exe", "диспетчер завдань": "taskmgr.exe", "командний рядок": "cmd.exe",
    "павершел": "powershell.exe", "термінал": "wt.exe", "пейнт": "mspaint.exe", "ножиці": "ms-screenclip:",
    "камера": "microsoft.windows.camera:", "камеру": "microsoft.windows.camera:", "магазин": "ms-windows-store:",
    "годинник": "ms-clock:", "екранна клавіатура": "osk.exe", "екранну клавіатуру": "osk.exe", "диспетчер пристроїв": "devmgmt.msc",
    "керування дисками": "diskmgmt.msc", "таблиця символів": "charmap.exe", "монітор ресурсів": "resmon.exe", "браузер": "https://www.google.com", "інтернет": "https://www.google.com",
}
ALIASES = {
    "хром": "google chrome", "гугл хром": "google chrome", "файрфокс": "firefox", "мозіла": "firefox", "едж": "microsoft edge",
    "опера": "opera", "брейв": "brave", "телеграм": "telegram", "телеграма": "telegram", "діскорд": "discord", "дискорд": "discord",
    "стім": "steam", "стим": "steam", "спотіфай": "spotify", "спотифай": "spotify", "вайбер": "viber", "вотсап": "whatsapp",
    "ватсап": "whatsapp", "вацап": "whatsapp", "ворд": "word", "ексель": "excel", "поверпоінт": "powerpoint", "павер поінт": "powerpoint",
    "аутлук": "outlook", "ванноут": "onenote", "скайп": "skype", "зум": "zoom", "тімс": "microsoft teams", "слак": "slack",
    "обс": "obs studio", "фотошоп": "photoshop", "ілюстратор": "illustrator", "прем'єр": "premiere pro", "афтер ефектс": "after effects",
    "вс код": "visual studio code", "вс коуд": "visual studio code", "віжуал студіо код": "visual studio code",
    "візуал студіо код": "visual studio code", "віжуал студіо": "visual studio", "пайчарм": "pycharm", "фігма": "figma",
    "блендер": "blender", "ноушен": "notion", "обсідіан": "obsidian", "майнкрафт": "minecraft", "епік геймс": "epic games launcher",
    "вінрар": "winrar", "севен зіп": "7-zip", "вілсі": "vlc media player", "ві ел сі": "vlc media player", "контра": "counter-strike 2",
    "дота": "dota 2", "роблокс": "roblox", "клод": "claude", "чат джіпіті": "chatgpt", "торент": "qbittorrent",
}
SITES = {
    "ютуб": "https://www.youtube.com", "ютюб": "https://www.youtube.com", "гугл": "https://www.google.com",
    "джимейл": "https://mail.google.com", "пошта": "https://mail.google.com", "пошту": "https://mail.google.com",
    "фейсбук": "https://www.facebook.com", "інстаграм": "https://www.instagram.com", "твітер": "https://x.com",
    "тікток": "https://www.tiktok.com", "нетфлікс": "https://www.netflix.com", "твіч": "https://www.twitch.tv",
    "вікіпедія": "https://uk.wikipedia.org", "вікіпедію": "https://uk.wikipedia.org", "гітхаб": "https://github.com",
    "редіт": "https://www.reddit.com", "лінкедін": "https://www.linkedin.com", "розетка": "https://rozetka.com.ua",
    "розетку": "https://rozetka.com.ua", "олх": "https://www.olx.ua", "дія": "https://diia.gov.ua", "дію": "https://diia.gov.ua",
    "нова пошта": "https://novaposhta.ua", "нову пошту": "https://novaposhta.ua", "карти": "https://www.google.com/maps",
    "мапи": "https://www.google.com/maps", "карту": "https://www.google.com/maps", "перекладач": "https://translate.google.com",
    "гугл диск": "https://drive.google.com", "гугл документи": "https://docs.google.com", "календар": "https://calendar.google.com",
    "чат джіпіті": "https://chatgpt.com", "клод": "https://claude.ai", "спотіфай": "https://open.spotify.com",
    "телеграм": "https://web.telegram.org", "вотсап": "https://web.whatsapp.com", "карту тривог": "https://alerts.in.ua",
}
FOLDERS = {
    "завантаження": "shell:Downloads", "документи": "shell:Personal", "робочий стіл": "shell:Desktop", "музику": "shell:My Music",
    "музика": "shell:My Music", "відео": "shell:My Video", "зображення": "shell:My Pictures", "картинки": "shell:My Pictures",
    "фото": "shell:My Pictures", "кошик": "shell:RecycleBinFolder", "папку завантаження": "shell:Downloads",
    "папку документи": "shell:Personal", "папку зображення": "shell:My Pictures", "папку відео": "shell:My Video",
}
_BORING = re.compile(r"uninstall|видал|readme|help|довідка|license|website|documentation|release notes", re.I)

_TR = {"а": "a", "б": "b", "в": "v", "г": "g", "ґ": "g", "д": "d", "е": "e", "є": "e", "ж": "j", "з": "z", "и": "i", "і": "i",
       "ї": "i", "й": "i", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
       "ф": "f", "х": "h", "ц": "c", "ч": "ch", "ш": "sh", "щ": "sh", "ю": "u", "я": "a", "ь": "", "'": ""}


def sound(s):
    """Грубий запис звучання, однаковий для кирилиці й латиниці: 'обсідіан' і 'Obsidian' збігаються."""
    s = "".join(_TR.get(c, c) for c in s.lower())
    for a, b in (("ph", "f"), ("ck", "k"), ("x", "ks"), ("qu", "kv"), ("q", "k"), ("w", "v"), ("y", "i"), ("c", "k"), ("kh", "ch"),
                 ("ee", "i"), ("oo", "u"), ("ea", "i")):
        s = s.replace(a, b)
    s = re.sub(r"[^a-z0-9 ]", "", s)
    return re.sub(r"(.)\1", r"\1", s).strip()


def _score(query, name):
    """Наскільки назва програми відповідає запиту. Зайві слова в назві (Adobe, 2025) майже не заважають."""
    q, n = query.split(), [x for x in name.split() if not re.fullmatch(r"[\d.]+", x)] or name.split()
    if not q or not n:
        return 0
    best = 0
    for size in {len(q), max(1, len(q) - 1), len(q) + 1}:
        for i in range(max(1, len(n) - size + 1)):
            chunk = n[i:i + size]
            r = max(fuzz.ratio(" ".join(q), " ".join(chunk)), fuzz.ratio("".join(q), "".join(chunk)))
            best = max(best, r - (len(n) - len(chunk)) * 1.5 - i * .5)
    return best


class Apps:
    def __init__(self):
        self.cache = paths.LOCAL / "apps.json"
        self.items = []                          # [(назва, AppID)]
        self.lock = threading.Lock()

    def start(self):
        data = paths.read_json(self.cache, {})
        self.items = [tuple(x) for x in data.get("items", [])]
        if winapi.WINDOWS and time.time() - data.get("at", 0) > 6 * 3600:
            threading.Thread(target=self.refresh, daemon=True, name="apps").start()

    def refresh(self):
        with self.lock:
            try:
                raw = json.loads(winapi.powershell("Get-StartApps|Select-Object Name,AppID|ConvertTo-Json -Compress", 60) or "[]")
                raw = [raw] if isinstance(raw, dict) else raw
                items = [(a["Name"], a["AppID"]) for a in raw if a.get("Name") and not _BORING.search(a["Name"])]
                if items:
                    self.items = items
                    paths.write_json(self.cache, {"at": time.time(), "items": items})
            except Exception as e:
                log.warning("start menu: %s", e)

    def find_app(self, name):
        """-> (назва, AppID, оцінка) або None"""
        q = clean(name)
        variants = {q, ALIASES.get(q) or next((v for k, v in ALIASES.items() if fuzz.ratio(k, q) >= 88), q)}
        best = None
        for title, appid in self.items:
            low = title.lower()
            s = max(max(_score(v, low), _score(sound(v), sound(low)) - 2) for v in variants)
            if not best or s > best[2]:
                best = (title, appid, s)
        return best if best and best[2] >= 74 else None

    def knows(self, name):
        """Чи назву вже сказано повністю: «гугл» може виявитися початком «гугл диск»."""
        q, tables = clean(name), (SYSTEM, ALIASES, SITES, FOLDERS)
        return any(q in t for t in tables) and not any(k.startswith(q + " ") for t in tables for k in t)

    def _dict(self, table, q, floor=84):
        if q in table:
            return q, table[q]
        k = max(table, key=lambda x: fuzz.ratio(x, q))
        return (k, table[k]) if fuzz.ratio(k, q) >= floor else None

    def open(self, name):
        """Відкриває і повертає назву того, що відкрито."""
        q = re.sub(r"^(?:програму|програма|застосунок|додаток|гру|сайт)\s+", "", clean(name))
        if hit := self._dict(FOLDERS, q, 90):
            winapi.shell_open(hit[1]); return hit[0]
        if q in SYSTEM:
            winapi.shell_open(SYSTEM[q]); return q
        app = self.find_app(q)
        site = self._dict(SITES, q)
        if app and (app[2] >= 84 or not site):
            winapi.shell_open("shell:AppsFolder\\" + app[1]); return app[0]
        if site:
            winapi.shell_open(site[1]); return site[0]
        if hit := self._dict(SYSTEM, q):
            winapi.shell_open(hit[1]); return hit[0]
        dom = re.fullmatch(r"([\w-]+(?:\.[\w-]+)+)", q.replace(" крапка ", "."))
        if dom:
            winapi.shell_open("https://" + dom[1]); return dom[1]
        raise LookupError(f"Не знайшов «{name}». Можна додати власну команду з точним шляхом.")

    def find_windows(self, name):
        q = clean(name)
        variants = {q, ALIASES.get(q, q)}
        exe = {"провідник": "explorer", "блокнот": "notepad", "ворд": "winword", "поверпоінт": "powerpnt", "вс код": "code",
               "хром": "chrome", "едж": "msedge", "браузер": "chrome"}.get(q)
        found = []
        for h, title, proc in winapi.windows():
            p = re.sub(r"\.exe$", "", proc.lower())
            s = max([100 if exe and p == exe else 0] +
                    [max(_score(v, title.lower()), _score(sound(v), sound(title)), fuzz.ratio(sound(v).replace(" ", ""), sound(p))) for v in variants])
            if s >= 80:
                found.append((s, h, title, p))
        return [f[1:] for f in sorted(found, key=lambda f: -f[0])]
