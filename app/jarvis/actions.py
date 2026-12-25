"""Дії, з яких складаються команди. Кожна описана так, щоб редактор команд сам намалював для неї поля."""
import datetime as dt, logging, os, random, re, subprocess, time, urllib.parse
from . import paths, services, uktext as uk, winapi

log = logging.getLogger("jarvis.actions")
REGISTRY = {}


class Fail(RuntimeError):
    """Помилка, яку варто озвучити користувачу."""


def action(type_, label, *fields, hint=""):
    def deco(fn):
        REGISTRY[type_] = {"type": type_, "label": label, "fields": fields, "hint": hint, "fn": fn}
        return fn
    return deco


def F(name, label, kind="text", options=None, placeholder="", default=""):
    return {"name": name, "label": label, "kind": kind, "options": options, "placeholder": placeholder, "default": default}


# ---------- підстановка {слотів} ----------

def fill(template, values, how=None):
    def sub(m):
        key = m[1].strip()
        if key in values:
            v = str(values[key])
        elif key == "час":
            v = dt.datetime.now().strftime("%H:%M")
        elif key == "дата":
            v = date_text(dt.date.today())
        elif key == "день":
            v = uk.WEEKDAYS[dt.date.today().weekday()]
        else:
            return "" if how else m[0]
        if how == "url":
            return urllib.parse.quote_plus(v)
        if how == "shell":                       # сказане голосом не повинно стати частиною команди
            return re.sub(r"[^\w .,-]", "", v)
        return v
    out = re.sub(r"\{([^{}]+)\}", sub, str(template or ""))
    return re.sub(r"\s*,\s*(?=[.!?])", "", out) if how is None and "звертання" in str(template) else out


def date_text(d, year=False):
    return f"{d.day} {uk.MONTHS[d.month]}" + (f" {d.year}" if year else "")


def as_number(s, default=None):
    n = uk.first_number(str(s))
    if n is None:
        if default is None:
            raise Fail("Не почув числа")
        return default
    return int(n)


# ---------- відкрити ----------

@action("open", "Відкрити програму, сайт або папку за назвою", F("name", "Назва", placeholder="телеграм, ютуб, завантаження або {програма}"),
        hint="Jarvis сам знайде програму в меню «Пуск».")
def _open(ctx, p):
    ctx.vars["назва"] = ctx.apps.open(p["name"])


@action("url", "Відкрити вебсторінку", F("url", "Адреса", placeholder="https://www.google.com/search?q={запит}"))
def _url(ctx, p):
    u = p["url"].strip()
    if not re.match(r"^[a-zA-Z][\w+.-]*:", u):
        u = "https://" + u
    winapi.shell_open(u)


@action("path", "Відкрити файл, папку або .exe", F("path", "Шлях", "file", placeholder=r"D:\Games\game.exe"), F("args", "Параметри запуску"))
def _path(ctx, p):
    path = os.path.expandvars(p["path"].strip().strip('"'))
    if winapi.WINDOWS and not path.startswith("shell:") and not os.path.exists(path):
        raise Fail(f"Не знайшов файл {path}")
    winapi.shell_open(path, p.get("args", ""))


@action("focus", "Перейти до відкритого вікна", F("name", "Програма", placeholder="хром або {програма}"))
def _focus(ctx, p):
    w = ctx.apps.find_windows(p["name"])
    if w:
        winapi.focus_window(w[0][0])
    else:
        ctx.apps.open(p["name"])


@action("close_app", "Закрити програму", F("name", "Програма", placeholder="блокнот або {програма}"),
        hint="Закриває як хрестик у вікні: програма встигне запропонувати збереження.")
def _close(ctx, p):
    found = ctx.apps.find_windows(p["name"])
    if not found:
        raise Fail(f"Не бачу відкритого вікна «{p['name']}»")
    top = found[0][2]
    for h, title, proc in found:
        if proc == top:
            winapi.close_window(h)


# ---------- клавіші та текст ----------

@action("keys", "Натиснути клавіші", F("keys", "Комбінація", "keys", placeholder="ctrl+shift+t"), F("times", "Скільки разів", default="1"))
def _keys(ctx, p):
    winapi.press(p["keys"], max(1, min(50, as_number(p.get("times") or "1", 1))))


@action("type", "Надрукувати текст", F("text", "Текст", "long", placeholder="Доброго дня! або {текст}"), hint="Друкує туди, де зараз курсор.")
def _type(ctx, p):
    winapi.type_text(p["text"])


