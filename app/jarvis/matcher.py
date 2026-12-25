"""Зіставляє почуте з фразами команд. Терпить помилки розпізнавання, але не плутає протилежне.

Синтаксис фраз:  знайди в гуглі {запит}   гучність {число}   (зроби|постав) гучніше   відкрий [мені] пошту
"""
import re
from functools import lru_cache
from rapidfuzz import fuzz
from .uktext import LAT_WORDS, clean, cyrillic, words_to_digits

FILLERS = {"будь", "ласка", "ну", "прошу", "бо", "ок", "окей", "слухай", "давай", "можеш", "би", "б", "ж", "же", "мені", "а", "ей", "гей"}
OPPOSITES = [
    ({"увімкни", "ввімкни", "включи", "вмикай", "увімкнути"}, {"вимкни", "виключи", "вимикай", "вимкнути"}),
    ({"відкрий", "відкрити"}, {"закрий", "закрити"}),
    ({"гучніше", "голосніше"}, {"тихіше"}),
    ({"яскравіше", "світліше"}, {"темніше"}),
    ({"наступна", "наступний", "наступну", "наступне"}, {"попередня", "попередній", "попередню", "попереднє"}),
    ({"збільш", "додай", "підніми"}, {"зменш", "забери", "знизь"}),
    ({"розгорни"}, {"згорни"}),
    ({"зупини", "скасуй"}, {"постав", "запусти", "почни"}),
    ({"вправо", "праворуч"}, {"вліво", "ліворуч"}),
    ({"ввечері", "вечора"}, {"вранці", "ранку"}),
]
NUMERIC = ("число", "відсоток", "кількість")
_SLOT = re.compile(r"\{([^{}]+)\}")


# Модель багатомовна й коротке українське слово інколи записує по-російськи ("кто ты", "вымкни экран").
# Для порівняння зводимо обидва боки до спільного вигляду. На текст нотаток і пошуку це не впливає.
SLIPS = {"кто": "хто", "что": "що", "как": "як", "сколько": "скільки", "будет": "буде", "это": "це", "найди": "знайди",
         "открой": "відкрий", "откры": "відкрий", "открыть": "відкрий", "закрыть": "закрий", "закрить": "закрий", "відкрить": "відкрий", "закрой": "закрий", "сделай": "зроби", "выключи": "вимкни", "включи": "увімкни",
         "громче": "гучніше", "тише": "тихіше", "сейчас": "зараз", "сегодня": "сьогодні", "какая": "яка", "какой": "який",
         "какие": "які", "который": "котра", "поставь": "постав", "напомни": "нагадай", "следующая": "наступна",
         "предыдущая": "попередня", "спасибо": "дякую", "привет": "привіт", "скажи": "скажи", "вай-фай": "вай фай"}
_FOLD = str.maketrans({"і": "и", "ї": "и", "ы": "и", "э": "е", "є": "е", "ё": "о", "ґ": "г", "ь": None, "ъ": None, "'": None, "-": " "})


@lru_cache(maxsize=8192)
def fold(text):
    words = (cyrillic(w) if re.search("[a-z]", w) else SLIPS.get(w, w) for w in text.split())
    return " ".join(words).translate(_FOLD)


def expand(phrase, limit=120):
    """Розкриває (а|б) та [необов'язкове] у перелік звичайних фраз."""
    m = re.search(r"\(([^()\[\]]*)\)|\[([^()\[\]]*)\]", phrase)
    if not m:
        return [re.sub(r"\s+", " ", phrase).strip()]
    options = m[1].split("|") if m[1] is not None else m[2].split("|") + [""]
    out = []
    for o in options:
        for e in expand(phrase[:m.start()] + o + phrase[m.end():], limit):
            if e and e not in out:
                out.append(e)
        if len(out) >= limit:
            break
    return out[:limit]


