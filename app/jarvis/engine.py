"""Слухає мікрофон і вирішує, коли почалася й закінчилася команда.

idle     чекає на ім'я. Перевіряє лише початок кожної фрази, решту одразу забуває
listen   ім'я або клавіша вже були, чекає на саму команду
capture  команда звучить, чекає на паузу
busy     команда виконується або Jarvis говорить, мікрофон ігнорується
"""
import collections, logging, queue, threading, time
import numpy as np
from .matcher import find_wake
from .speech import OUTPUT, RATE, WINDOW

log = logging.getLogger("jarvis.engine")
WAKE_CHECK = 2.2          # с: скільки слухати початок фрази, перш ніж перевірити ім'я
QUICK = .42                # с тиші, після яких перевіряємо, чи команду вже сказано повністю
WAKE_GAP = .32            # с тиші, після яких коротку фразу перевіряємо одразу
MAX_COMMAND = 20.0


class Engine:
    def __init__(self, recognizer, vad, emit, wake_names=("джарвіс",), complete=lambda text: False):
        self.rec, self.vad, self.emit = recognizer, vad, emit
        self.wake_names = list(wake_names)
        self.complete = complete                 # чи можна не чекати на повну паузу
        self.wake_enabled = True
        self.end_silence = .8
        self.listen_timeout = 7.0
        self.q = queue.Queue()
        self.state = "idle"
        self.pre = collections.deque(maxlen=int(.45 * RATE / WINDOW))
        self.rest = np.zeros(0, np.float32)
        self._reset()
        self.alive = False

    # ----- потік -----
    def start(self):
        self.alive = True
        threading.Thread(target=self._loop, daemon=True, name="engine").start()

    def stop(self):
        self.alive = False
        self.q.put(None)

    def _loop(self):
        while self.alive:
            item = self.q.get()
            if item is None:
                continue
            try:
                if isinstance(item, str):
                    self._control(item)
                else:
                    self.feed(item)
            except Exception:
                log.exception("engine")
                self._go("idle")

    # ----- ззовні -----
    def audio(self, samples):
        if self.q.qsize() < 1500:
            self.q.put(samples)

    def trigger(self):
        """Гаряча клавіша або кнопка: почати слухати, а якщо вже слухаємо, то завершити фразу."""
        self.q.put("trigger")

    def release(self, listen=False):
        """Відповідь пролунала, можна знову слухати."""
        self.q.put("listen" if listen else "idle")

    def cancel(self):
        self.q.put("cancel")

    def _control(self, c):
        if c == "trigger" and self.state == "capture" and self.voiced > .25:
            self._finish()
        elif c in ("trigger", "listen"):
            self._drain()
            self._go("listen")
        elif c == "idle":
            self._drain()
            self._go("idle")
        elif c == "busy":
            self._go("busy")
        elif c == "cancel" and self.state in ("listen", "capture"):
            self._go("idle")

    def _drain(self):
        """Викидає звук, що назбирався, поки говорив сам Jarvis."""
        keep = []
        while True:
            try:
                x = self.q.get_nowait()
            except queue.Empty:
                break
            if isinstance(x, str):
                keep.append(x)
        for x in keep:
            self.q.put(x)
        self.rest = np.zeros(0, np.float32)

    # ----- стани -----
    def _reset(self):
        self.buf, self.length, self.silence, self.voiced = [], 0.0, 0.0, 0.0
        self.collecting = self.skip = self.woken = False
        self.waited, self.peek = 0.0, None

    def _go(self, state, keep=False):
        if not keep:
            self._reset()
            self.pre.clear()
            self.vad.reset()
        if state != self.state:
            self.state = state
            self.emit("state", state)

    def feed(self, samples):
        """Приймає звук будь-якими шматками, 16 кГц float32."""
        self.rest = np.concatenate([self.rest, samples])
        while len(self.rest) >= WINDOW:
            w, self.rest = self.rest[:WINDOW], self.rest[WINDOW:]
            self._window(w)

    def _window(self, w):
        if self.state == "busy" or (self.state == "idle" and not self.wake_enabled):
            return
        dt = WINDOW / RATE
        speech = self.vad.speech(w)
        self.emit("level", float(min(1, np.sqrt(np.mean(w * w)) * 9)))
        if not self.collecting:
            self.pre.append(w)
            if speech:
                self.collecting = True
                self.buf = list(self.pre)
                self.length = len(self.buf) * dt
                self.voiced = dt
                self.silence = 0
                if self.state == "listen":
                    self.state = "capture"
                    self.emit("state", "capture")
            elif self.state == "listen":
                self.waited += dt
                if self.waited > self.listen_timeout:
                    self.emit("timeout", None)
                    self._go("idle")
            return
        self.silence = 0 if speech else self.silence + dt
        if speech:
            self.voiced += dt
            self.peek = None                     # людина продовжила: попереднє розпізнавання вже неповне
        if not self.skip:
            self.buf.append(w)
            self.length += dt
        if self.state == "idle":
            if self.skip:
                if self.silence > .5:
                    self._go("idle")
            elif self.silence >= WAKE_GAP or self.length >= WAKE_CHECK:
                self._check_wake()
        elif self.state == "capture":
            if self.silence >= self.end_silence or self.length >= MAX_COMMAND:
                self._finish()
            elif self.silence >= QUICK and self.peek is None and self.voiced > .25:
                self.peek = self._hear()
                if self.peek[1] and self.complete(self.peek[1]):
                    self._finish()

    def _check_wake(self):
        if self.voiced < .2:
            return self._go("idle")
        text = self.rec.text(np.concatenate(self.buf))
        found, rest = find_wake(text, self.wake_names)
        if not found:
            if self.silence >= WAKE_GAP:
                self._go("idle")
            else:
                self.skip, self.buf = True, []
            return
        log.info("wake: %r", text)
        self.emit("wake", rest)
        if not rest and self.silence >= WAKE_GAP:    # сказано лише ім'я: одразу запрошуємо говорити
            self.emit("prompt", None)
            return self._go("listen")
        self.woken = True
        self.state = "capture"
        self.emit("state", "capture")

    def _hear(self):
        """-> (чи було ім'я, сказане після нього)"""
        text = self.rec.text(np.concatenate(self.buf)) if self.buf else ""
        found, rest = find_wake(text, self.wake_names)
        if not found and self.woken:             # ім'я вже чули, але повне розпізнавання записало його інакше
            found, rest = find_wake(text, self.wake_names, 45)
        return found, rest if found else text

    def _finish(self):
        found, text = self.peek or self._hear()  # якщо після перевірки було тихо, вдруге не рахуємо
        self._go("busy")
        if not text:
            # було лише ім'я: чекаємо на команду. Після клавіші тиша означає, що нічого не сказано
            if found:
                self.emit("prompt", None)
                self._go("listen")
            else:
                self.emit("timeout", None)
                self._go("idle")
            return
        self.emit("text", text)


