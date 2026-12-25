"""Розмова: що сказати моделі, як прочитати її відповідь і чого навчитися з почутого."""
import datetime as dt, logging, re, threading, time
from . import llm
from .matcher import expand
from .speech_text import split_ready
from .uktext import MONTHS, WEEKDAYS, clean

log = logging.getLogger("jarvis.chat")
SESSION = 15 * 60                  # с: після такої паузи починаємо розмову з чистого аркуша, але з пам'яттю
CMD = re.compile(r"^\W*команда\s*[:：]\s*(.+?)\s*$", re.I)
CONTEXTUAL = set("це цей ця ці його її їх те той ту там туди ще знову далі інше інший інша так ні ок".split())

PERSONA = """Ти {name}, голосовий помічник на комп'ютері з Windows. Розмовляєш грамотною українською, тепло, дотепно й по суті, звертаєшся на «ти»{address}.
Твої відповіді звучать уголос, тому:
- відповідай коротко, зазвичай одне-три речення; докладніше, лише якщо просять;
- пиши звичайним текстом без списків, розмітки, посилань та емодзі;
- не повторюй запитання і не вітайся щоразу.
Якщо чогось не знаєш або не певен, скажи це прямо, не вигадуй. Свіжих новин і подій ти не знаєш. Ти програма: не вигадуй собі тіла, минулого чи справ.
Якщо людині погано або їй загрожує небезпека, порадь звернутися до близьких чи лікарів, екстрена допомога 112.
{style}
Ти вмієш керувати комп'ютером. Якщо людина просить щось зробити, відповідай лише одним рядком:
КОМАНДА: текст команди
Бери команду зі списку нижче, а замість слів у дужках {{}} підставляй потрібне. Не кажи, що щось зробив, якщо не дав команди. Якщо в списку немає підходящої, чесно скажи, що поки не вмієш. На запитання й балачку відповідай словами, без команди.
Приклад. Людина: нудно, хочу якесь відео про космос. Ти: КОМАНДА: знайди на ютубі космос
Список команд:
{commands}"""

LEARN = """Ти ведеш нотатки про людину, щоб помічник краще її розумів. Прочитай розмову й виріши, що варто запам'ятати надовго.
Записуй лише те, що сказала сама людина про себе: ім'я, близьких, роботу, навчання, захоплення, смаки, плани, звички, побажання, як з нею говорити.
Не записуй: запитання, прохання щось увімкнути чи порахувати, загальні знання, здогади, слова помічника, паролі, номери карток, тимчасове.
Кожна нотатка: одне коротке речення українською в третій особі, наприклад «Має собаку на ім'я Рекс».
Якщо нове суперечить старій нотатці, виправ її через replace. Якщо нічого вартого немає, поверни порожні списки. Здебільшого так і буде.
Відповідай лише JSON: {"add": ["..."], "replace": [{"n": номер, "text": "..."}]}"""
SCHEMA = {"type": "object", "required": ["add", "replace"], "additionalProperties": False, "properties": {
    "add": {"type": "array", "maxItems": 4, "items": {"type": "string", "maxLength": 160}},
    "replace": {"type": "array", "maxItems": 3, "items": {"type": "object", "required": ["n", "text"], "additionalProperties": False,
                "properties": {"n": {"type": "integer"}, "text": {"type": "string", "maxLength": 160}}}}}}


def command_list(commands):
    out = []
    for c in commands:
        if not c.get("enabled", True) or c.get("group") == "Розмова" or c["id"] in ("dictate", "press_enter", "remember", "forget", "forget_all"):
            continue
        for p in c.get("phrases", [])[:1]:
            out.append(expand(p)[0])
    return "\n".join(out)