def normalize(text):
    words = re.sub(r"\bбудь ?ласка\b", " ", clean(text)).split()
    i = 0
    while i < len(words) - 1 and words[i] in FILLERS:
        i += 1
    words = [LAT_WORDS.get(w, w) for w in words[i:]]
    return " ".join(w for n, w in enumerate(words) if not (w == "мені" and 0 < n < 3)) or clean(text)


@lru_cache(maxsize=4096)
def _side(word):
    """Для слова-антипода повертає (номер пари, бік)."""
    word = fold(word)
    best = (0, None)
    for i, pair in enumerate(OPPOSITES):
        for s, group in enumerate(pair):
            for g in group:
                r = fuzz.ratio(word, fold(g))
                if r > best[0]:
                    best = (r, (i, s))
    return best[1] if best[0] >= 84 else None


def _conflict(a_words, b_words):
    a = {x for x in map(_side, a_words) if x}
    b = {x for x in map(_side, b_words) if x}
    return any((i, 1 - s) in b and (i, s) not in b for i, s in a)


def _similar(a, b):
    """Схожість двох уривків. Пробіли модель часом ставить не там, тому рахуємо і без них."""
    a, b = fold(a), fold(b)
    return max(fuzz.ratio(a, b), fuzz.ratio(a.replace(" ", ""), b.replace(" ", "")) - 1)


class Pattern:
    def __init__(self, phrase):
        self.phrase = phrase
        self.parts = []
        pos = 0
        for m in _SLOT.finditer(phrase):
            self._lit(phrase[pos:m.start()])
            self.parts.append(("slot", m[1].strip()))
            pos = m.end()
        self._lit(phrase[pos:])
        self.slots = [v for k, v in self.parts if k == "slot"]
        self.lits = [v for k, v in self.parts if k == "lit"]
        self.weight = sum(map(len, self.lits))
        self.words = " ".join(self.lits).split()
        self.penalty = sum(2 if n.split()[0] in NUMERIC else 8 for n in self.slots)      # точна фраза важливіша за загальну

    def _lit(self, s):
        s = normalize(s) if s.strip() else ""
        if s:
            self.parts.append(("lit", s))

    def match(self, text, floor=70):
        """-> (оцінка 0..~105, {слот: значення}) або None."""
        words = text.split()
        if not words or not self.lits:
            return None
        if not self.slots:
            if _conflict(words, self.words):
                return None
            lit = self.lits[0]
            s = _similar(text, lit)
            if len(self.words) > 1:
                s = max(s, fuzz.token_sort_ratio(fold(text), fold(lit)) - 4)
            return (s + min(self.weight, 30) * .15, {}) if s >= floor else None
        best = self._walk(words, 0, 0, floor)
        if not best:
            return None
        total, slots, used = best
        if _conflict(used, self.words):
            return None
        return total / self.weight + min(self.weight, 30) * .15, slots

    def _walk(self, words, i, part, floor):
        if part == len(self.parts):
            return (0.0, {}, []) if i == len(words) else None
        kind, val = self.parts[part]
        best = None
        if kind == "lit":
            n = len(val.split())
            for size in range(max(1, n - 1), n + 2):
                chunk = words[i:i + size]
                if len(chunk) < size:
                    break
                r = _similar(" ".join(chunk), val)
                if r < max(floor, 88 if len(val) <= 5 else 0):
                    continue
                rest = self._walk(words, i + size, part + 1, floor)
                if rest and (not best or r * len(val) + rest[0] > best[0]):
                    best = (r * len(val) + rest[0], rest[1], chunk + rest[2])
            return best
        last = part == len(self.parts) - 1
        for end in ([len(words)] if last else range(i + 1, len(words))):
            value = " ".join(words[i:end])
            if not value:
                return None
            if val.split()[0] in NUMERIC:
                m = re.fullmatch(r"(-?\d+(?:\.\d+)?)(?:\s+(?:відсот|градус|процент)\w*)?", words_to_digits(value))
                if not m:
                    continue
                value = m[1]
            rest = self._walk(words, end, part + 1, floor)
            if rest and (not best or rest[0] > best[0]):
                best = (rest[0], {val: value, **rest[1]}, rest[2])
        return best