class Microphone:
    """Тримає мікрофон відкритим лише тоді, коли це потрібно, і перепідключається, якщо його висмикнули."""

    def __init__(self, sink, on_error):
        self.sink, self.on_error = sink, on_error
        self.stream, self.device, self.last, self.rate = None, None, 0, RATE
        self.wanted = False
        self.lock = threading.RLock()
        self.failed = ""
        threading.Thread(target=self._watch, daemon=True, name="mic-watch").start()

    def set(self, on, device=None):
        with self.lock:
            changed = device != self.device
            self.wanted, self.device = on, device
            if self.stream and (not on or changed):
                self._close()
            if on and not self.stream:
                self._open()

    def _open(self):
        import sounddevice as sd
        try:
            info = sd.query_devices(self.device, "input")
        except Exception:
            info = None
        err = None
        for rate in (RATE, int(info["default_samplerate"]) if info else 48000):
            try:
                self.rate = rate
                self.stream = sd.InputStream(samplerate=rate, channels=1, dtype="float32", device=self.device,
                                             blocksize=int(rate * .032), callback=self._cb)
                self.stream.start()
                self.last = time.time()
                if self.failed:
                    self.failed = ""
                    self.on_error("")
                return
            except Exception as e:
                err = e
                self._close()
        msg = "Мікрофон не знайдено або Windows не дала до нього доступу"
        if self.failed != msg:
            log.warning("mic: %s", err)
            self.failed = msg
            self.on_error(msg)

    def _close(self):
        s, self.stream = self.stream, None
        if s:
            try:
                s.abort(); s.close()
            except Exception:
                pass

    def _cb(self, data, frames, t, status):
        self.last = time.time()
        x = data[:, 0].copy()
        if self.rate != RATE:
            k = self.rate / RATE
            if k == int(k):
                k = int(k)
                x = x[:len(x) // k * k].reshape(-1, k).mean(1)
            else:
                n = int(len(x) / k)
                x = np.interp(np.arange(n) * k, np.arange(len(x)), x)
        self.sink(x.astype(np.float32))

    def _watch(self):
        while True:
            time.sleep(3)
            with self.lock:
                if self.wanted and (not self.stream or time.time() - self.last > 4):
                    self._close()
                    refresh_devices()
                    self._open()


def refresh_devices():
    """Змушує PortAudio побачити щойно підключений пристрій. Лише коли нічого не відтворюється."""
    with OUTPUT.lock:
        if OUTPUT.active == 0:
            try:
                import sounddevice as sd
                sd._terminate(); sd._initialize()
            except Exception:
                pass


def input_devices():
    """Мікрофони без повторів: кожен видно під кількома драйверами, лишаємо основний."""
    import sounddevice as sd
    try:
        api = sd.query_hostapis()[0]
        return [sd.query_devices(i)["name"] for i in api["devices"] if sd.query_devices(i)["max_input_channels"] > 0]
    except Exception:
        return []


def device_index(name, kind="input"):
    if not name:
        return None
    import sounddevice as sd
    try:
        for i in sd.query_hostapis()[0]["devices"]:
            d = sd.query_devices(i)
            if d["name"] == name and d[f"max_{kind}_channels"] > 0:
                return i
    except Exception:
        pass
    return None
