"""Дії, з яких складаються команди. Кожна описана так, щоб редактор команд сам намалював для неї поля."""
import datetime as dt, logging, os, random, re, shutil, subprocess, sys, time, urllib.parse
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
        elif key == "рік":
            v = str(dt.date.today().year)
        else:
            return "" if how else m[0]
        if how == "url":                         # у шляху адреси «+» це просто плюс, а не пробіл
            return urllib.parse.quote_plus(v) if "?" in m.string[:m.start()] or "#" in m.string[:m.start()] else urllib.parse.quote(v, safe="")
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


@action("alarm", "Поставити будильник", F("when", "Час", placeholder="{час}"), hint="Розуміє «сьому ранку» і «6:30».")
def _alarm(ctx, p):
    clock, _ = uk.parse_clock("на " + p["when"])
    if not clock:
        raise Fail("Скажи час, наприклад: на сьому ранку")
    now = dt.datetime.now()
    at = now.replace(hour=clock[0], minute=clock[1], second=0, microsecond=0)
    if at <= now:
        at += dt.timedelta(days=1)
    ctx.scheduler.add(at.timestamp(), f"будильник, {at:%H:%M}")
    return f"Будильник {'на завтра, ' if at.date() != now.date() else ''}на {at:%H:%M}. Комп'ютер має бути ввімкнений."


@action("timer_left", "Скільки лишилося на таймері")
def _timer_left(ctx, p):
    t = ctx.scheduler.pending("timer")
    return f"Лишилося {uk.duration_words(max(1, t[0]['at'] - time.time()))}." if t else "Таймер не запущено."


_watch = {"at": None}


@action("stopwatch", "Секундомір", F("do", "Дія", "choice", [("start", "Запустити"), ("read", "Сказати час"), ("stop", "Зупинити")]))
def _stopwatch(ctx, p):
    do = p.get("do") or "start"
    if do == "start":
        _watch["at"] = time.time()
        return "Секундомір запущено."
    if not _watch["at"]:
        return "Секундомір не запущено."
    text = uk.duration_words(max(1, time.time() - _watch["at"])) + "."
    if do == "stop":
        _watch["at"] = None
    return "Минуло " + text


@action("days_until", "Скільки днів до дати", F("day", "Дата", placeholder="нового року або {дата}"))
def _days_until(ctx, p):
    today = dt.date.today()
    d = uk.parse_day(p["day"], today)
    if not d:
        raise Fail("Не зрозумів дату. Скажи, наприклад: до двадцять п'ятого грудня")
    n = (d - today).days
    return "Це сьогодні." if n == 0 else "Це завтра." if n == 1 else f"{uk.count(n, 'день', 'дні', 'днів')}, {date_text(d)}, {uk.WEEKDAYS[d.weekday()]}.".capitalize()


@action("my_day", "Огляд дня", hint="Час, погода і заплановане на сьогодні.")
def _my_day(ctx, p):
    now = dt.datetime.now()
    out = [f"Зараз {now:%H:%M}, {uk.WEEKDAYS[now.weekday()]}, {date_text(now)}."]
    try:
        out.append(services.weather(ctx.settings["city"]))
    except (OSError, ValueError, KeyError, LookupError) as e:
        log.warning("my day: %r", e)
    today = [i for i in ctx.scheduler.pending("reminder") if dt.datetime.fromtimestamp(i["at"]).date() == now.date()]
    out.append("На сьогодні: " + "; ".join(f"{dt.datetime.fromtimestamp(i['at']):%H:%M} {i['text']}" for i in today[:5]) + "." if today else "Нагадувань на сьогодні немає.")
    return " ".join(out)


def list_file(name):
    return paths.documents() / "Jarvis" / (re.sub(r"[^\w -]", "", name).strip().capitalize()[:60] + ".txt")


@action("list_add", "Додати до списку", F("list", "Список", default="Покупки"), F("text", "Що", placeholder="{текст}"), hint="Кілька речей через «і» стануть окремими рядками.")
def _list_add(ctx, p):
    f = list_file(p["list"])
    f.parent.mkdir(parents=True, exist_ok=True)
    items = [x.strip() for x in re.split(r"\s+(?:і|й|та)\s+|,", p["text"]) if x.strip()]
    if not items:
        raise Fail("Не почув, що додати")
    with open(f, "a", encoding="utf-8-sig" if not f.exists() else "utf-8") as h:
        h.writelines(x[:1].upper() + x[1:] + "\n" for x in items)
    return "Додав: " + ", ".join(items) + "."


