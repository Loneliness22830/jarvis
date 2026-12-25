"""Збирає все докупи: мікрофон, розпізнавання, команди, голос. Про вікна нічого не знає."""
import logging, queue, threading, time
from . import engine as eng, models, paths, speech, updater
from .apps import Apps
from .brain import Brain, Result
from .scheduler import Scheduler
from .settings import Settings
from .store import CommandStore
from .winapi import Hotkey

log = logging.getLogger("jarvis")


class Assistant:
    """emit(подія, дані) може викликатися з будь-якого потоку."""

    def __init__(self, emit, ui_call=None):
        self.emit, self.ui_call = emit, ui_call
        self.version, built_repo = paths.build_info()
        self.settings = Settings()
        self.built_repo = built_repo
        self.store = CommandStore()
        self.apps = Apps()
        self.vars = {}
        self.brain = Brain(self, self.store, self.settings)
        self.speaker = speech.Speaker()
        self.engine = None
        self.recognizer = None
        self.mic = eng.Microphone(self._audio, lambda msg: self.emit("mic", msg))
        self.hotkey = Hotkey(self.activate)
        self.jobs = queue.Queue()
        self.lock = threading.Lock()
        self.talking = 0
        self.listen_next = False
        self.scheduler = Scheduler(self._reminder)
        self.state = self.base = "loading"
        self.apply_voice()
        threading.Thread(target=self._jobs, daemon=True, name="commands").start()

    # ----- запуск -----
    def start(self):
        self.apps.start()
        threading.Thread(target=self._first_hotkey, daemon=True, name="hotkey-start").start()
        self.load_model()

    def _first_hotkey(self):
        """Одразу після оновлення клавішу ще мить може тримати попередня копія."""
        for _ in range(5):
            combo = self.settings["hotkey"]
            err = self.hotkey.set(combo)
            if not err:
                return
            time.sleep(2)
            if self.settings["hotkey"] != combo:
                return
        self.emit("hotkey_error", err)

    def load_model(self):
        if not models.asr_ready():
            self._state("no_model")
            return
        self._state("loading")
        threading.Thread(target=self._load, daemon=True, name="load").start()

    def _load(self):
        try:
            self.recognizer = speech.Recognizer()
            self.engine = eng.Engine(self.recognizer, speech.Vad(), self._engine_event, self.settings.wake_names, self.brain.complete)
            self.engine.wake_enabled = self.settings["wake"]
            self.engine.start()
            self._state("idle")
            self.apply_mic()
            if self.settings["voice_on"]:
                self.speaker.warm()
        except Exception as e:
            log.exception("load")
            self._state("broken")
            self.emit("error", f"Не вдалося запустити розпізнавання: {e}")

    def voice_installed(self):
        """Після завантаження нових голосів переходимо на них, якщо досі говорив простий."""
        if next((k for v, _, _, k in speech.VOICES if v == self.settings["voice"]), "old") == "old":
            self.update(voice="ostap")
        self.speaker.warm()

    def shutdown(self):
        self.hotkey.clear()
        self.scheduler.stop()
        self.mic.set(False)
        self.speaker.stop()
        if self.engine:
            self.engine.stop()

    # ----- налаштування -----
    def apply_voice(self):
        s, sp = self.settings, self.speaker
        sp.voice, sp.speed, sp.volume, sp.enabled = s["voice"], s["speed"], s["volume"], s["voice_on"]

    def apply_mic(self, force=False):
        need = bool(self.engine) and (self.settings["wake"] or force or self.engine.state in ("listen", "capture"))
        self.mic.set(need, eng.device_index(self.settings["mic"]))

    def update(self, **kw):
        self.settings.put(**kw)
        if self.engine and {"wake", "wake_name"} & kw.keys():
            self.engine.wake_enabled = self.settings["wake"]
            self.engine.wake_names = self.settings.wake_names
        if {"wake", "mic"} & kw.keys():
            self.apply_mic()
            self.emit("settings", kw)
        if "match" in kw:
            self.brain.reload()
        self.apply_voice()
        if "hotkey" in kw:
            return self.hotkey.set(kw["hotkey"])

    @property
    def repo(self):
        return updater.parse_repo(self.settings["repo"]) or self.built_repo

    # ----- слухання -----
    def _audio(self, x):
        if self.engine:
            self.engine.audio(x)

    def activate(self):
        """Гаряча клавіша або кнопка мікрофона."""
        if not self.engine:
            self.emit("not_ready", None)
            return
        with self.lock:
            if self.talking:                     # перебиваємо відповідь і одразу слухаємо
                self.listen_next = True
                self.speaker.stop()
                return
        fresh = self.engine.state not in ("listen", "capture")
        self.apply_mic(force=True)
        if not self.mic.stream:                  # без звуку очікування ніколи б не закінчилось
            self._tone("error")
            self.emit("mic", self.mic.failed or "Мікрофон не відповідає")
            return
        if fresh:
            self._tone("listen")
        self.engine.trigger()

    def _engine_event(self, kind, data):
        if kind == "state":
            self._state(data)
            if data == "idle" and not self.settings["wake"]:
                self.apply_mic()
        elif kind == "prompt":
            self._tone("listen")
        elif kind == "timeout":
            if self.brain.waiting:
                self.brain.cancel()
                self.emit("reply", Result("Не почув відповіді, скасовано.", ok=False))
            self._tone("done")
            self.emit("timeout", None)
        elif kind == "text":
            self.jobs.put(("text", data, True))
        else:
            self.emit(kind, data)

    def _state(self, s):
        self.state = s
        if s in ("loading", "no_model", "broken"):
            self.base = s                        # до чого повертатися, поки слухати ще нічим
        self.emit("state", s)

    def _tone(self, kind):
        if self.settings["sounds"]:
            speech.play_tone(kind, volume=self.settings["volume"])

    # ----- команди -----
    def ask(self, text):
        """Команда, введена з клавіатури."""
        self.jobs.put(("text", text, False))

    def answer(self, yes):
        self.jobs.put(("text", "так" if yes else "ні", False))

    def run(self, cmd, slots=None):
        self.jobs.put(("run", cmd, slots or {}))

    def _jobs(self):
        while True:
            kind, a, b = self.jobs.get()
            try:
                if kind == "run":
                    self.emit("heard", a["title"])
                    r = self.brain.execute(a, b)
                else:
                    self.emit("heard", a)
                    r = self.brain.handle(a)
                self.emit("reply", r)
                if r.voice:
                    self.say(r.voice, listen=r.ask)
                else:
                    self._tone("done" if r.ok else "error")
                    self._finished(r.ask)
            except Exception:
                log.exception("job")
                self._finished(False)

    def say(self, text, listen=False):
        with self.lock:
            self.talking += 1
            self.listen_next = self.listen_next or listen
        if self.engine:
            self.engine.q.put("busy")
        self._state("speaking")
        self.speaker.say(text, self._spoken)

    def _spoken(self):
        with self.lock:
            self.talking -= 1
            if self.talking:
                return
        self._finished(False)

    def _finished(self, listen):
        with self.lock:
            listen, self.listen_next = listen or self.listen_next, False
        if not self.engine:
            self._state(self.base)
            return
        if listen:
            self.apply_mic(force=True)
            listen = bool(self.mic.stream)       # без мікрофона лишаються кнопки «Так» і «Ні»
        if listen:
            self._tone("listen")
        self.engine.release(listen)

    def _reminder(self, item, late):
        timer = item["kind"] == "timer"
        text = f"Час вийшов: {item['text']}." if timer else f"Нагадую: {item['text']}."
        if late:
            text = "Поки мене не було: " + text[0].lower() + text[1:]
        self._tone("alarm")
        self.emit("notify", text)
        threading.Timer(.9, lambda: self.say(text)).start()

    # ----- те, що потрібно діям -----
    def screenshot(self, path):
        return self.ui_call("screenshot", path)

    def clipboard(self):
        return self.ui_call("clipboard", None) or ""

    def control(self, what):
        if what == "repeat":
            return self.brain.last or "Я ще нічого не казав."
        if what in ("pause", "resume"):
            self.update(wake=what == "resume")
            return None
        self.emit("control", what)
