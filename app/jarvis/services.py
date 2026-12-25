"""Погода, курс валют, калькулятор. Лише погода й курс ходять в інтернет."""
import ast, json, operator, re, ssl, urllib.parse, urllib.request
from .uktext import clean, count, words_to_digits, plural

UA = {"User-Agent": "Jarvis-Desktop"}


def get_json(url, timeout=8):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout, context=ssl.create_default_context()) as r:
        return json.loads(r.read().decode("utf-8"))


CITY = {"києві": "Київ", "львові": "Львів", "харкові": "Харків", "одесі": "Одеса", "дніпрі": "Дніпро", "запоріжжі": "Запоріжжя",
        "вінниці": "Вінниця", "полтаві": "Полтава", "чернігові": "Чернігів", "черкасах": "Черкаси", "сумах": "Суми", "житомирі": "Житомир",
        "рівному": "Рівне", "луцьку": "Луцьк", "тернополі": "Тернопіль", "хмельницькому": "Хмельницький", "чернівцях": "Чернівці",
        "ужгороді": "Ужгород", "франківську": "Івано-Франківськ", "івано-франківську": "Івано-Франківськ", "івано франківську": "Івано-Франківськ",
        "миколаєві": "Миколаїв", "херсоні": "Херсон", "кропивницькому": "Кропивницький", "кривому розі": "Кривий Ріг", "донецьку": "Донецьк",
        "луганську": "Луганськ", "сімферополі": "Сімферополь", "маріуполі": "Маріуполь", "кременчуці": "Кременчук", "білій церкві": "Біла Церква",
        "мукачеві": "Мукачево", "яремчі": "Яремче", "буковелі": "Буковель", "варшаві": "Варшава", "кракові": "Краків", "берліні": "Берлін",
        "празі": "Прага", "лондоні": "Лондон", "парижі": "Париж", "римі": "Рим", "відні": "Відень", "нью-йорку": "Нью-Йорк"}
WMO = {0: "ясно", 1: "переважно ясно", 2: "мінлива хмарність", 3: "хмарно", 45: "туман", 48: "туман з памороззю", 51: "легка мряка",
       53: "мряка", 55: "сильна мряка", 56: "крижана мряка", 57: "крижана мряка", 61: "невеликий дощ", 63: "дощ", 65: "сильний дощ",
       66: "крижаний дощ", 67: "крижаний дощ", 71: "невеликий сніг", 73: "сніг", 75: "сильний сніг", 77: "сніжна крупа",
       80: "короткочасний дощ", 81: "злива", 82: "сильна злива", 85: "сніговий заряд", 86: "сильний сніговий заряд",
       95: "гроза", 96: "гроза з градом", 99: "гроза з градом"}


def city_name(text):
    t = re.sub(r"^(?:у|в|на|для|місті|місто)\s+", "", clean(text))
    t = re.sub(r"^(?:місті|місто|селі|село)\s+", "", t)
    if t in CITY:
        return CITY[t]
    return t[:1].upper() + t[1:]


def _geo(name):
    seen = []
    # місцевий відмінок -> кілька здогадів називного
    for g in [name] + ([name[:-1] + e for e in ("", "а", "о", "ь")] if name[-1:] in "іу" else []) + ([name[:-1] + "я", name[:-2] + "ьк"] if name[-1:] == "і" else []):
        if g in seen:
            continue
        seen.append(g)
        q = urllib.parse.urlencode({"name": g, "count": 1, "language": "uk", "format": "json"})
        hits = get_json("https://geocoding-api.open-meteo.com/v1/search?" + q).get("results")
        if hits:
            return hits[0]
    raise LookupError(f"Не знайшов місто «{name}»")


def weather(city, day=0):
    """day: 0 зараз/сьогодні, 1 завтра, 2 післязавтра"""
    place = _geo(city_name(city))
    q = urllib.parse.urlencode({"latitude": place["latitude"], "longitude": place["longitude"], "timezone": "auto", "forecast_days": 3,
                                "wind_speed_unit": "ms", "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
                                "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"})
    d = get_json("https://api.open-meteo.com/v1/forecast?" + q)
    daily = d["daily"]
    lo, hi = round(daily["temperature_2m_min"][day]), round(daily["temperature_2m_max"][day])
    rain = daily["precipitation_probability_max"][day]
    name = place.get("name", city)
    tail = f" Імовірність опадів {rain}%." if rain is not None and rain >= 25 else ""
    if day:
        when = {1: "завтра", 2: "післязавтра"}[day]
        return f"{name}, {when}: {WMO.get(daily['weather_code'][day], 'без уточнень')}, від {lo}° до {hi}°.{tail}"
    c = d["current"]
    t, feels = round(c["temperature_2m"]), round(c["apparent_temperature"])
    f = f", відчувається як {feels}°" if abs(t - feels) >= 3 else ""
    return f"{name}: зараз {t}°{f}, {WMO.get(c['weather_code'], 'без уточнень')}. Сьогодні від {lo}° до {hi}°.{tail}"


def _place(city):
    p = _geo(city_name(city))
    q = urllib.parse.urlencode({"latitude": p["latitude"], "longitude": p["longitude"], "timezone": "auto", "forecast_days": 1, "daily": "sunrise,sunset"})
    return p.get("name", city), get_json("https://api.open-meteo.com/v1/forecast?" + q)