def compile_command(cmd):
    return [Pattern(e) for p in cmd.get("phrases", []) if p.strip() for e in expand(p)]


class Matcher:
    def __init__(self, commands=(), threshold=78):
        self.threshold = threshold
        self.load(commands)

    def load(self, commands):
        self.items = [(c, compile_command(c)) for c in commands if c.get("enabled", True)]

    def best(self, text):
        """-> (команда, слоти, оцінка) або None."""
        norm = normalize(text)
        hits = []
        for cmd, pats in self.items:
            for p in pats:
                r = p.match(norm, max(60, self.threshold - 10))
                if r and r[0] >= self.threshold:
                    hits.append((r[0] - p.penalty, r[0], p, cmd, r[1]))
        if not hits:
            return None
        top = max(hits, key=lambda h: h[0])
        # «знайди на розетці …», почуте як «знайди на розиці …», ближче до Розетки, ніж до загального «знайди …»
        for h in sorted(hits, key=lambda h: -h[2].weight):
            if h[2].slots and top[2].slots and h[2].weight >= top[2].weight + 5 and h[0] >= top[0] - 14 \
                    and h[2].words[:len(top[2].words)] == top[2].words:
                top = h
                break
        return top[3], top[4], top[1]

    def complete(self, text):
        """Команда впевнена, і жодна інша не починається з цих самих слів. -> (команда, слоти) або None"""
        hit = self.best(text)
        if not hit or hit[2] < 90:
            return None
        if hit[0].get("quick"):                  # продовження можливе, але рідкісне: «котра година … в Токіо»
            return hit[0], hit[1]
        said = fold(normalize(text))
        for cmd, pats in self.items:
            for p in pats:
                head = fold(p.parts[0][1]) if p.parts and p.parts[0][0] == "lit" else ""
                if head.startswith(said + " ") or (len(p.parts) > 1 and head == said):
                    return None
        return hit[0], hit[1]

    def suggest(self, text, n=3):
        norm = normalize(text)
        scored = {}
        for cmd, pats in self.items:
            for p in pats:
                s = fuzz.token_set_ratio(fold(norm), fold(" ".join(p.lits)))
                if s > scored.get(cmd["id"], (0,))[0]:
                    scored[cmd["id"]] = (s, p.phrase)
        return [ph for s, ph in sorted(scored.values(), reverse=True)[:n] if s >= 50]


def split_chain(text):
    parts = re.split(r"\s+(?:(?:а|і|й|та)\s+)?(?:потім|після цього)\s+", clean(text))
    return parts if len(parts) > 1 else []


# ---------- ключове слово ----------

def _name(s):
    """Зводить звуки, які модель плутає в незнайомому імені: Джарвіз, Джарвис, Джервісь."""
    return fold(" ".join(cyrillic(w) for w in s.split())).replace(" ", "").replace("з", "с").replace("дс", "дж")


def find_wake(text, names, threshold=72):
    """Шукає ім'я на початку фрази. -> (True, решта) або (False, '')."""
    words = clean(text).split()
    for name in names:                           # ім'я злилося з наступним словом: «джарвіспочинаємо»
        target = _name(clean(name))
        if words and len(target) >= 5 and len(words[0]) >= len(target) + 3 and _name(words[0]).startswith(target):
            return True, " ".join([words[0][len(target):]] + words[1:])
    for start in range(min(2, len(words))):
        if start and words[0] not in FILLERS | {"хей", "привіт", "агов", "рей", "hey", "добре", "так"}:
            break
        for name in names:
            target = _name(clean(name))
            if not target:
                continue
            for size in (1, 2, 3):
                chunk = words[start:start + size]
                if len(chunk) < size:
                    break
                got = _name(" ".join(chunk))
                if abs(len(got) - len(target)) <= 2 and fuzz.ratio(got, target) >= threshold:
                    return True, " ".join(words[start + size:])
    return False, ""