@action("media", "Керувати музикою", F("do", "Дія", "choice", [("play_pause", "Пауза або продовжити"), ("next", "Наступна"), ("prev", "Попередня"), ("stop", "Зупинити")]))
def _media(ctx, p):
    winapi.press("media_" + (p.get("do") or "play_pause"))


# ---------- гучність та екран ----------

@action("volume", "Змінити гучність", F("do", "Дія", "choice", [("up", "Гучніше"), ("down", "Тихіше"), ("set", "Встановити"), ("mute", "Вимкнути звук"), ("unmute", "Увімкнути звук")]),
        F("value", "Число, %", placeholder="10 або {число}", default="10"))
def _volume(ctx, p):
    do = p.get("do") or "up"
    if do in ("mute", "unmute"):
        winapi.volume_mute(do == "mute")
    elif do == "set":
        ctx.vars["гучність"] = winapi.volume_set(as_number(p.get("value")))
    else:
        n = as_number(p.get("value"), 10)
        ctx.vars["гучність"] = winapi.volume_step(n if do == "up" else -n)


@action("brightness", "Змінити яскравість екрана", F("do", "Дія", "choice", [("up", "Яскравіше"), ("down", "Темніше"), ("set", "Встановити")]),
        F("value", "Число, %", default="20"), hint="Працює на ноутбуках. Зовнішні монітори здебільшого цього не дозволяють.")
def _brightness(ctx, p):
    n = as_number(p.get("value"), 20)
    try:
        winapi.brightness(n) if p.get("do") == "set" else winapi.brightness(delta=n if p.get("do") == "up" else -n)
    except winapi.NotSupported:
        raise
    except Exception:
        raise Fail("Цей монітор не дозволяє змінювати яскравість програмно")


@action("screenshot", "Зробити знімок екрана", hint="Зберігає в Зображення\\Jarvis.")
def _shot(ctx, p):
    folder = paths.pictures() / "Jarvis"
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / dt.datetime.now().strftime("Знімок %Y-%m-%d %H-%M-%S.png")
    if not ctx.screenshot(str(f)):
        raise Fail("Не вдалося зробити знімок екрана")
    ctx.vars["файл"] = f.name


# ---------- система ----------

SYSTEM_OPTS = [("lock", "Заблокувати"), ("sleep", "Приспати"), ("shutdown", "Вимкнути комп'ютер"), ("restart", "Перезавантажити"),
               ("cancel", "Скасувати вимкнення"), ("logoff", "Вийти з облікового запису"), ("screen_off", "Погасити екран"), ("trash", "Очистити кошик")]


@action("system", "Керувати комп'ютером", F("do", "Дія", "choice", SYSTEM_OPTS), F("delay", "Затримка вимкнення, с", default="10"))
def _system(ctx, p):
    do = p.get("do")
    delay = max(0, min(86400, as_number(p.get("delay"), 10)))
    if do == "cancel" and not winapi.shutdown_cancel():
        raise Fail("Вимкнення не було заплановане")
    fn = {"lock": winapi.lock, "sleep": winapi.sleep, "shutdown": lambda: winapi.shutdown("off", delay), "restart": lambda: winapi.shutdown("restart", delay),
          "logoff": winapi.logoff, "screen_off": winapi.screen_off, "trash": winapi.empty_trash}.get(do)
    if fn:
        fn()


@action("shutdown_in", "Вимкнути комп'ютер через певний час", F("when", "Через скільки", placeholder="{час}"))
def _shutdown_in(ctx, p):
    sec, _ = uk.parse_duration(p["when"])
    if not sec:
        raise Fail("Не зрозумів, через скільки")
    winapi.shutdown("off", min(sec, 86400 * 7))
    ctx.vars["тривалість"] = uk.duration_words(sec)


@action("run", "Виконати команду Windows", F("command", "Команда", "long", placeholder="ipconfig /flushdns"),
        F("show", "Вікно", "choice", [("hide", "Не показувати"), ("show", "Показати")]), F("speak", "Результат", "choice", [("no", "Не озвучувати"), ("yes", "Озвучити")]),
        hint="Для тих, хто знає, що робить. Команда виконується з твоїми правами.")
def _run(ctx, p):
    cmd = p["command"].strip()
    if not cmd:
        raise Fail("Команда порожня")
    if not winapi.WINDOWS:
        raise winapi.NotSupported("Це працює лише у Windows")
    if p.get("show") == "show":
        subprocess.Popen(["cmd.exe", "/k", cmd], creationflags=0x10)
        return
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, timeout=60, creationflags=0x08000000, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise Fail("Команда не завершилася за хвилину")
    if r.returncode:
        raise Fail(f"Команда завершилася з помилкою {r.returncode}")
    if p.get("speak") == "yes":
        out = r.stdout
        for enc in ("utf-8", "cp866"):
            try:
                return out.decode(enc).strip()[:400]
            except UnicodeDecodeError:
                pass