def sun(city):
    name, d = _place(city)
    up, down = d["daily"]["sunrise"][0][11:16], d["daily"]["sunset"][0][11:16]
    return f"{name}: схід сонця о {up}, захід о {down}."


def city_time(city):
    import datetime as dt
    name, d = _place(city)
    now = dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=int(d["utc_offset_seconds"]))
    return f"{name}: зараз {now:%H:%M}."


def crypto(text):
    coins = {"біткоїн": ("bitcoin", "Біткоїн"), "біток": ("bitcoin", "Біткоїн"), "ефір": ("ethereum", "Ефіріум"), "солан": ("solana", "Солана")}
    coin, name = next((v for k, v in coins.items() if k in clean(text)), ("bitcoin", "Біткоїн"))
    usd = get_json(f"https://api.coingecko.com/api/v3/simple/price?ids={coin}&vs_currencies=usd")[coin]["usd"]
    return f"{name}: {round(usd) if usd > 100 else round(usd, 2)} доларів."


def online():
    try:
        get_json("https://bank.gov.ua/NBUStatService/v1/statdirectory/exchange?valcode=USD&json", 5)
        return True
    except (OSError, ValueError):
        return False


CURRENCY = {"USD": ("долар", "Долар"), "EUR": ("євро", "Євро"), "PLN": ("злот", "Злотий"), "GBP": ("фунт", "Фунт"), "CHF": ("франк", "Франк"),
            "CZK": ("крон", "Чеська крона"), "CAD": ("канадськ", "Канадський долар"), "JPY": ("єн", "Єна"), "TRY": ("лір", "Турецька ліра")}


def currency(text):
    t = clean(text)
    code = next((c for c in ("CAD", "EUR", "PLN", "GBP", "CHF", "CZK", "JPY", "TRY", "USD") if CURRENCY[c][0] in t), None)
    if not code:
        raise LookupError(f"Не знаю валюти «{text}»")
    rows = get_json("https://bank.gov.ua/NBUStatService/v1/statdirectory/exchange?" + urllib.parse.urlencode({"valcode": code}) + "&json")
    if not rows:
        raise LookupError("Нацбанк не повернув курс")
    r = rows[0]
    m = re.search(r"\d+(?:\.\d+)?", words_to_digits(t))
    if m and float(m[0]) != 1:
        total = round(float(m[0]) * float(r["rate"]), 2)
        return f"{m[0]} {code} за курсом НБУ це {int(total) if total == int(total) else total} грн."
    return f"{CURRENCY[code][1]} за курсом НБУ: {round(float(r['rate']), 2)} грн."


_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow, ast.USub: operator.neg}


def _eval(n):
    if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
        return n.value
    if isinstance(n, ast.UnaryOp) and type(n.op) in _OPS:
        return _OPS[type(n.op)](_eval(n.operand))
    if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
        a, b = _eval(n.left), _eval(n.right)
        if isinstance(n.op, ast.Pow) and (abs(b) > 64 or abs(a) > 10 ** 6):
            raise ValueError("Завелике число")
        return _OPS[type(n.op)](a, b)
    raise ValueError("Не зрозумів вираз")


def calculate(text):
    t = " " + words_to_digits(clean(text)) + " "
    m = re.search(r"(-?\d+(?:\.\d+)?)\s*(?:відсот\w+|процент\w+)\s+(?:від|з)\s+(-?\d+(?:\.\d+)?)", t)
    if m:
        res = float(m[1]) * float(m[2]) / 100
    elif m := re.search(r"корінь\s+(?:квадратний\s+)?(?:з|із)\s+(\d+(?:\.\d+)?)", t):
        res = float(m[1]) ** .5
    else:
        for pat, op in ((r"помножит[иі]\s+на|помножен\w*\s+на|помнож\s+на|множити\s+на|\bх\b|\bx\b|\bна\b", "*"),
                        (r"поділит[иі]\s+на|поділен\w*\s+на|поділи\s+на|ділити\s+на|розділити\s+на", "/"),
                        (r"\bплюс\b|\bдодати\b", "+"), (r"\bмінус\b|\bвідняти\b", "-"),
                        (r"\bу\s+квадраті|\bв\s+квадраті|\bквадрат\b", "**2"), (r"\bу\s+кубі|\bв\s+кубі", "**3"), (r"(?:у|в)\s+степені", "**")):
            if op == "*":
                div = re.compile(r"(поділит[иі]|поділен\w*|поділи|ділити|розділити)\s+на")
                t = div.sub(" / ", t)
            t = re.sub(pat, f" {op} ", t)
        t = re.sub(r"[^\d.+*/()\s-]", " ", t).strip()
        if not re.search(r"\d", t):
            raise ValueError("Не почув чисел")
        try:
            res = _eval(ast.parse(t, mode="eval").body)
        except ZeroDivisionError:
            raise ValueError("На нуль ділити не можна")
        except SyntaxError:
            raise ValueError("Не зрозумів вираз")
    res = round(float(res), 4)
    return int(res) if res == int(res) else res
