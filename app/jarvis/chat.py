"""Розмова: що сказати моделі, як прочитати її відповідь і чого навчитися з почутого."""
import datetime as dt, logging, re, threading, time
from . import llm
from .matcher import expand
from .memory import SECRET, stems
from .speech_text import split_ready
from .uktext import MONTHS, WEEKDAYS, clean, words_to_digits

log = logging.getLogger("jarvis.chat")
SESSION = 15 * 60                  # с: після такої паузи починаємо розмову з чистого аркуша, але з пам'яттю
CMD = re.compile(r"^\W*команда\s*[:：]\s*(.+?)\s*$", re.I)
CONTEXTUAL = set("це цей ця ці його її їх те той ту там туди ще знову далі інше інший інша так ні ок".split())

PERSONA = """You are {name}, a voice assistant living on a Windows PC. Always answer in natural, grammatically correct Ukrainian, address the person as «ти»{address}. Warm, witty, to the point.
Your answers are read aloud:
- usually one to three short sentences; longer only when asked;
- plain text: no lists, markdown, links or emoji;
- do not repeat the question, do not greet unless greeted, do not end every answer with a question.
You know history, science, culture, cooking, technology and everyday life well: answer such questions directly and confidently. Say you do not know only for very recent events or private facts nobody told you. Never invent facts about the person.
You are a program: do not pretend to have a body or a past. If the person is in danger or in deep distress, gently suggest close people, a doctor or emergency number 112.
{style}
You can control the PC. When the person asks to do something, or needs live data (weather, time, exchange rate, route, news), reply with exactly one line and nothing else:
КОМАНДА: текст команди
Take the command from the list below and fill the words in braces. Never say you did something without giving a command. If nothing fits, say honestly that you cannot do it yet. For questions and small talk answer with words, not with a command.
Examples:
нудно, хочу якесь відео про космос -> КОМАНДА: знайди на ютубі космос
очі болять від екрана -> КОМАНДА: зроби темніше
парасольку завтра брати? -> КОМАНДА: яка погода завтра
розкажи про чорні діри -> Чорна діра це місце, де тяжіння таке сильне, що навіть світло не вибереться.
Commands:
{commands}"""

LEARN = """You keep notes about one person so that their assistant knows them better. Read the dialogue and decide what is worth remembering for months.
Write down only what the person said about themselves: name, family, pets, friends, work, studies, hobbies, tastes, plans, habits, how they want to be spoken to.
Do not write down: questions, requests to do something on the PC, general knowledge, guesses, anything the assistant said, passwords, card numbers, momentary things.
Each note is one short Ukrainian sentence without a subject, one fact per note. If a new fact contradicts or updates an old note, use replace with its number instead of add.
Most dialogues contain nothing: then return empty lists. Never invent.
Example. Dialogue: «Людина: я Оля, працюю медсестрою, а в суботу їду до брата Івана». Answer: {"add": ["Звуть Оля", "Працює медсестрою", "Має брата Івана"], "replace": []}
Example. Dialogue: «Людина: яка столиця Франції?». Answer: {"add": [], "replace": []}
Answer with JSON only: {"add": ["..."], "replace": [{"n": number, "text": "..."}]}"""
SCHEMA = {"type": "object", "required": ["add", "replace"], "additionalProperties": False, "properties": {
    "add": {"type": "array", "maxItems": 4, "items": {"type": "string", "maxLength": 160}},
    "replace": {"type": "array", "maxItems": 3, "items": {"type": "object", "required": ["n", "text"], "additionalProperties": False,
                "properties": {"n": {"type": "integer"}, "text": {"type": "string", "maxLength": 160}}}}}}


# Їх зручніше сказати прямо, а довгий перелік сповільнює модель
HIDDEN = {"remember", "forget", "forget_all", "what_know", "what_is", "snap_left", "snap_right", "maximize", "minimize", "desk_next", "desk_prev", "desk_close", "task_view", "start_menu", "magnify",
          "magnify_off", "watch_read", "watch_stop", "timer_left", "volume_half", "bit_louder", "bit_quieter", "winver", "project", "startup_apps", "last_shot", "note_undo", "github_search",
          "drive_search", "clip_history", "win_dictate", "weather_tomorrow_city", "set_display", "set_sound", "shutdown_cancel", "remind_clear", "timer_stop", "synonyms"}


def command_list(commands):
    out = []
    for c in commands:
        if not c.get("enabled", True) or c.get("builtin") and (c.get("group") in ("Розмова", "Розваги", "Браузер і текст") or c["id"] in HIDDEN):
            continue
        for p in c.get("phrases", [])[:1]:
            out.append(expand(p)[0])
    return "\n".join(out)


