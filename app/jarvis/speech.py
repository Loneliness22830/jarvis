"""Обгортки над моделями: чи хтось говорить, що сказано, як відповісти вголос."""
import collections, contextlib, logging, os, queue, re, threading, time, unicodedata
import numpy as np
from . import models, paths
from .uktext import speakable

log = logging.getLogger("jarvis.speech")
RATE = 16000
WINDOW = 512
# (ключ, номер у моделі, підпис, модель). Нові голоси потребують окремої моделі, прості є завжди
VOICES = [("ostap", 7, "Остап, низький спокійний", "new"), ("bohdan", 6, "Богдан, низький", "new"), ("taras", 9, "Тарас, глибокий", "new"),
          ("maksym", 8, "Максим, середній", "new"), ("danylo", 5, "Данило, жвавий", "new"),
          ("solomiia", 4, "Соломія, рівний", "new"), ("daryna", 2, "Дарина, м'який", "new"), ("oksana", 0, "Оксана, теплий", "new"),
          ("lesia", 1, "Леся, дзвінкий", "new"), ("zlata", 3, "Злата, високий", "new"),
          ("mykyta", 1, "Микита, простий", "old"), ("lada", 0, "Лада, простий", "old"), ("tetiana", 2, "Тетяна, простий", "old")]
FEMALE = {"solomiia", "daryna", "oksana", "lesia", "zlata", "lada", "tetiana"}


class _Output:
    """Лічильник відкритих потоків відтворення: поки вони є, аудіосистему не можна перезапускати."""
    def __init__(self):
        self.lock, self.active = threading.RLock(), 0

    @contextlib.contextmanager
    def open(self, rate, device):
        import sounddevice as sd
        with self.lock:
            st = sd.OutputStream(samplerate=rate, channels=1, dtype="float32", device=device)
            self.active += 1
        try:
            st.start()
            yield st
        finally:
            with self.lock:
                self.active -= 1
                try:
                    st.close()
                except Exception:
                    pass


OUTPUT = _Output()


