"""Випробування моделей для розмови: якість української, запуск команд, нотатки, швидкість, пам'ять.

    python tests/bench_ai.py <репозиторій Hugging Face> [частина назви файлу]

Завантажує кілька гігабайтів, тому запускається на GitHub, а не у звичайних тестах.
"""
import json, os, platform, subprocess, sys, tempfile, time, urllib.request, zipfile
from pathlib import Path
os.environ.setdefault("JARVIS_DATA", tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
from jarvis import chat, llm, localai, paths
from jarvis.memory import Memory
from jarvis.settings import Settings
from jarvis.store import CommandStore

paths.ensure()
work = Path(os.environ.get("RUNNER_TEMP", tempfile.gettempdir())) / "bench"
work.mkdir(exist_ok=True)


def get(url, dest):
    t = time.time()
    urllib.request.urlretrieve(url, dest)
    print(f"завантажено {dest.name}: {dest.stat().st_size / 1e9:.2f} ГБ за {time.time() - t:.0f} с")


repo, want = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else "").lower()
info = json.load(urllib.request.urlopen(f"https://huggingface.co/api/models/{repo}?blobs=true"))
files = [f for f in info["siblings"] if f["rfilename"].endswith(".gguf") and "mmproj" not in f["rfilename"].lower() and want in f["rfilename"].lower()]
print("РЕПОЗИТОРІЙ", repo, "sha", info["sha"], "ліцензія", [t for t in info.get("tags", []) if t.startswith("license")], "gated", info.get("gated"))
for f in info["siblings"]:
    if f["rfilename"].endswith(".gguf"):
        print("  файл", f["rfilename"], f.get("size"), (f.get("lfs") or {}).get("sha256"))
f = files[0]
model = work / Path(f["rfilename"]).name
get(f"https://huggingface.co/{repo}/resolve/{info['sha']}/{f['rfilename']}", model)
win = platform.system() == "Windows"
z = work / "llama.zip"
get(localai.ENGINE["url"], z)
import hashlib
print("ENGINE sha256", hashlib.sha256(z.read_bytes()).hexdigest())
eng = work / "llama"; zipfile.ZipFile(z).extractall(eng)
exe = next(eng.rglob("llama-server.exe"))
t = time.time()
try:
    srv = localai.Server(exe, model).start()
except llm.LLMError as e:
    print("НЕ ЗАПУСТИЛОСЬ", e); print((paths.LOCAL / "ai.log").read_text("utf-8", "replace")[-3000:]); sys.exit(1)
print(f"запуск {time.time() - t:.1f} с")

s = Settings(); mem = Memory(); store = CommandStore()
c = chat.Chat(mem, s, store.all, lambda: srv.config)


t = time.time(); print("підготовка підказки:", srv.prepare(c.base()), f"{time.time() - t:.1f} с, знаків {len(c.base())}")
srv.stop(); t = time.time(); srv.start(); t1 = time.time(); print("після перезапуску:", srv.prepare(c.base()), f"запуск {t1 - t:.1f} с, відновлення {time.time() - t1:.1f} с, файл {sum(f.stat().st_size for f in srv.saved().iterdir()) / 1e6:.0f} МБ")
print("пристрої:", subprocess.run([str(exe), "--list-devices"], capture_output=True, text=True).stdout.strip()[-400:])


def say(text):
    t0 = time.time(); first = None; out = []
    for kind, part in c.reply(text):
        first = first or time.time() - t0
        out.append(f"<{part}>" if kind == "do" else part)
    dt = time.time() - t0; r = " ".join(out)
    print(f"  > {text}\n    {r}\n    [перше речення {first or 0:.1f} с, усе {dt:.1f} с, {len(r) / max(.1, dt):.0f} знаків/с]")
    return r