@action("wait", "Зачекати", F("seconds", "Секунд", default="1"))
def _wait(ctx, p):
    time.sleep(max(0, min(60, as_number(p.get("seconds"), 1))))


# ---------- сказати й дізнатися ----------

@action("say", "Сказати", F("text", "Текст", "long", placeholder="Зараз {час}, сьогодні {дата}"), hint="Кілька варіантів через | обираються випадково.")
def _say(ctx, p):
    return random.choice([x.strip() for x in p["text"].split("|") if x.strip()] or [""])


@action("time", "Сказати час")
def _time(ctx, p):
    return dt.datetime.now().strftime("Зараз %H:%M.")


@action("date", "Сказати дату", F("shift", "Днів уперед", default="0"))
def _date(ctx, p):
    s = as_number(p.get("shift"), 0)
    d = dt.date.today() + dt.timedelta(days=s)
    lead = {0: "Сьогодні", 1: "Завтра", 2: "Післязавтра", -1: "Вчора"}.get(s, "Це")
    ctx.vars["вголос"] = f"{lead} {uk.WEEKDAYS[d.weekday()]}, {uk.ORD_DAY[d.day]} {uk.MONTHS[d.month]}."
    return f"{lead} {uk.WEEKDAYS[d.weekday()]}, {date_text(d)}."


@action("weather", "Розповісти погоду", F("city", "Місто", placeholder="порожньо = місто з налаштувань"), F("day", "Коли", "choice", [("0", "Зараз"), ("1", "Завтра"), ("2", "Післязавтра")]))
def _weather(ctx, p):
    return _net(services.weather, p.get("city") or ctx.settings["city"], int(p.get("day") or 0))


@action("currency", "Сказати курс валюти", F("name", "Валюта", placeholder="долар або {валюта}"))
def _currency(ctx, p):
    return _net(services.currency, p["name"])


def _net(fn, *a):
    try:
        return fn(*a)
    except LookupError as e:
        raise Fail(str(e))
    except (OSError, ValueError, KeyError) as e:
        log.warning("network: %r", e)
        raise Fail("Не вдалося отримати дані, перевір інтернет")


@action("calc", "Порахувати", F("expr", "Вираз", placeholder="{вираз}"))
def _calc(ctx, p):
    try:
        r = services.calculate(p["expr"])
    except (ValueError, OverflowError) as e:
        raise Fail(str(e) if isinstance(e, ValueError) else "Завелике число")
    return f"Буде {str(r).replace('.', ',')}."


@action("random", "Випадкове число", F("low", "Від", default="1"), F("high", "До", default="100"))
def _random(ctx, p):
    a, b = sorted((as_number(p.get("low"), 1), as_number(p.get("high"), 100)))
    return f"{random.randint(a, b)}."


@action("battery", "Сказати заряд батареї")
def _battery(ctx, p):
    pct, ac = winapi.battery()
    if pct is None:
        return "Тут немає батареї, комп'ютер працює від мережі."
    return f"Заряд {pct}%, " + ("заряджається." if ac else "працює від батареї.")


@action("memory", "Сказати, скільки зайнято пам'яті")
def _memory(ctx, p):
    load, total = winapi.memory()
    return f"Зайнято {load}% оперативної пам'яті з {total} гігабайт."


@action("read_clipboard", "Прочитати скопійоване")
def _clip(ctx, p):
    t = ctx.clipboard().strip()
    if not t:
        raise Fail("Буфер обміну порожній")
    return t[:1500]


# ---------- таймери, нагадування, нотатки ----------

@action("timer", "Поставити таймер", F("when", "Тривалість", placeholder="{час}"))
def _timer(ctx, p):
    sec, _ = uk.parse_duration(p["when"])
    if not sec:
        raise Fail("Не зрозумів, на скільки ставити таймер")
    ctx.scheduler.add(time.time() + sec, uk.duration_words(sec), "timer")
    return f"Таймер: {uk.duration_words(sec)}."