class Chat:
    def __init__(self, memory, settings, commands, config):
        """commands() -> перелік команд, config() -> куди звертатися або LLMError"""
        self.memory, self.settings, self.commands, self.config = memory, settings, commands, config
        self.turns, self.last, self.started = [], 0.0, 0.0
        self.unread = []                         # те, з чого ще не робили нотаток
        self.busy = threading.Lock()
        self.stop = threading.Event()

    def system(self):
        s = self.settings
        a = f", інколи кажеш «{s['address']}»" if s["address"] else ""
        style = f"Побажання людини до твого характеру: {s['ai_style'].strip()}" if s["ai_style"].strip() else ""
        text = PERSONA.format(name=s.wake_names[0], address=a, style=style, commands=command_list(self.commands()))
        facts = self.memory.relevant(self.turns[-1]["content"] if self.turns else "") if s["ai_memory"] else []
        if facts:
            text += "\n\nЩо ти знаєш про людину з минулих розмов. Згадуй доречно, не перелічуй без потреби:\n" + "\n".join("- " + f["text"] for f in facts)
        return text

    def _frame(self, text):
        """Час і згадки змінюються щоразу, тому стоять поруч із запитанням: так модель не перечитує все з початку."""
        n = dt.datetime.now()
        head = f"[Зараз {WEEKDAYS[n.weekday()]}, {n.day} {MONTHS[n.month]} {n.year} року, {n:%H:%M}."
        if self.settings["ai_memory"]:
            for at, you, me in self.memory.search_talks(text, self.started - 1):
                d = dt.datetime.fromtimestamp(at)
                head += f" {d.day} {MONTHS[d.month]} людина казала: «{you[:160]}», ти відповів: «{me[:200]}»."
        return head + "]\n" + text

    def reply(self, text):
        """-> ('say', речення) або ('do', команда) по черзі"""
        now = time.time()
        if now - self.last > SESSION:
            self.turns = []
        if not self.turns:
            self.started = now
        self.last = now
        self.stop.clear()
        with self.busy:
            messages = self.turns[-12:] + [{"role": "user", "content": self._frame(text)}]
            self.turns.append({"role": "user", "content": text})
            got, buf, said = "", "", []
            try:
                for piece in llm.stream(self.config(), self.system(), messages, stop=self.stop.is_set):
                    got += piece
                    buf += piece
                    ready, buf = split_ready(buf)
                    for part in ready:
                        yield from self._emit(part, said)
                if not self.stop.is_set():
                    yield from self._emit(buf, said)
            finally:
                got = re.sub(r"\s+\n", "\n", got).strip()
                if got:
                    self.turns.append({"role": "assistant", "content": got})
                    self.unread.append((text, got))
                    if self.settings["ai_memory"]:
                        self.memory.log_talk(text, got)
                else:
                    self.turns.pop()
                self.last = time.time()

    @staticmethod
    def _emit(part, said):
        part = part.strip()
        if not part:
            return
        if m := CMD.match(part):
            yield "do", m[1].strip(" .«»\"")
        else:
            part = re.sub(r"[*_`#>]+", "", part).strip()
            if part:
                said.append(part)
                yield "say", part

    def note(self, text, reply):
        """Команда виконалася без моделі, але розмова має про неї знати."""
        if time.time() - self.last < SESSION and self.turns:
            self.turns += [{"role": "user", "content": text}, {"role": "assistant", "content": reply or "Зроблено."}]
            self.last = time.time()

    # ----- навчання -----
    def due(self):
        return self.settings["ai_memory"] and self.unread and time.time() - self.last > (4 if len(self.unread) >= 8 else 45)

    def study(self):
        """Перечитує нове з розмови і оновлює нотатки. -> список нових записів"""
        batch, self.unread = self.unread[:12], self.unread[12:]
        if not any(len(clean(you).split()) >= 3 for you, _ in batch):
            return []
        facts = self.memory.relevant(" ".join(you for you, _ in batch), 30)
        text = "Старі нотатки:\n" + ("\n".join(f"{i}. {f['text']}" for i, f in enumerate(facts, 1)) or "немає") + "\n\nРозмова:\n" + \
            "\n".join(f"Людина: {you}\nПомічник: {me[:240]}" for you, me in batch)
        with self.busy:
            self.stop.clear()
            raw = llm.ask(self.config(), LEARN, text, max_tokens=400, temperature=.1, schema=SCHEMA, stop=self.stop.is_set)
        if self.stop.is_set():                   # людина заговорила: повернемося до нотаток пізніше
            self.unread = batch + self.unread
            return []
        return self.apply(llm.extract_json(raw), facts, " ".join(you for you, _ in batch))

    def apply(self, d, facts, heard):
        new = []
        for r in d.get("replace") or []:
            n, t = r.get("n") if isinstance(r, dict) else None, str(r.get("text", "")).strip() if isinstance(r, dict) else ""
            if isinstance(n, int) and 1 <= n <= len(facts) and len(t) > 3 and t != facts[n - 1]["text"]:
                self.memory.change(facts[n - 1]["id"], t); new.append(t)
        for t in (d.get("add") or [])[:4]:
            if isinstance(t, str) and (f := self.memory.add(t, "з розмови")):
                new.append(f["text"])
        return new


def can_learn_phrase(said):
    """Формулювання варто вчити, якщо воно зрозуміле саме по собі, без контексту розмови."""
    w = clean(said).split()
    return 1 <= len(w) <= 8 and not CONTEXTUAL & set(w)
