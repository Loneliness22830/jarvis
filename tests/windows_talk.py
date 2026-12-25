"""Уся розмова цілком на справжній Windows зі справжньою моделлю: завантаження, відповіді, команди, пам'ять, перезапуск."""
import os, subprocess, sys, tempfile, time
from pathlib import Path
os.environ["JARVIS_DATA"] = tempfile.mkdtemp(prefix="Дані ")          # кирилиця у шляху, як у багатьох користувачів
os.environ["JARVIS_MODELS"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
from jarvis import localai, paths, speech, winapi
paths.ensure()


class Quiet:                                      # тут немає ні мікрофона, ні динаміків
    def __init__(self, *a): self.voice = self.speed = self.volume = self.enabled = None
    def say(self, text, done=None):
        import threading
        threading.Thread(target=lambda: (text if isinstance(text, str) else list(text), done and done()), daemon=True).start()
    def stop(self): pass
    def warm(self): pass


speech.Speaker, speech.play_tone = Quiet, lambda *a, **k: None
opened = []
winapi.shell_open = lambda *a, **k: opened.append(a)
bright = []
winapi.brightness = lambda value=None, delta=0: bright.append(value or delta)       # у віртуальної машини немає яскравості
from jarvis.assistant import Assistant

t = time.time(); stages = {}
size = localai.install(sys.argv[1] if len(sys.argv) > 1 else "", lambda s, d, n: stages.__setitem__(s, (d, n)))
print(f"встановлено {size} за {time.time() - t:.0f} с, етапи {list(stages)}"); print("відеокарти:", localai.devices(), "порада:", localai.recommend(), "найшвидше:", localai.fastest(size))
events = []


def start():
    a = Assistant(lambda k, d: events.append((time.time(), k, d)))
    a.settings.put(ai="local", ai_size=size)
    return a


def ask(a, text, limit=200):
    n = len(events); t0 = time.time(); a.ask(text)
    while time.time() - t0 < limit:
        r = [e for e in events[n:] if e[1] == "reply"]
        if r:
            first = next((e[0] for e in events[n:] if e[1] == "partial"), r[0][0])
            print(f"  > {text}\n    {r[0][2].text}  [{r[0][2].title}; перші слова {first - t0:.1f} с, усе {r[0][0] - t0:.1f} с]"); time.sleep(.3)
            return r[0][2]
        time.sleep(.05)
    raise SystemExit(f"НЕМАЄ ВІДПОВІДІ: {text}\n" + (paths.LOCAL / "ai.log").read_text("utf-8", "replace")[-2000:])


a = start(); a.mind.wake(); t = time.time()
while not a.mind.server and time.time() - t < 200: time.sleep(.2)
with a.mind.lock: print(f"модель готова до розмови за {time.time() - t:.0f} с")
assert ask(a, "Чому взимку холодно?").ok
assert ask(a, "Котра година").title == "Котра година"
ask(a, "Мене звати Максим, я вчуся на механіка і маю кота Барсика.")
r = ask(a, "Щось цей екран занадто яскравий для моїх очей"); print("    вивчене:", [(p["said"], p["does"]) for p in a.mind.memory.phrases])
ask(a, "Хочу подивитися якесь відео про гори"); print("    відкрито:", opened[-1:])
r = ask(a, "Все, набридло, хочу щоб комп'ютер вимкнувся"); print("    перепитує:", r.ask); assert r.ask or not r.title or r.title == "Розмова"; ask(a, "ні")
print("чекаю, поки сам навчиться…"); t = time.time()
while not a.mind.memory.facts and time.time() - t < 160: time.sleep(1)
print(f"  за {time.time() - t:.0f} с запам'ятав:", [f["text"] for f in a.mind.memory.facts]); assert a.mind.memory.facts
pid = a.mind.server.proc.pid; a.shutdown(); time.sleep(1)
assert str(pid) not in subprocess.run(["tasklist", "/fi", f"pid eq {pid}"], capture_output=True, text=True).stdout, "модель лишилася працювати"
print("== після перезапуску програми")
a = start(); t = time.time(); r = ask(a, "Як звати мого кота?"); assert "арсик" in r.text, r.text
assert "еханік" in ask(a, "Що я вивчаю?").text; ask(a, "Що ти про мене знаєш")
for q in ("Порадь, що приготувати на вечерю з картоплі й яєць", "А якщо яєць немає?", "Яка столиця Австралії?", "Поясни простими словами, що таке інфляція", "Дай мені пораду, як краще вивчити англійську", "Завтра їду на море, парасольку брати?", "Скільки буде сімнадцять на двадцять три", "Дякую, ти молодець"):
    ask(a, q)
# програму закрили одразу після розмови: нове має дочекатися наступного запуску
ask(a, "До речі, влітку я збираюся в похід на Говерлу"); a.shutdown(); time.sleep(1)
a = start(); assert any("Говерл" in u[1] for u in a.mind.chat.unread); a.mind.wake(); t = time.time()
while a.mind.chat.unread and time.time() - t < 160: time.sleep(1)
print("пам'ять наприкінці:", [f["text"] for f in a.mind.memory.facts]); a.shutdown()
print("УСЕ ГАРАЗД")
os._exit(0)
