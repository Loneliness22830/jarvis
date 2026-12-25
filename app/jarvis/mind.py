"""Мислення Джарвіса: який мозок увімкнено, коли його запустити, коли вчитися, коли звільнити пам'ять."""
import logging, threading, time
from . import llm, localai, paths, winapi
from .chat import Chat
from .memory import Memory

log = logging.getLogger("jarvis.mind")


class Keys:
    """Ключі сервісів. На диску лежать зашифрованими Windows, прочитати їх може лише твій обліковий запис."""

    def __init__(self, path=None):
        self.path = path or paths.ROAMING / "keys.json"

    def get(self, kind):
        raw = paths.read_json(self.path, {}).get(kind, "")
        if not raw:
            return ""
        try:
            return raw[6:] if raw.startswith("plain:") else winapi.unprotect(raw)
        except (OSError, ValueError, winapi.NotSupported):
            return ""

    def put(self, kind, key):
        data = paths.read_json(self.path, {})
        if key:
            data[kind] = winapi.protect(key) if winapi.WINDOWS else "plain:" + key
        else:
            data.pop(kind, None)
        paths.write_json(self.path, data)


class Mind:
    def __init__(self, settings, store, emit, idle=lambda: True):
        self.settings, self.emit, self.idle = settings, emit, idle
        self.memory, self.keys = Memory(), Keys()
        self.chat = Chat(self.memory, settings, store.all, self.config)
        self.server, self.used, self.lock = None, 0.0, threading.RLock()
        self.studying, self.alive, self.quiet_until = False, True, 0.0
        threading.Thread(target=self._loop, daemon=True, name="mind").start()

    # ----- стан -----
    @property
    def kind(self):
        return self.settings["ai"]

    def ready(self):
        """Чи можна вже розмовляти."""
        if self.kind == "local":
            return bool(self.size())
        if self.kind in llm.SERVICES:
            return bool(self.keys.get(self.kind) or self.kind == "other") and bool(self.cloud()["model"] and self.cloud()["base"])
        return False

    def size(self):
        s = self.settings["ai_size"]
        return s if localai.installed(s) else localai.any_installed()

    def cloud(self):
        s = llm.SERVICES[self.kind]
        return {"kind": "claude" if self.kind == "claude" else "openai", "base": (self.settings["ai_base"] if self.kind == "other" else s["base"]).rstrip("/"),
                "key": self.keys.get(self.kind), "model": self.settings["ai_model"].get(self.kind) or s["model"]}

    def config(self):
        self.used = time.time()
        if self.kind != "local":
            return self.cloud()
        with self.lock:
            if not (self.server and self.server.alive()):
                self._start()
            return self.server.config

    def _start(self):
        size = self.size()
        if not size:
            raise llm.LLMError("Модель для розмови ще не завантажено")
        dev = self.settings["ai_device"]
        for d in dict.fromkeys((dev, "cpu")):
            s = localai.Server(localai.exe(), localai.model_path(size), d)
            try:
                s.start()
            except llm.LLMError as e:
                log.warning("start %s: %s", d, e)
                s.stop()
                continue
            if d != dev:                         # відеокарта не впоралася: більше не пробуємо
                self.settings.put(ai_device=d)
            self.server = s
            try:
                log.info("prompt: %s", s.prepare(self.chat.base()))
            except (OSError, ValueError) as e:
                log.warning("prepare: %s", e)
            return
        raise llm.LLMError("Не вдалося запустити модель. Можливо, замало пам'яті")

    def wake(self):
        """Людина щойно озвалася: готуємося заздалегідь, а навчання відкладаємо."""
        self.interrupt_study()
        self.quiet_until = time.time() + 20
        if self.kind == "local" and self.size() and not (self.server and self.server.alive()):
            threading.Thread(target=self._warm, daemon=True, name="mind-warm").start()

    def _warm(self):
        try:
            self.config()
        except llm.LLMError as e:
            log.warning("warm: %s", e)

    def interrupt_study(self):
        if self.studying:
            self.chat.stop.set()
            llm.abort()

    def hush(self):
        """Обірвати відповідь на півслові."""
        self.chat.stop.set()
        llm.abort()

    def restart(self):
        """Після зміни моделі, характеру чи команд."""
        self.chat.reset()
        with self.lock:
            if self.server:
                self.server.stop()
                self.server = None

    def close(self):
        self.alive = False
        self.hush()
        with self.lock:
            if self.server:
                self.server.stop()
                self.server = None

    # ----- у вільний час -----
    def _loop(self):
        while self.alive:
            time.sleep(3)
            try:
                if self.ready() and (self.kind != "local" or self.server) and self.idle() and time.time() > self.quiet_until and self.chat.due():
                    self.learn_now()
                with self.lock:
                    if self.server and time.time() - self.used > localai.IDLE and not (self.chat.unread and self.chat.due()):
                        self.server.stop(); self.server = None
            except llm.LLMError as e:
                log.info("study: %s", e)
                self.quiet_until = time.time() + 300
            except Exception:
                log.exception("mind")
                self.quiet_until = time.time() + 300

    def forget(self, talks_only=False):
        self.interrupt_study()
        if talks_only:
            self.memory.forget_talks()
        else:
            self.memory.forget_everything()
        self.chat.unread = []                    # саме новий список: навчання, що вже триває, побачить підміну
        self.chat.reset()

    def learn_now(self):
        self.studying = True
        try:
            new = self.chat.study()
        finally:
            self.studying = False
        if new:
            self.emit("learned", new)
        return new