print("\n== БАЛАЧКА")
for q in ("Привіт, як справи?", "Чому небо синє?", "Розкажи анекдот про програміста.", "Мене звати Максим, я вчуся на механіка і маю кота Барсика.", "Що мені приготувати на вечерю, якщо є картопля, яйця і сир?",
          "Поясни, що таке інфляція, простими словами.", "Хто написав Кобзар і коли?", "Скільки буде сімнадцять помножити на двадцять три?", "Яка столиця Австралії?", "Порадь фільм на вечір.", "Мені сьогодні сумно.", "Дай пораду, як краще вчитися перед іспитом.", "Коли Україна стала незалежною?", "Напиши коротке привітання з Різдвом для бабусі.", "Навіщо в машині турбіна?",
          "Як звати мого кота?", "Який сьогодні день?", "Хто зараз президент Франції?"):
    say(q)
print("\n== КОМАНДИ")
c.reset()
ok = 0
CMDS = {"нудно, вруби якусь музику на ютубі": "youtube_search", "зроби так щоб мене не було чути ой тобто щоб комп не грав звук": "mute", "мені треба зосередитись, засічи двадцять п'ять хвилин": "timer",
        "щось екран занадто яскравий": "darker", "хочу подивитись як доїхати до вокзалу": ("route", "map_search"), "глянь чи буде завтра дощ": "weather_tomorrow", "відкрий щось де можна порахувати": ("open_any", "google"),
        "не дай мені забути о сьомій вечора подзвонити мамі": "remind", "я йду спати вимкни все": None, "прибери всі ці вікна з очей": "minimize_all", "скільки гривень за сто доларів": ("convert", "currency"), "збережи десь що код від під'їзду сорок п'ять": "note"}
from jarvis.matcher import Matcher
M = Matcher(store.all())
for q, want_id in CMDS.items():
    c.reset()
    r = say(q); cmd = r[1:r.index(">")] if r.startswith("<") else ""; hit = cmd and M.best(cmd)
    got = hit[0]["id"] if hit else None
    good = got in ((want_id,) if isinstance(want_id, str) else want_id) if want_id else True; ok += good
    print("    ->", got, "" if good else f"(чекали {want_id})")
print(f"КОМАНД ПРАВИЛЬНО: {ok}/{len(CMDS)}")
print("\n== ЗАПИТАННЯ, НА ЯКІ НЕ ТРЕБА КОМАНД")
for q in ("чому люди сплять", "як ти думаєш чи варто вчити програмування", "розкажи щось цікаве про космос", "що краще кава чи чай"):
    c.reset(); r = say(q); print("    ЗАЙВА КОМАНДА" if "<" in r else "    ок")
print("\n== НАВЧАННЯ")
for talk in ([("Мене звати Максим, я вчуся на механіка і маю кота Барсика.", "Приємно познайомитися, Максиме!"), ("Відкрий ютуб", "Відкриваю ютуб.")],
             [("Чому небо синє?", "Через розсіювання світла."), ("Котра година?", "Зараз сьома.")],
             [("Моя сестра Аня живе в Празі, на Новий рік їду до неї.", "Чудові плани!"), ("Нагадай о сьомій купити хліб", "Нагадаю о 19:00: купити хліб.")],
             [("Слухай, говори зі мною коротше, без зайвих слів.", "Добре."), ("Я тепер працюю на СТО, навчання закінчив.", "Вітаю з роботою!")]):
    c.unread = list(talk); t0 = time.time(); new = c.study(); print(f"  {time.time() - t0:.1f} с нове:", new)
print("  ПАМ'ЯТЬ:", [f["text"] for f in mem.facts])
c.reset(); say("Що ти про мене знаєш?")
if win:
    r = subprocess.run(["powershell", "-c", f"Get-Process -Id {srv.proc.pid}|%{{'{{0:N0}} МБ робоча, {{1:N0}} МБ приватна' -f ($_.WorkingSet64/1MB),($_.PrivateMemorySize64/1MB)}}; (Get-CimInstance Win32_Processor).Name; (Get-CimInstance Win32_VideoController).Name"], capture_output=True)
    print("ПАМ'ЯТЬ ПРОЦЕСУ:", r.stdout.decode("cp866", "replace").strip())
srv.stop()
import re
L = (paths.LOCAL / "ai.log").read_text("utf-8", "replace")
print("\n".join(x[:200] for x in L.splitlines() if re.search(r"ggml_vulkan|Vulkan|device|eval time|threads", x))[-2500:])
