"""Отримує текст, знаходить команду, перепитує небезпечне, виконує, повертає відповідь."""
import logging, re, time
from . import actions, winapi
from .chat import can_learn_phrase
from .matcher import NUMERIC, Matcher, split_chain
from .uktext import clean

log = logging.getLogger("jarvis.brain")
SURE = 86                          # нижче цієї оцінки з увімкненою розмовою питаємо модель
YES = {"так", "ага", "угу", "підтверджую", "звісно", "звичайно", "да", "авжеж", "виконуй", "погоджуюсь", "точно", "роби"}
NO = {"ні", "нє", "не", "скасуй", "відміна", "стоп", "неа", "зупинись", "відбій"}


class Result:
    def __init__(self, text="", voice=None, ok=True, ask=False, title="", talk=False, fallback=None):
        self.text, self.voice, self.ok, self.ask, self.title = text, text if voice is None else voice, ok, ask, title
        self.talk, self.fallback = talk, fallback              # це розмова: відповідатиме модель, а якщо не зможе, спрацює fallback


class Brain:
    def __init__(self, ctx, store, settings):
        self.ctx, self.store, self.settings = ctx, store, settings
        self.matcher = Matcher()
        self.waiting = None
        self.last = ""
        self.mind = None                         # з'являється, коли є кому думати
        self.learned = None                      # (час, запис): щойно вивчене формулювання можна скасувати словом «ні»
        self.reload()

    def reload(self):
        self.matcher.threshold = {"strict": 86, "normal": 78, "loose": 70}.get(self.settings["match"], 78)
        self.matcher.load(self.store.all())

    def handle(self, text):
        if self.waiting:
            cmd, slots = self.waiting
            self.waiting = None
            words = set(clean(text).split())
            if words & NO:
                return Result("Гаразд, скасовано.")
            if words & YES:
                return self.execute(cmd, slots)
            # не так і не ні: це могла бути нова команда
        if special := self._lessons(text):
            return special
        hit = self.matcher.best(text)
        thinks = bool(self.mind and self.mind.ready())
        if self.mind and (not hit or hit[2] < 96) and (p := self.mind.memory.recall_phrase(text)):
            hit = self.matcher.best(p["does"]) or hit
        elif thinks and hit and (hit[0].get("ai_first") or hit[2] < SURE):
            return Result(talk=True, fallback=hit)              # схоже на команду, але не певен: модель розбереться
        if not hit:
            chain = [self.matcher.best(p) for p in split_chain(text)]
            if chain and all(chain) and not any(c[0].get("confirm") for c in chain):
                rs = []
                for c in chain:
                    rs.append(self.execute(c[0], c[1]))
                    if not rs[-1].ok:
                        break
                return Result(" ".join(r.text for r in rs if r.text), " ".join(r.voice for r in rs if r.voice), rs[-1].ok, title="Кілька команд")
            if thinks:
                return Result(talk=True)
            near = self.matcher.suggest(text)
            return Result(f"Не знаю такої команди: «{text.strip(' .!?')}»." + (f" Можливо, «{near[0]}»?" if near else ""),
                          "Не зрозумів. Спробуй ще раз.", ok=False)
        return self.do(hit, text)

    def do(self, hit, text):
        cmd, slots, score = hit
        log.info("%r -> %s %s (%.0f)", text, cmd["id"], slots, score)
        if cmd.get("confirm"):
            self.waiting = (cmd, slots)
            q = cmd.get("question") or f"{cmd['title']}?"
            return Result(actions.fill(q, slots) + " Скажи «так» або «ні».", ask=True, title=cmd["title"])
        return self.execute(cmd, slots)

    def _lessons(self, text):
        """«Коли я кажу Х, роби Y» і «ні, не те» після щойно вивченого."""
        if not self.mind:
            return None
        said = clean(text)
        if self.learned and time.time() - self.learned[0] < 25:
            if re.fullmatch(r"(?:ні |нє |та ні )?(?:не те|не це|не так|неправильно|ні|нє)(?: .{0,20})?", said):
                self.mind.memory.unlearn(self.learned[1]["id"]); self.learned = None
                return Result("Зрозумів, більше так не робитиму.", title="Урок")
        m = re.match(r"(?:запам'ятай |навчись |вивчи )?(?:що )?(?:коли|якщо) я (?:кажу|скажу|говорю|говоритиму) (.+)", said)
        if not m:
            return None
        words = m[1].split()
        for i in range(1, len(words)):
            phrase, rest = " ".join(words[:i]), re.sub(r"^(?:то |тоді |це означає |означає |значить )*(?:ти )?(?:роби |зроби |виконуй |виконай |треба )?", "", " ".join(words[i:]))
            hit = self.matcher.best(rest) if rest else None
            if hit and hit[2] >= 90:
                self.mind.memory.learn(phrase, rest)
                self.ctx.emit("memory", None)
                return Result(f"Вивчив: «{phrase}» означає «{rest}».", title="Урок")
        return Result("Другу частину не зрозумів. Скажи, наприклад: коли я кажу нудно, відкрий ютуб.", ok=False)

    def do_phrase(self, phrase, said):
        """Команда, яку обрала модель. Проходить той самий шлях, що й сказана вголос: небезпечне перепитуємо."""
        hit = self.matcher.best(phrase)
        if not hit:
            log.info("model asked for unknown command %r", phrase)
            return Result("Такого я поки не вмію.", ok=False)
        r = self.do(hit, phrase)
        if r.ok and not r.ask and self.settings["ai_memory"] and can_learn_phrase(said, hit[0]):
            self.learned = (time.time(), self.mind.memory.learn(said, phrase))
            self.ctx.emit("memory", None)
        return r

    def complete(self, text):
        """Чи можна виконувати вже, не чекаючи, чи людина додасть ще щось."""
        if self.waiting:
            return bool(set(clean(text).split()) & (YES | NO))
        hit = self.matcher.complete(text)
        if not hit:
            return False
        for name, value in hit[1].items():
            if name == "програма" and self.ctx.apps.knows(value) or name.split()[0] in NUMERIC:
                continue
            return False                         # пошук, нотатка чи нагадування: людина ще може думати
        return True

    def cancel(self):
        self.waiting = None

    def execute(self, cmd, slots):
        try:
            text, voice = actions.run_command(self.ctx, cmd, slots)
        except (actions.Fail, winapi.NotSupported, LookupError) as e:
            msg = str(e.args[0] if e.args else e)
            return Result(msg.rstrip(".") + ".", ok=False, title=cmd["title"])
        except Exception as e:
            log.exception("command %s", cmd["id"])
            return Result(f"Не вийшло: {e}", "Не вийшло. Подробиці на екрані.", ok=False, title=cmd["title"])
        repeat = any(a.get("type") == "jarvis" and a.get("do") == "repeat" for a in cmd.get("actions", []))
        if voice and not repeat:
            self.last = voice
        return Result(text, voice, title=cmd["title"])