@action("reminder", "Нагадати", F("text", "Що і коли", placeholder="{текст}"), hint="Розуміє «через 20 хвилин» і «о сьомій вечора».")
def _reminder(ctx, p):
    now = dt.datetime.now()
    text = uk.clean(p["text"])
    m = re.search(r"\bчерез\b(.*)$", text)
    if m and (hit := uk.parse_duration(m[1]))[0]:
        at = now + dt.timedelta(seconds=hit[0])
        rest = (text[:m.start()] + " " + hit[1]).strip()
    else:
        shift = 1 if re.search(r"\bзавтра\b", text) else 0
        clock, rest = uk.parse_clock(re.sub(r"\bзавтра\b", " ", text))
        if not clock:
            raise Fail("Скажи, коли нагадати: наприклад, через двадцять хвилин або о сьомій вечора")
        at = now.replace(hour=clock[0], minute=clock[1], second=0, microsecond=0) + dt.timedelta(days=shift)
        if at <= now:
            at += dt.timedelta(days=1)
    rest = re.sub(r"^(?:про|що|щоб)\s+", "", re.sub(r"\s+", " ", rest).strip()) or "ти просив нагадати"
    ctx.scheduler.add(at.timestamp(), rest)
    day = "" if at.date() == now.date() else "завтра " if (at.date() - now.date()).days == 1 else date_text(at) + " "
    return f"Нагадаю {day}о {at:%H:%M}: {rest}."


@action("reminders_list", "Перелічити таймери й нагадування")
def _rlist(ctx, p):
    items = ctx.scheduler.pending()
    if not items:
        return "Активних нагадувань немає."
    return " ".join(f"{dt.datetime.fromtimestamp(i['at']):%H:%M}: {'таймер' if i['kind'] == 'timer' else i['text']}." for i in items[:6])


@action("reminders_clear", "Скасувати таймери й нагадування", F("kind", "Що саме", "choice", [("timer", "Лише таймери"), ("reminder", "Лише нагадування"), ("", "Усе")]))
def _rclear(ctx, p):
    return "Скасовано." if ctx.scheduler.clear(p.get("kind") or None) else "Нічого скасовувати."


def notes_file():
    return paths.documents() / "Jarvis" / "Нотатки.txt"


@action("note", "Записати нотатку", F("text", "Текст", placeholder="{текст}"), hint="Додає рядок у Документи\\Jarvis\\Нотатки.txt.")
def _note(ctx, p):
    f = notes_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    t = p["text"].strip()
    with open(f, "a", encoding="utf-8-sig" if not f.exists() else "utf-8") as h:
        h.write(f"{dt.datetime.now():%d.%m.%Y %H:%M}  {t[:1].upper() + t[1:]}\n")


@action("notes_read", "Прочитати останні нотатки", F("count", "Скільки", default="3"))
def _notes_read(ctx, p):
    f = notes_file()
    lines = [x for x in f.read_text(encoding="utf-8-sig").splitlines() if x.strip()] if f.exists() else []
    if not lines:
        return "Нотаток ще немає."
    return " ".join(re.sub(r"^\S+ \S+\s+", "", x).rstrip(".") + "." for x in lines[-as_number(p.get("count"), 3):])


@action("notes_open", "Відкрити файл нотаток")
def _notes_open(ctx, p):
    if not notes_file().exists():
        raise Fail("Нотаток ще немає")
    winapi.shell_open(str(notes_file()))


# ---------- сам Jarvis ----------

@action("jarvis", "Керувати самим Jarvis", F("do", "Дія", "choice", [("show", "Показати вікно"), ("commands", "Показати команди"), ("pause", "Не слухати ключове слово"),
        ("resume", "Знову слухати"), ("repeat", "Повторити останню відповідь"), ("update", "Перевірити оновлення"), ("quit", "Закрити Jarvis")]))
def _jarvis(ctx, p):
    return ctx.control(p.get("do") or "show")


def run_command(ctx, cmd, slots):
    """Виконує всі дії команди по черзі. -> (текст для екрана, текст для голосу)"""
    ctx.vars = {"звертання": ctx.settings["address"], **slots}
    said = []
    for a in cmd.get("actions", []):
        spec = REGISTRY.get(a.get("type"))
        if not spec:
            raise Fail(f"Невідома дія «{a.get('type')}»")
        how = {"url": "url", "run": "shell"}.get(a["type"])
        params = {f["name"]: fill(a.get(f["name"], f["default"]), ctx.vars, how) for f in spec["fields"]}
        r = spec["fn"](ctx, params)
        if r:
            said.append(str(r))
    result = " ".join(said)
    reply = random.choice([x.strip() for x in cmd.get("reply", "").split("|")])
    if reply:
        text = fill(reply, {**ctx.vars, "результат": result})
        text = text if "{результат}" in reply or not result else f"{text} {result}"
        return text, text
    return result, ctx.vars.get("вголос") or result