def threads():
    return max(1, min(4, (os.cpu_count() or 2) // 2))


class Recognizer:
    def __init__(self):
        import sherpa_onnx
        f = models.asr_files()
        self.r = sherpa_onnx.OfflineRecognizer.from_transducer(
            encoder=str(f["encoder"]), decoder=str(f["decoder"]), joiner=str(f["joiner"]), tokens=str(f["tokens"]),
            num_threads=threads(), model_type="nemo_transducer", provider=self._low_memory())
        self.lock, self.ms = threading.Lock(), 0

    @staticmethod
    def _low_memory():
        """Ваги читаються просто з файлу, а не копіюються: замість ~1,3 ГБ пам'яті потрібно ~400 МБ."""
        cfg = models.asr_dir() / "low_memory.config"
        try:
            cfg.write_text("SessionConfig.session.disable_prepacking=1\n")
            return f"cpu:{cfg}" if "," not in str(cfg) else "cpu"
        except OSError:
            return "cpu"

    def text(self, samples):
        """Невелика тиша по краях помітно допомагає на коротких словах, а тихий мікрофон підсилюємо."""
        peak = float(np.max(np.abs(samples))) if len(samples) else 0
        if 0.002 < peak < .5:
            samples = samples * min(20, .5 / peak)
        pad = np.zeros(int(RATE * .25), np.float32)
        with self.lock:
            t = time.perf_counter()
            s = self.r.create_stream()
            s.accept_waveform(RATE, np.concatenate([pad, samples, pad]))
            self.r.decode_stream(s)
            self.ms = round((time.perf_counter() - t) * 1000)
            return s.result.text.replace("<unk>", " ").strip()


class Vad:
    def __init__(self):
        import sherpa_onnx
        c = sherpa_onnx.VadModelConfig()
        c.silero_vad.model = str(paths.BUNDLED_MODELS / "vad.onnx")
        c.silero_vad.threshold = .5
        c.silero_vad.min_silence_duration = .1
        c.silero_vad.min_speech_duration = .1
        c.silero_vad.window_size = WINDOW
        c.sample_rate = RATE
        self.v = sherpa_onnx.VoiceActivityDetector(c, buffer_size_in_seconds=60)

    def speech(self, window):
        self.v.accept_waveform(window)
        while not self.v.empty():
            self.v.pop()
        return self.v.is_speech_detected()

    def reset(self):
        self.v.reset()


class Speaker:
    """Озвучує речення по черзі: перше вже звучить, поки готується друге."""

    def __init__(self, on_state=lambda speaking: None):
        self.q = queue.Queue()
        self.on_state = on_state
        self.stop_flag = threading.Event()
        self.voice, self.speed, self.volume, self.enabled = "ostap", 1.0, 1.0, True
        self.device = None
        self.tts, self.lock, self.cache = {}, threading.Lock(), collections.OrderedDict()
        threading.Thread(target=self._loop, daemon=True, name="speaker").start()

    def _pick(self):
        """-> (номер, модель). Поки новий голос не завантажено, говорить простий тієї ж статі."""
        sid, kind = next(((s, k) for v, s, _, k in VOICES if v == self.voice), (7, "new"))
        if kind == "new" and not models.voice_ready():
            return (0 if self.voice in FEMALE else 1), "old"
        return sid, kind

    def _load(self, kind):
        if kind not in self.tts:
            import sherpa_onnx as s
            if kind == "new":
                f = {k: str(v) for k, v in models.voice_files().items()}
                cfg = s.OfflineTtsModelConfig(supertonic=s.OfflineTtsSupertonicModelConfig(**f), num_threads=threads())
            else:
                d = paths.BUNDLED_MODELS / "voice"
                cfg = s.OfflineTtsModelConfig(vits=s.OfflineTtsVitsModelConfig(model=str(d / "voice.onnx"), tokens=str(d / "tokens.txt")), num_threads=threads())
            self.tts = {kind: s.OfflineTts(s.OfflineTtsConfig(model=cfg))}      # тримаємо в пам'яті лише одну модель
        return self.tts[kind]

    def warm(self):
        """Готує голос заздалегідь, щоб перша відповідь не чекала на завантаження моделі."""
        def go():
            try:
                self.synth("Готово.")
            except Exception:
                log.exception("warm")
        threading.Thread(target=go, daemon=True, name="voice-warm").start()

    def synth(self, text):
        import sherpa_onnx as s
        with self.lock:
            sid, kind = self._pick()
            key = (kind, sid, round(float(self.speed), 2), text)
            if key in self.cache:
                self.cache.move_to_end(key)
                return self.cache[key]
            if not any(ch.isalpha() for ch in text):
                return np.zeros(0, np.float32), 22050
            tts = self._load(kind)
            c = s.GenerationConfig()
            c.sid, c.speed = sid, float(self.speed)
            if kind == "new":
                c.num_steps, c.extra = 5, {"lang": "uk"}
            else:
                c.phoneme_codepoints = [[ord(ch) for ch in unicodedata.normalize("NFD", text.lower()) if ch in _CHARS]]
            a = tts.generate(text, c)
            x = np.asarray(a.samples, dtype=np.float32)
            if kind == "new" and len(x):
                x = x * min(3.0, .62 / max(.05, float(np.abs(x).max())))         # голоси записані з різною гучністю
            self.cache[key] = (x, a.sample_rate)                                  # короткі відповіді повторюються часто
            while len(self.cache) > 60:
                self.cache.popitem(last=False)
            return self.cache[key]

    def say(self, text, done=None):
        """done() викликається завжди, навіть якщо голос вимкнено чи стався збій."""
        self.stop_flag.clear()
        self.q.put((text, done))

    def stop(self):
        self.stop_flag.set()

    def _loop(self):
        while True:
            text, done = self.q.get()
            try:
                if self.enabled and text and not self.stop_flag.is_set():
                    self.on_state(True)
                    parts = [text] if isinstance(text, str) else text      # відповідь моделі надходить реченнями
                    self._play(s for part in parts for s in sentences(speakable(part)))
            except Exception:
                log.exception("tts")
            finally:
                self.on_state(False)
                if done:
                    done()

    def _play(self, parts):
        ready = queue.Queue(maxsize=2)

        def produce():
            try:
                for p in parts:
                    if self.stop_flag.is_set():
                        break
                    ready.put(self.synth(p))
            except Exception:
                log.exception("synth")
            finally:
                ready.put(None)
        threading.Thread(target=produce, daemon=True).start()
        first = ready.get()
        while first is not None and not len(first[0]):
            first = ready.get()
        if first is None:
            return
        with OUTPUT.open(first[1], self.device) as stream:
            item = first
            while item is not None:
                x, rate = item
                if len(x) and rate == first[1] and not self.stop_flag.is_set():
                    x = np.concatenate([np.clip(x * self.volume, -1, 1), np.zeros(int(rate * .18), np.float32)])
                    step = int(rate * .06)
                    for i in range(0, len(x), step):
                        if self.stop_flag.is_set():
                            stream.abort()
                            break
                        stream.write(x[i:i + step].reshape(-1, 1))
                item = ready.get()
            if not self.stop_flag.is_set():
                stream.stop()                    # дочекатися, поки дограє


_CHARS = set(" !',-.:;?абвгґдеєжзиіїйклмнопрстуфхцчшщьюя\u0301\u0306\u0308—")


def sentences(text):
    out = []
    for s in re.split(r"(?<=[.!?])\s+", text):
        while len(s) > 220:                      # дуже довге речення модель починає ковтати
            cut = max(s.rfind(",", 60, 220), s.rfind(" ", 60, 220))
            out.append(s[:cut + 1].strip())
            s = s[cut + 1:]
        if s.strip():
            out.append(s.strip())
    return out


def tone(kind):
    """Короткі сигнали: почав слухати, завершив, помилка, таймер."""
    rate = 22050
    notes = {"listen": [(660, .07), (990, .10)], "done": [(880, .06), (660, .08)], "error": [(330, .10), (262, .14)],
             "alarm": [(880, .14), (0, .06), (880, .14), (0, .06), (1175, .3)]}[kind]
    out = []
    for f, d in notes:
        t = np.arange(int(rate * d)) / rate
        env = np.minimum(1, np.minimum(t / .008, (d - t) / (d * .6)))
        out.append((np.sin(2 * np.pi * f * t) * .75 + np.sin(4 * np.pi * f * t) * .12) * env * .22 if f else np.zeros(len(t)))
    return np.concatenate(out).astype(np.float32), rate


def play_tone(kind, device=None, volume=1.0):
    def go():
        try:
            x, rate = tone(kind)
            with OUTPUT.open(rate, device) as st:
                st.write((x * volume).reshape(-1, 1))
                st.stop()
        except Exception as e:
            log.warning("tone: %s", e)
    threading.Thread(target=go, daemon=True).start()