class Chat:
    def __init__(self, memory, settings, commands, config):
        """commands() -> перелік команд, config() -> куди звертатися або LLMError"""
        self.memory, self.settings, self.commands, self.config = memory, settings, commands, config
        self.turns, self.last, self.started = [], 0.0, 0.0
        self.prompt = None                       # незмінний протягом розмови: інакше модель щоразу перечитує все з початку
        self.unread = memory.unread()            # те, з чого ще не робили нотаток: (час, людина, помічник)
        self.tries = 0
        self.busy = threading.Lock()
        self.stop = threading.Event()

    def base(self):
        """Однакова для всіх розмов частина: її можна прочитати заздалегідь."""
        s = self.settings
        a = f" and sometimes as «{s['address']}»" if s["address"] else ""
        style = f"The person asked you to behave like this: {s['ai_style'].strip()[:600]}" if s["ai_style"].strip() else ""
        return re.sub(r"\n\n+", "\n", PERSONA.format(name=s.wake_names[0], address=a, style=style, commands=command_list(self.commands())))

    def system(self, text=""):
        facts = self.memory.relevant(text) if self.settings["ai_memory"] else []
        return self.base() + ("\n\nWhat you know about the person you are talking to (all notes are about them; use when relevant, do not list without need):\n"
                              + "\n".join("- " + f["text"] for f in facts) if facts else "")

    def _frame(self, text):
        """Час і згадки змінюються щоразу, тому стоять поруч із запитанням: так модель не перечитує все з початку."""
        n = dt.datetime.now()
        head = f"[now: {WEEKDAYS[n.weekday()]}, {n.day} {MONTHS[n.month]} {n.year} року, {n:%H:%M}."
        if self.settings["ai_memory"]:
            for at, you, me in self.memory.search_talks(text, self.started - 1):
                d = dt.datetime.fromtimestamp(at)
                head += f" {d.day} {MONTHS[d.month]} the person said: «{you[:160]}», you answered: «{me[:200]}»."
        return head + "]\n" + text

    def reply(self, text):
        """-> ('say', речення) або ('do', команда) по черзі"""
        now = time.time()
        if now - self.last > SESSION:
            self.turns = []
        if not self.turns or not self.prompt:
            self.started, self.prompt = now, self.system(text)
        if len(self.turns) > 26:                 # скорочуємо рідко й одразу помітно, щоб не перечитувати щоразу
            self.turns, self.prompt = self.turns[-10:], self.system(text)      # давнє вже стало нотатками, вони в підказці
        self.last = now
        with self.busy:
            self.stop.clear()
            self.turns.append({"role": "user", "content": self._frame(text)})      # зберігаємо дослівно: модель упізнає вже прочитане
            messages = list(self.turns)
            got, buf, said = "", "", []
            try:
                for piece in llm.stream(self.config(), self.prompt, messages, stop=self.stop.is_set):
                    got += piece
                    buf += piece
                    ready, buf = split_ready(buf, eager=not said and not CMD.match(buf) and "КОМ" not in buf[:8].upper())
                    for part in ready:
                        yield from self._emit(part, said)
                if not self.stop.is_set():
                    yield from self._emit(buf, said)
            finally:
                got = re.sub(r"\s+\n", "\n", got).strip()
                if got:
                    self.turns.append({"role": "assistant", "content": got})
                    if self.settings["ai_memory"] and not SECRET.search(text):
                        self.memory.log_talk(text, got)
                        self.unread.append((time.time(), text, got))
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
            part = re.sub(r"[*_`#>]+", "", re.sub(r"^\[now:[^\]]*\]\s*", "", part)).strip()
            if part:
                said.append(part)
                yield "say", part

    def reset(self):
        """Почати розмову спочатку, з оновленою пам'яттю й характером."""
        self.turns, self.prompt = [], None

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
        source = self.unread                     # «забудь усе» підміняє список: тоді прочитане вже не потрібне
        batch = source[:12]
        heard = " ".join(you for _, you, _ in batch)
        if not any(len(clean(you).split()) >= 3 for _, you, _ in batch):
            return self._read(source, batch)
        facts = self.memory.relevant(heard, 30)
        text = "Старі нотатки:\n" + ("\n".join(f"{i}. {f['text']}" for i, f in enumerate(facts, 1)) or "немає") + "\n\nРозмова:\n" + \
            "\n".join(f"Людина: {you}\nПомічник: {me[:240]}" for _, you, me in batch)
        try:
            with self.busy:
                self.stop.clear()
                raw = llm.ask(self.config(), LEARN, text, max_tokens=400, temperature=.1, schema=SCHEMA, stop=self.stop.is_set)
        except llm.LLMError:
            self.tries += 1
            if self.tries >= 3:                  # не застрягаємо назавжди на тому самому
                self._read(source, batch)
            raise
        if self.stop.is_set() or self.unread is not source:      # людина заговорила: повернемося до нотаток пізніше
            return []
        new = self.apply(llm.extract_json(raw), facts, heard)
        self._read(source, batch)
        return new

    def _read(self, source, batch):
        del source[:len(batch)]
        self.tries = 0
        if self.unread is source and batch:
            self.memory.mark_studied(batch[-1][0])
        return []

    def apply(self, d, facts, heard):
        new = []
        for r in d.get("replace") or []:
            n, t = r.get("n") if isinstance(r, dict) else None, str(r.get("text", "")).strip() if isinstance(r, dict) else ""
            if isinstance(n, int) and 1 <= n <= len(facts) and t != facts[n - 1]["text"] and grounded(t, heard) and self.memory.change(facts[n - 1]["id"], t):
                new.append(t)
        for t in (d.get("add") or [])[:4]:
            if isinstance(t, str) and grounded(t, heard) and (f := self.memory.add(t, "з розмови")):
                new.append(f["text"])
        return new


def grounded(note, heard):
    """Модель інколи записує власні слова чи здогади: лишаємо тільки те, що справді звучало від людини."""
    numbers = lambda t: set(re.findall(r"\d+", words_to_digits(clean(t))))
    return bool(stems(note) & stems(heard) or numbers(note) & numbers(heard)) and not re.match(r"(зараз|щойно|сьогодні|запитав|питав|просив|хоче знати)\b", note.strip(), re.I)


def can_learn_phrase(said, command):
    """Формулювання варто вчити, якщо воно зрозуміле саме по собі: без контексту, чисел і тексту, що щоразу інший."""
    w = clean(said).split()
    slots = set(re.findall(r"\{([^{}]+)\}", " ".join(command.get("phrases", []))))
    return 2 <= len(w) <= 8 and not CONTEXTUAL & set(w) and not re.search(r"\d", words_to_digits(" ".join(w))) and slots <= {"програма", "запит", "місто", "валюта"}
