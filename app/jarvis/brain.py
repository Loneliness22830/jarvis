"""Отримує текст, знаходить команду, перепитує небезпечне, виконує, повертає відповідь."""
import logging, re
from . import actions, winapi
from .matcher import NUMERIC, Matcher, split_chain
from .uktext import clean

log = logging.getLogger("jarvis.brain")
YES = {"так", "ага", "угу", "підтверджую", "звісно", "звичайно", "да", "авжеж", "виконуй", "погоджуюсь", "точно", "роби"}
NO = {"ні", "нє", "не", "скасуй", "відміна", "стоп", "неа", "зупинись", "відбій"}


class Result:
    def __init__(self, text="", voice=None, ok=True, ask=False, title=""):
        self.text, self.voice, self.ok, self.ask, self.title = text, text if voice is None else voice, ok, ask, title


class Brain:
    def __init__(self, ctx, store, settings):
        self.ctx, self.store, self.settings = ctx, store, settings
        self.matcher = Matcher()
        self.waiting = None
        self.last = ""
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
        hit = self.matcher.best(text)
        if not hit:
            chain = [self.matcher.best(p) for p in split_chain(text)]
            if chain and all(chain) and not any(c[0].get("confirm") for c in chain):
                rs = []
                for c in chain:
                    rs.append(self.execute(c[0], c[1]))
                    if not rs[-1].ok:
                        break
                return Result(" ".join(r.text for r in rs if r.text), " ".join(r.voice for r in rs if r.voice), rs[-1].ok, title="Кілька команд")
            near = self.matcher.suggest(text)
            return Result(f"Не знаю такої команди: «{text.strip(' .!?')}»." + (f" Можливо, «{near[0]}»?" if near else ""),
                          "Не зрозумів. Спробуй ще раз.", ok=False)
        cmd, slots, score = hit
        log.info("%r -> %s %s (%.0f)", text, cmd["id"], slots, score)
        if cmd.get("confirm"):
            self.waiting = (cmd, slots)
            q = cmd.get("question") or f"{cmd['title']}?"
            return Result(actions.fill(q, slots) + " Скажи «так» або «ні».", ask=True, title=cmd["title"])
        return self.execute(cmd, slots)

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
