"""Наскрізна перевірка голосу: синтезує кожну команду трьома голосами, проганяє через слухання,
розпізнавання та пошук команди. Потребує моделей, тому не входить у звичайні тести.

    JARVIS_DATA=<папка з models/> JARVIS_MODELS=<папка з voice/ та vad.onnx> python tests/speech_check.py [шум]
"""
import sys, os, time, collections
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import numpy as np
from jarvis.speech import Recognizer, Vad, Speaker, RATE
from jarvis.engine import Engine
from jarvis.matcher import Matcher, expand
from jarvis.store import CommandStore
from jarvis.uktext import speakable

noise = float(sys.argv[1]) if len(sys.argv) > 1 else .002
rng = np.random.default_rng(1)
sp = Speaker(); cache = {}


def say(text, voice, speed=1.0):
    sp.voice, sp.speed = voice, speed
    x, r = sp.synth(speakable(text))
    n = int(len(x) * RATE / r)
    return np.interp(np.arange(n) * r / RATE, np.arange(len(x)), x).astype(np.float32) * .6


def hush(sec): return np.zeros(int(RATE * sec), np.float32)


t0 = time.time(); rec = Recognizer(); print(f"модель завантажено за {time.time() - t0:.1f} с")
store = CommandStore(); m = Matcher(store.all())
SAMPLE = {"програма": "телеграм", "запит": "рецепт борщу", "текст": "купити молоко", "число": "тридцять п'ять", "час": "десять хвилин",
          "місто": "львові", "валюта": "долара", "вираз": "два плюс два"}
events = []
eng = Engine(rec, Vad(), lambda k, d: events.append((k, d)) if k != "level" else None)


def run(audio):
    events.clear(); eng._go("idle"); eng.rest = np.zeros(0, np.float32)
    x = np.concatenate([hush(.6), audio, hush(3)])
    eng.feed(x + rng.normal(0, noise, len(x)).astype(np.float32))
    return dict((k, d) for k, d in events)


ok = tot = 0; bad = []; lat = []
for c in store.all():
    if c["id"] == "stop": continue
    p = expand(c["phrases"][0])[0]
    for k, v in SAMPLE.items(): p = p.replace("{%s}" % k, v)
    if c["id"] == "remind": p = "нагадай через двадцять хвилин подзвонити мамі"
    for v in ("mykyta", "lada", "tetiana"):
        ev = run(say("Джарвіс, " + p + ".", v)); tot += 1
        text = ev.get("text"); hit = text and m.best(text)
        if hit and hit[0]["id"] == c["id"]: ok += 1
        else: bad.append((v, c["id"], p, "ім'я не почуто" if "wake" not in ev else text, hit and hit[0]["id"]))
print(f"Команда разом з ім'ям: {ok}/{tot}")
for b in bad: print("  ", b)

w = sum("prompt" in run(say(t, v, s)) for t in ("Джарвіс.", "Гей, Джарвіс.", "Джарвіс!") for v in ("mykyta", "lada", "tetiana") for s in (.9, 1.0, 1.15))
print(f"Лише ім'я: {w}/27")

CHAT = ["Сьогодні ми поїхали до бабусі в село і купили яблук.", "Я вчора дивився цікавий фільм про космос.", "Передай, будь ласка, сіль.",
        "Завтра зранку треба здати звіт начальнику.", "Він сказав, що прийде пізніше, але так і не прийшов.", "Сервіс там був просто жахливий.",
        "Гарна сьогодні погода, правда?", "Джаз мені не дуже подобається.", "Ти бачив, які зараз ціни на бензин?", "Діти пішли до школи о восьмій.",
        "Включи чайник, я зроблю каву.", "Дай спокій, я ж пожартував.", "Марвел знову зняли щось дивне.", "Зателефонуй мені, коли будеш удома."]
f = [(v, t) for t in CHAT for v in ("mykyta", "lada", "tetiana") if "wake" in run(say(t, v))]
print(f"Хибні спрацювання на звичайній розмові: {len(f)}/{len(CHAT) * 3}", f)