@action("list_read", "Прочитати список", F("list", "Список", default="Покупки"))
def _list_read(ctx, p):
    f = list_file(p["list"])
    items = [x.strip() for x in f.read_text(encoding="utf-8-sig").splitlines() if x.strip()] if f.exists() else []
    return f"{p['list'].capitalize()}: {', '.join(x.lower() for x in items[:30])}." if items else "Список порожній."


@action("list_clear", "Очистити список", F("list", "Список", default="Покупки"))
def _list_clear(ctx, p):
    list_file(p["list"]).unlink(missing_ok=True)


@action("note_undo", "Видалити останню нотатку")
def _note_undo(ctx, p):
    f = notes_file()
    lines = f.read_text(encoding="utf-8-sig").splitlines() if f.exists() else []
    while lines and not lines[-1].strip():
        lines.pop()
    if not lines:
        raise Fail("Нотаток ще немає")
    gone = re.sub(r"^\S+ \S+\s+", "", lines.pop())
    f.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8-sig")
    return f"Видалив: {gone.rstrip('.')}."


@action("choose", "Обрати за мене", F("options", "Варіанти", placeholder="{варіанти}"), hint="Варіанти розділяються словами «чи», «або», «і».")
def _choose(ctx, p):
    o = [x.strip() for x in re.split(r"\s+(?:чи|або|і|й|та)\s+|,", p["options"]) if x.strip()]
    if len(o) < 2:
        raise Fail("Назви хоча б два варіанти, наприклад: чай чи кава")
    return random.choice(["Я б обрав: {}.", "Нехай буде {}.", "Голосую за {}."]).format(random.choice(o))


# ---------- відомості та файли ----------

@action("sun", "Сказати, коли схід і захід сонця", F("city", "Місто", placeholder="порожньо = місто з налаштувань"))
def _sun(ctx, p):
    return _net(services.sun, p.get("city") or ctx.settings["city"])


@action("city_time", "Сказати час в іншому місті", F("city", "Місто", placeholder="{місто}"))
def _city_time(ctx, p):
    return _net(services.city_time, p["city"])


@action("crypto", "Сказати курс криптовалюти", F("name", "Валюта", placeholder="біткоїн", default="біткоїн"))
def _crypto(ctx, p):
    return _net(services.crypto, p["name"])


@action("online", "Перевірити інтернет")
def _online(ctx, p):
    return "Інтернет працює." if services.online() else "Схоже, інтернету немає."


@action("disk", "Сказати, скільки місця на диску")
def _disk(ctx, p):
    d = shutil.disk_usage(os.environ.get("SystemDrive", "/") + os.sep)
    return f"На системному диску вільно {d.free // 2 ** 30} гігабайт із {d.total // 2 ** 30}."


@action("cpu", "Сказати завантаження процесора")
def _cpu(ctx, p):
    winapi.cpu(); time.sleep(.6)
    return f"Процесор завантажено на {winapi.cpu()}%."


