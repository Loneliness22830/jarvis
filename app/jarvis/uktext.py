"""Українські числа, тривалість, час: словами в числа і навпаки."""
import re, unicodedata

UNITS = ["нуль", "один", "два", "три", "чотири", "п'ять", "шість", "сім", "вісім", "дев'ять", "десять",
         "одинадцять", "дванадцять", "тринадцять", "чотирнадцять", "п'ятнадцять", "шістнадцять",
         "сімнадцять", "вісімнадцять", "дев'ятнадцять"]
TENS = ["", "", "двадцять", "тридцять", "сорок", "п'ятдесят", "шістдесят", "сімдесят", "вісімдесят", "дев'яносто"]
HUNDREDS = ["", "сто", "двісті", "триста", "чотириста", "п'ятсот", "шістсот", "сімсот", "вісімсот", "дев'ятсот"]
FEM = {1: "одна", 2: "дві"}

ORD_F = ["нульова", "перша", "друга", "третя", "четверта", "п'ята", "шоста", "сьома", "восьма", "дев'ята", "десята",
         "одинадцята", "дванадцята", "тринадцята", "чотирнадцята", "п'ятнадцята", "шістнадцята", "сімнадцята",
         "вісімнадцята", "дев'ятнадцята", "двадцята", "двадцять перша", "двадцять друга", "двадцять третя"]
ORD_DAY = ["", "перше", "друге", "третє", "четверте", "п'яте", "шосте", "сьоме", "восьме", "дев'яте", "десяте",
           "одинадцяте", "дванадцяте", "тринадцяте", "чотирнадцяте", "п'ятнадцяте", "шістнадцяте", "сімнадцяте",
           "вісімнадцяте", "дев'ятнадцяте", "двадцяте", "двадцять перше", "двадцять друге", "двадцять третє",
           "двадцять четверте", "двадцять п'яте", "двадцять шосте", "двадцять сьоме", "двадцять восьме",
           "двадцять дев'яте", "тридцяте", "тридцять перше"]
MONTHS = ["", "січня", "лютого", "березня", "квітня", "травня", "червня", "липня", "серпня", "вересня",
          "жовтня", "листопада", "грудня"]
WEEKDAYS = ["понеділок", "вівторок", "середа", "четвер", "п'ятниця", "субота", "неділя"]