@action("uptime", "Сказати, як довго працює комп'ютер")
def _uptime(ctx, p):
    s = winapi.uptime()
    days = s // 86400
    return "Комп'ютер працює " + (uk.count(days, "день", "дні", "днів") + " " if days else "") + uk.duration_words(s % 86400 // 60 * 60 or 60) + "."


@action("winver", "Сказати версію Windows")
def _winver(ctx, p):
    winapi._need()
    v = sys.getwindowsversion()
    return f"Windows {11 if v.build >= 22000 else 10}, збірка {v.build}."


@action("theme", "Змінити тему Windows", F("do", "Тема", "choice", [("dark", "Темна"), ("light", "Світла")]))
def _theme(ctx, p):
    winapi.theme(p.get("do") != "light")


@action("folder_new", "Створити папку на робочому столі", F("name", "Назва", placeholder="{назва}"))
def _folder(ctx, p):
    name = re.sub(r"[^\w .,()-]", "", p["name"]).strip(" .")[:80]
    if not name:
        raise Fail("Не почув назви папки")
    f = paths.desktop() / (name[:1].upper() + name[1:])
    if f.exists():
        raise Fail("Така папка вже є")
    f.mkdir(parents=True)
    return f"Створив папку «{f.name}» на робочому столі."


@action("open_last", "Відкрити найновіший файл", F("where", "Звідки", "choice", [("downloads", "Завантаження"), ("shots", "Знімки екрана Jarvis")]),
        hint="Програми й скрипти із завантажень не запускає, а показує у Провіднику.")
def _open_last(ctx, p):
    folder = paths.pictures() / "Jarvis" if p.get("where") == "shots" else paths.downloads()
    files = [f for f in folder.glob("*") if f.is_file() and not f.name.startswith(".") and f.suffix.lower() not in (".ini", ".crdownload", ".part", ".tmp")] if folder.exists() else []
    if not files:
        raise Fail("Там немає файлів")
    f = max(files, key=lambda x: x.stat().st_mtime)
    if f.suffix.lower() in SAFE_OPEN:
        winapi.shell_open(str(f))
        return f"Відкриваю {f.stem}."
    winapi.shell_open("explorer.exe", f'/select,"{f}"')
    return f"Показую {f.name} у папці."


SAFE_OPEN = {".pdf", ".txt", ".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".mp3", ".wav", ".flac", ".m4a", ".mp4", ".mkv", ".avi", ".mov", ".webm",
             ".docx", ".xlsx", ".pptx", ".odt", ".ods", ".rtf", ".csv", ".epub", ".fb2", ".djvu", ".zip", ".rar", ".7z"}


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


# ---------- пам'ять ----------

@action("memory", "Керувати пам'яттю", F("do", "Дія", "choice", [("add", "Запам'ятати"), ("forget", "Забути про щось"), ("list", "Сказати, що знає"), ("wipe", "Забути все"), ("fresh", "Почати нову розмову")]),
        F("text", "Що саме", placeholder="{текст}"))
def _memory_do(ctx, p):
    m, do, text = ctx.mind.memory, p.get("do") or "add", p.get("text", "").strip()
    if do == "add":
        if not text:
            raise Fail("Не почув, що запам'ятати")
        f = m.add(text)
        ctx.mind.chat.prompt = None              # щоб уже наступна відповідь про це знала
        ctx.emit("memory", None)
        if f:
            return "Запам'ятав."
        from .memory import SECRET
        raise Fail("Паролів і номерів карток я не запам'ятовую" if SECRET.search(text) else "Я це вже знаю")
    if do == "forget":
        hits = m.find(text)[:3]
        if not hits:
            raise Fail("Не знайшов у пам'яті нічого про це")
        m.remove(*[f["id"] for f in hits])
        ctx.mind.chat.reset()
        ctx.emit("memory", None)
        return "Забув: " + "; ".join(f["text"] for f in hits) + "."
    if do == "wipe":
        m.forget_everything()
        ctx.mind.chat.reset(); ctx.mind.chat.unread = []
        ctx.emit("memory", None)
        return "Усе забув. Починаємо з чистого аркуша."
    if do == "fresh":
        ctx.mind.chat.reset()
        return "Гаразд, про що поговоримо?"
    if not m.facts:
        return "Поки нічого. Розкажи про себе або скажи: запам'ятай, що я люблю каву."
    last = [f["text"].rstrip(".") for f in m.facts[-8:]]
    more = len(m.facts) - len(last)
    return "Ось що знаю. " + ". ".join(last) + "." + (f" І ще {uk.count(more, 'запис', 'записи', 'записів')} на сторінці «Пам'ять»." if more else "")


# ---------- сам Jarvis ----------

@action("jarvis", "Керувати самим Jarvis", F("do", "Дія", "choice", [("show", "Показати вікно"), ("commands", "Показати команди"), ("pause", "Не слухати ключове слово"),
        ("resume", "Знову слухати"), ("repeat", "Повторити останню відповідь"), ("update", "Перевірити оновлення"), ("quit", "Закрити Jarvis")]))
def _jarvis(ctx, p):
    return ctx.control(p.get("do") or "show")


def run_command(ctx, cmd, slots):
    """Виконує всі дії команди по черзі. -> (текст для екрана, текст для голосу)"""
    ctx.vars = {"звертання": ctx.settings["address"], "моє місто": ctx.settings["city"], **slots}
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