def plural(n, one, few, many):
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def _below_1000(n, fem=False):
    out = []
    if n >= 100:
        out.append(HUNDREDS[n // 100]); n %= 100
    if n >= 20:
        out.append(TENS[n // 10]); n %= 10
        if n:
            out.append(FEM[n] if fem and n in FEM else UNITS[n])
    elif n:
        out.append(FEM[n] if fem and n in FEM else UNITS[n])
    return out


def number_words(n, fem=False):
    """1234 -> 'одна тисяча двісті тридцять чотири'. Дроби читаються як 'кома'."""
    if isinstance(n, float):
        if n == int(n):
            n = int(n)
        else:
            whole, frac = f"{abs(n):.2f}".rstrip("0").split(".")
            sign = "мінус " if n < 0 else ""
            lead = "нуль " * (len(frac) - len(frac.lstrip("0")))
            return f"{sign}{number_words(int(whole))} кома {lead}{number_words(int(frac))}"
    n = int(n)
    if n < 0:
        return "мінус " + number_words(-n, fem)
    if n == 0:
        return "нуль"
    if n >= 10 ** 12:
        return " ".join(UNITS[int(c)] for c in str(n))
    out = []
    for size, one, few, many, f in ((10 ** 9, "мільярд", "мільярди", "мільярдів", False),
                                    (10 ** 6, "мільйон", "мільйони", "мільйонів", False),
                                    (1000, "тисяча", "тисячі", "тисяч", True)):
        part, n = divmod(n, size)
        if part:
            out += _below_1000(part, f) + [plural(part, one, few, many)]
    return " ".join(out + _below_1000(n, fem))


def count(n, one, few, many, fem=False):
    return f"{number_words(n, fem)} {plural(n, one, few, many)}"


def time_words(h, m):
    base = f"{ORD_F[h]} година"
    return base + (" рівно" if m == 0 else " " + count(m, "хвилина", "хвилини", "хвилин", True))


def duration_words(sec):
    sec = int(sec)
    h, m, s = sec // 3600, sec % 3600 // 60, sec % 60
    out = []
    if h: out.append(count(h, "година", "години", "годин", True))
    if m: out.append(count(m, "хвилина", "хвилини", "хвилин", True))
    if s or not out: out.append(count(s, "секунда", "секунди", "секунд", True))
    return " ".join(out)


# ---------- розбір сказаного ----------

APOS = str.maketrans({c: "'" for c in "’‘`ʼ´′"})


def clean(text):
    text = text.lower().translate(APOS)
    text = re.sub(r"(?<=\d)\s*%", " відсотків", text)
    text = re.sub(r"(?<=\d)[.,](?=\d)", "<dot>", text)
    text = re.sub(r"(?<=\d):(?=\d\d\b)", "<colon>", text)
    text = re.sub(r"[^\w\s'+*/<>=-]|_", " ", text)
    text = re.sub(r"(?<!\w)-|-(?!\w)", " - ", text)
    return re.sub(r"\s+", " ", text.replace("<dot>", ".").replace("<colon>", ":")).strip()


WORD_NUM = {}
for _i, _w in enumerate(UNITS): WORD_NUM[_w] = _i
for _i, _w in enumerate(TENS):
    if _w: WORD_NUM[_w] = _i * 10
for _i, _w in enumerate(HUNDREDS):
    if _w: WORD_NUM[_w] = _i * 100
WORD_NUM.update({"одна": 1, "одну": 1, "одне": 1, "одного": 1, "дві": 2, "двох": 2, "трьох": 3, "чотирьох": 4,
                 "п'яти": 5, "шести": 6, "семи": 7, "восьми": 8, "дев'яти": 9, "десяти": 10, "двадцяти": 20,
                 "тридцяти": 30, "сорока": 40, "п'ятдесяти": 50, "ста": 100,
                 "ноль": 0, "пять": 5, "п'ять": 5, "шесть": 6, "семь": 7, "восемь": 8, "девять": 9, "двадцать": 20, "тридцать": 30,
                 "пятнадцять": 15, "пятнадцать": 15, "пятдесят": 50, "пятьдесят": 50, "шестьдесят": 60, "дев'ять": 9})
SCALES = {"тисяча": 1000, "тисячі": 1000, "тисяч": 1000, "тисячу": 1000,
          "мільйон": 10 ** 6, "мільйони": 10 ** 6, "мільйонів": 10 ** 6}
ORD_HOUR = {}
for _i, _w in enumerate(ORD_F):
    ORD_HOUR[_w] = _i
    ORD_HOUR[_w[:-1] + "ій"] = _i
    ORD_HOUR[_w[:-1] + ("у" if _w[-1] == "а" else "ю")] = _i


def words_to_digits(text):
    """'гучність тридцять п'ять' -> 'гучність 35'."""
    out, total, cur, active, last = [], 0, 0, False, 10 ** 9

    def flush():
        nonlocal total, cur, active, last
        if active:
            out.append(str(total + cur))
        total, cur, active, last = 0, 0, False, 10 ** 9

    for w in text.split():
        if w in WORD_NUM:
            v = WORD_NUM[w]
            size = 100 if v >= 100 else 10 if v >= 10 else 1     # розряд, який займає слово
            if active and last <= size:                          # "два три" це два числа, "двадцять три" одне
                flush()
            cur += v; active = True
            last = 1 if 10 <= v < 20 or v < 10 else size
        elif w in SCALES:
            total += (cur or 1) * SCALES[w]; cur = 0; active = True; last = 10 ** 9
        else:
            flush(); out.append(w)
    flush()
    return " ".join(out)


def first_number(text):
    m = re.search(r"-?\d+(?:\.\d+)?", words_to_digits(clean(text)))
    return None if not m else float(m.group()) if "." in m.group() else int(m.group())


_UNIT = r"(?P<u>год\w*|хв\w*|минут\w*|сек\w*)"
_DUR = re.compile(rf"(?:(?P<n>\d+(?:\.\d+)?)(?P<half>\s+з\s+половиною)?\s+|(?P<pv>пів|півтори|півтора|чверть)\s+)?{_UNIT}\b"
                  rf"|\b(?P<pivh>півгодини|пів години|півгодинки|полчаса)\b")


def parse_duration(text):
    """'годину двадцять хвилин' -> (4800, решта тексту). Немає тривалості: (None, text)."""
    t = words_to_digits(clean(text))
    total, spans = 0.0, []
    for m in _DUR.finditer(t):
        if spans and not re.fullmatch(r"\s*(?:і|й|та)?\s*", t[spans[-1][1]:m.start()]):
            break
        if m.group("pivh"):
            total += 1800
        else:
            u = m.group("u")
            mult = 3600 if u.startswith("год") else 60 if u[:2] in ("хв", "ми") else 1
            n = float(m.group("n")) if m.group("n") else {"пів": .5, "чверть": .25}.get(m.group("pv") or "", 1.5 if m.group("pv") else 1.0)
            total += (n + (.5 if m.group("half") else 0)) * mult
        spans.append(m.span())
    if not spans or total <= 0:
        return None, text
    rest = (t[:spans[0][0]] + " " + t[spans[-1][1]:]).strip()
    return int(round(total)), re.sub(r"\s+", " ", rest)


def parse_clock(text):
    """'о сьомій тридцять вечора' -> ((19, 30), решта)."""
    t = clean(text)
    hour = minute = None
    m = re.search(r"\b(?:о|об|на)\s+(\d{1,2})[:.](\d{2})\b", t)
    if m:
        hour, minute, span = int(m[1]), int(m[2]), m.span()
    else:
        names = "|".join(sorted(map(re.escape, ORD_HOUR), key=len, reverse=True))
        m = re.search(rf"\b(?:о|об|на)\s+(?:(\d{{1,2}})(?:-?(?:й|ій|та|у|ту))?|({names}))\b(?:\s+годин\w*)?", t)
        if not m:
            return None, text
        hour = int(m[1]) if m[1] else ORD_HOUR[m[2]]
        minute, end = 0, m.end()
        tail = words_to_digits(t[end:].strip())
        mm = re.match(r"(\d{1,2})(?:\s+хвилин\w*)?\b", tail)
        if mm and int(mm[1]) < 60:
            minute = int(mm[1])
            t = t[:end] + " " + tail[mm.end():]
        span = (m.start(), end)
    rest = t[span[1]:]
    part = re.match(r"\s*(ранку|вечора|дня|ночі)\b", rest)
    if part:
        rest = rest[part.end():]
        if part[1] in ("вечора", "дня") and hour < 12:
            hour += 12
        if part[1] == "ночі" and hour == 12:
            hour = 0
    if not (0 <= hour < 24 and 0 <= minute < 60):
        return None, text
    return (hour, minute), re.sub(r"\s+", " ", (t[:span[0]] + " " + rest)).strip()


_DAYS = {}
for _i, _w in enumerate(ORD_DAY):
    if _w:
        for _f in (_w, _w[:-1] + ("ього" if _w.endswith("третє") else "ого")):
            _DAYS[_f] = _i
_HOLIDAYS = {"нового року": (1, 1), "новий рік": (1, 1), "різдва": (25, 12), "різдво": (25, 12), "миколая": (6, 12), "дня незалежності": (24, 8),
             "дня закоханих": (14, 2), "дня валентина": (14, 2), "восьмого березня": (8, 3), "літа": (1, 6), "осені": (1, 9), "зими": (1, 12), "весни": (1, 3),
             "школи": (1, 9), "гелловіну": (31, 10), "хеловіну": (31, 10)}


def parse_day(text, today):
    """'двадцять п'ятого грудня' або 'нового року' -> найближча така дата, або None"""
    import datetime as dt
    t = clean(text)
    hit = next(((d, m) for k, (d, m) in _HOLIDAYS.items() if re.search(rf"\b{k}\b", t)), None)
    if not hit:
        m = re.search(r"\b(" + "|".join(MONTHS[1:]) + r")\b", t)
        if not m:
            return None
        before = t[:m.start()].strip()
        num = re.search(r"(\d{1,2})(?:-?(?:го|те|е))?$", before)
        day = int(num[1]) if num else next((_DAYS[k] for k in sorted(_DAYS, key=len, reverse=True) if before.endswith(k)), None)
        if not day:
            return None
        hit = (day, MONTHS.index(m[1]))
    for year in (today.year, today.year + 1, today.year + 2, today.year + 3, today.year + 4):
        try:
            d = dt.date(year, hit[1], hit[0])
        except ValueError:                       # 29 лютого
            continue
        if d >= today:
            return d
    return None


# ---------- підготовка тексту для голосу ----------

LAT = [("sch", "щ"), ("sh", "ш"), ("ch", "ч"), ("zh", "ж"), ("kh", "х"), ("ph", "ф"), ("th", "т"), ("ee", "і"),
       ("oo", "у"), ("ck", "к"), ("qu", "кв")]
LAT_CHAR = {"a": "а", "b": "б", "c": "к", "d": "д", "e": "е", "f": "ф", "g": "г", "h": "х", "i": "і", "j": "дж", "k": "к", "l": "л",
            "m": "м", "n": "н", "o": "о", "p": "п", "q": "к", "r": "р", "s": "с", "t": "т", "u": "у", "v": "в", "w": "в", "x": "кс",
            "y": "і", "z": "з"}
LAT_WORDS = {"jarvis": "джарвіс", "youtube": "ютуб", "google": "гугл", "chrome": "хром", "windows": "віндовс",
             "github": "гітхаб", "telegram": "телеграм", "discord": "діскорд", "steam": "стім", "spotify": "спотіфай",
             "wifi": "вай фай", "wi-fi": "вай фай", "bluetooth": "блютуз", "word": "ворд", "excel": "ексель",
             "gmail": "джимейл", "microsoft": "майкрософт", "edge": "едж", "firefox": "файрфокс", "code": "код",
             "visual": "візуал", "studio": "студіо", "netflix": "нетфлікс", "instagram": "інстаграм",
             "facebook": "фейсбук", "tiktok": "тікток", "viber": "вайбер", "whatsapp": "вотсап", "zoom": "зум"}


def cyrillic(word):
    """Латинське слово українськими літерами, приблизно за звучанням."""
    w = "".join(c for c in unicodedata.normalize("NFD", word.lower()) if not unicodedata.combining(c) or c in "\u0306\u0308")
    w = unicodedata.normalize("NFC", w)
    if w in LAT_WORDS:
        return LAT_WORDS[w]
    for a, b in LAT:
        w = w.replace(a, b)
    return "".join(LAT_CHAR.get(c, c) for c in w)


def _latin(m):
    return cyrillic(m.group())


def speakable(text):
    """Числа словами, латиниця кирилицею: голос читає лише українські літери."""
    t = text.translate(APOS)
    t = re.sub(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", lambda m: time_words(int(m[1]), int(m[2])), t)
    t = re.sub(r"(-?\d+)\s*°\s*[CС]?", lambda m: count(int(m[1]), "градус", "градуси", "градусів"), t)
    t = re.sub(r"(-?\d+)\s*%", lambda m: count(int(m[1]), "відсоток", "відсотки", "відсотків"), t)
    t = re.sub(r"(?<![\w.,-])(\d+)(?=\s+(?:хвилин|годин|секунд|гривн|тисяч|команд|нотат)\w*)", lambda m: number_words(int(m[1]), True), t)
    t = re.sub(r"\bгрн\b\.?", "гривень", t)
    t = re.sub(r"(?<![\w.])-?\d+(?:[.,]\d+)?", lambda m: number_words(float(m[0].replace(",", ".")) if re.search("[.,]", m[0]) else int(m[0])), t)
    t = re.sub(r"[A-Za-z][A-Za-z-]*", _latin, t)
    t = t.replace("–", "—").replace("…", ".").replace("\n", ". ")
    t = re.sub(r"[«»\"()\[\]{}*#№/\\|<>=+~^&@$€₴_]", " ", t)
    return re.sub(r"\s+", " ", t).strip()
