"""Розмова, пам'ять і навчання. Замість моделі тут маленький сервер, який відповідає за сценарієм."""
import json, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import pytest
from jarvis import chat, llm
from jarvis.memory import Memory
from jarvis.settings import Settings
from jarvis.store import CommandStore


class Fake:
    """answer(тіло запиту) -> текст або (код, текст)"""
    def __init__(self, answer, delay=0):
        self.seen = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.seen.append((self.path, dict(self.headers), body))
                r = answer(body)
                if isinstance(r, tuple):
                    self.send_response(r[0]); self.end_headers(); self.wfile.write(r[1].encode()); return
                self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()
                try:
                    for i in range(0, len(r), 7):
                        time.sleep(delay)
                        d = {"type": "content_block_delta", "delta": {"type": "text_delta", "text": r[i:i + 7]}} if "messages" in self.path else {"choices": [{"delta": {"content": r[i:i + 7]}}]}
                        self.wfile.write(f"data: {json.dumps(d)}\n\n".encode()); self.wfile.flush()
                    self.wfile.write(b"data: [DONE]\n\n")
                except OSError:
                    pass
        self.s = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.s.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.s.server_port}/v1"

    def cfg(self, **kw): return {"kind": "openai", "base": self.base, "key": "k", "model": "m", **kw}


def make(tmp_path, answer, **kw):
    f = Fake(answer, **kw)
    s = Settings(tmp_path / "s.json"); m = Memory(tmp_path / "m.json", tmp_path / "t.jsonl")
    return f, chat.Chat(m, s, CommandStore(tmp_path / "c.json").all, f.cfg), m


def test_answer_comes_sentence_by_sentence(tmp_path):
    f, c, m = make(tmp_path, lambda b: "Так, звісно. Це було в 1991 р. у Києві! **Дуже** цікаво")
    assert list(c.reply("розкажи")) == [("say", "Так, звісно."), ("say", "Це було в 1991 р. у Києві!"), ("say", "Дуже цікаво")]
    assert m.talks[-1][1] == "розкажи"
    list(c.reply("а далі?"))
    msgs = f.seen[-1][2]["messages"]
    assert [x["role"] for x in msgs] == ["system", "user", "assistant", "user"] and msgs[1] == f.seen[0][2]["messages"][1]


def test_model_can_give_commands(tmp_path):
    _, c, _ = make(tmp_path, lambda b: "КОМАНДА: знайди на ютубі космос")
    assert list(c.reply("нудно")) == [("do", "знайди на ютубі космос")]


def test_claude_format_and_key_header(tmp_path):
    f = Fake(lambda b: "Привіт!")
    cfg = {"kind": "claude", "base": f.base, "key": "secret", "model": "claude-haiku-5-5"}
    assert "".join(llm.stream(cfg, "сис", [{"role": "user", "content": "х"}])) == "Привіт!"
    path, head, body = f.seen[0]
    assert path == "/v1/messages" and head["X-Api-Key"] == "secret" and head["Anthropic-Version"] and body["system"][0]["text"] == "сис"


@pytest.mark.parametrize("code, body, word", [(401, "{}", "ключ"), (404, "{}", "моделі"), (429, "{}", "зачекати"), (400, "Your credit balance is too low", "кошти"), (529, "{}", "тимчасово")])
def test_errors_are_explained(tmp_path, code, body, word):
    f = Fake(lambda b: (code, body))
    with pytest.raises(llm.LLMError, match=word): llm.ask(f.cfg(), "с", "т")


def test_key_never_goes_over_plain_http():
    with pytest.raises(llm.LLMError, match="https"): llm.ask({"kind": "openai", "base": "http://example.com/v1", "key": "k", "model": "m"}, "с", "т")


def test_stop_is_immediate(tmp_path):
    _, c, _ = make(tmp_path, lambda b: "Дуже довга відповідь. " * 200, delay=.05)
    t, got = time.time(), []
    for kind, part in c.reply("говори"):
        got.append(part)
        if len(got) == 2: c.stop.set(); llm.abort()
    assert len(got) <= 4 and time.time() - t < 4


def test_learning_adds_updates_and_ignores_junk(tmp_path):
    answers = iter(['{"add": ["Звуть Максим", "Має кота Барсика", "Пароль від пошти 12345"], "replace": []}', '{"add": ["Звуть Максим"], "replace": [{"n": 2, "text": "Має кота Рижика"}, {"n": 99, "text": "х"}]}', "не json"])
    f, c, m = make(tmp_path, lambda b: next(answers))
    c.unread = [(9e9, "Мене звати Максим, маю кота Барсика", "Приємно!")]
    assert c.study() == ["Звуть Максим", "Має кота Барсика"]
    c.unread = [(9e9, "Кота перейменували на Рижика", "Гаразд")]
    assert c.study() == ["Має кота Рижика"] and [x["text"] for x in m.facts] == ["Звуть Максим", "Має кота Рижика"]
    c.unread = [(9e9, "щось таке довге сказав", "ага")]
    assert c.study() == []
    c.unread = [(9e9, "ок", "ага")]; n = len(f.seen)
    assert c.study() == [] and len(f.seen) == n                      # на дрібниці модель не турбуємо
    assert "Має кота Рижика" in c.system("привіт") and [x["text"] for x in Memory(m.path, m.talks_path).facts] == ["Звуть Максим", "Має кота Рижика"]


def test_nothing_is_kept_when_memory_is_off(tmp_path):
    _, c, m = make(tmp_path, lambda b: "Добре.")
    c.settings["ai_memory"] = False
    list(c.reply("мене звати Олег"))
    assert not m.talks and not c.due() and not (tmp_path / "t.jsonl").exists()


def test_old_talks_are_recalled(tmp_path):
    m = Memory(tmp_path / "m.json", tmp_path / "t.jsonl")
    for you, me in (("Порадь подарунок для сестри на день народження", "Може, книжку про Прагу?"), ("Чому небо синє", "Через розсіювання світла."), ("Скільки варити яйця", "Сім хвилин.")):
        m.log_talk(you, me)
    m2 = Memory(tmp_path / "m.json", tmp_path / "t.jsonl")
    assert m2.search_talks("що ти радив подарувати сестрі", time.time() + 1)[0][2].startswith("Може")
    assert not m2.search_talks("увімкни музику голосніше", time.time() + 1)
    m2.log_talk("мій пароль qwerty", "ок"); assert len(m2.talks) == 3


# ---------- усе разом ----------

@pytest.fixture
def jarvis(tmp_path, monkeypatch):
    from jarvis import assistant, paths, speech
    for name, f in (("SETTINGS", "s.json"), ("USER_COMMANDS", "c.json"), ("REMINDERS", "r.json")): monkeypatch.setattr(paths, name, tmp_path / f)
    monkeypatch.setattr(paths, "ROAMING", tmp_path)
    said = []

    class Quiet:
        voice = speed = volume = enabled = None
        def say(self, text, done=None):
            def go():
                said.append(text if isinstance(text, str) else list(text)); done and done()
            threading.Thread(target=go, daemon=True).start()
        def stop(self): pass
        def warm(self): pass
    monkeypatch.setattr(speech, "Speaker", Quiet); monkeypatch.setattr(speech, "play_tone", lambda *a, **k: None)
    script = {"answer": "Гаразд."}
    fake = Fake(lambda b: script["answer"](b) if callable(script["answer"]) else script["answer"])
    events = []
    a = assistant.Assistant(lambda k, d: events.append((k, d)))
    opened = []
    from jarvis import winapi
    monkeypatch.setattr(winapi, "shell_open", lambda *x, **k: opened.append(x))
    a.settings.put(ai="other", ai_base=fake.base, ai_model={"other": "m"})
    a.script, a.fake, a.events, a.said, a.opened = script, fake, events, said, opened

    def ask(text):
        n = sum(k == "reply" for k, _ in events); a.ask(text); end = time.time() + 8
        while time.time() < end and sum(k == "reply" for k, _ in events) == n: time.sleep(.02)
        time.sleep(.05)
        return [d for k, d in events if k == "reply"][-1]
    a.say_to = ask
    yield a
    a.shutdown()


def test_questions_go_to_the_model_and_commands_do_not(jarvis):
    jarvis.script["answer"] = "Небо синє через розсіювання. Світло таке."
    assert jarvis.say_to("чому небо синє").text == "Небо синє через розсіювання. Світло таке."
    assert ["Небо синє через розсіювання.", "Світло таке."] in jarvis.said and [d for k, d in jarvis.events if k == "partial"][0] == "Небо синє через розсіювання."
    n = len(jarvis.fake.seen)
    assert "Зараз" in jarvis.say_to("котра година").text and len(jarvis.fake.seen) == n
    jarvis.say_to("а чому?")
    assert any("Зараз" in m["content"] for m in jarvis.fake.seen[-1][2]["messages"] if m["role"] == "assistant")      # про команду розмова теж знає


def test_model_runs_command_and_phrase_is_learned_then_undone(jarvis):
    jarvis.script["answer"] = "КОМАНДА: знайди на ютубі музика"
    r = jarvis.say_to("вруби якусь музончик")
    assert "youtube.com" in jarvis.opened[-1][0] and r.ok
    n = len(jarvis.fake.seen); jarvis.brain.learned = None
    jarvis.say_to("вруби якусь музончик")
    assert len(jarvis.opened) == 2 and len(jarvis.fake.seen) == n                 # вдруге вже без моделі
    jarvis.mind.memory.phrases.clear(); jarvis.say_to("вруби якусь музончик")
    assert jarvis.mind.memory.phrases and "більше так не робитиму" in jarvis.say_to("ні, не те").text and not jarvis.mind.memory.phrases


def test_dangerous_command_from_model_still_asks(jarvis):
    done = []
    from jarvis import winapi
    winapi_shutdown, winapi.shutdown = winapi.shutdown, lambda *a: done.append(a)
    try:
        jarvis.script["answer"] = "КОМАНДА: вимкни комп'ютер"
        r = jarvis.say_to("все набридло йду")
        assert r.ask and not done and not jarvis.mind.memory.phrases
        jarvis.say_to("ні"); assert not done
        jarvis.say_to("все набридло йду"); jarvis.say_to("так"); assert done
    finally:
        winapi.shutdown = winapi_shutdown


def test_things_with_numbers_are_not_learned(jarvis):
    jarvis.script["answer"] = "КОМАНДА: постав таймер на двадцять п'ять хвилин"
    jarvis.say_to("засічи мені двадцять п'ять хвилиночок будь ласочка")
    assert jarvis.scheduler.pending("timer") and not jarvis.mind.memory.phrases


def test_without_connection_old_commands_still_work(jarvis):
    jarvis.settings.put(ai_base="http://127.0.0.1:9/v1")
    assert "Вікіпедії" in jarvis.say_to("що таке чорна діра").text and "wikipedia" in jarvis.opened[-1][0]
    r = jarvis.say_to("розкажи казку про лисицю"); assert not r.ok and "зв'язку" in r.text


def test_memory_commands_and_lessons(jarvis):
    assert jarvis.say_to("запам'ятай що я люблю каву без цукру").text == "Запам'ятав."
    assert "Я люблю каву без цукру" in jarvis.say_to("що ти про мене знаєш").text
    assert "люблю каву" in jarvis.say_to("забудь про каву").text and not jarvis.mind.memory.facts
    assert "картки" in jarvis.say_to("запам'ятай що номер картки 4444 3333 2222 1111").text.replace("карток", "картки")
    assert "Вивчив" in jarvis.say_to("коли я кажу нудно мені відкрий ютуб").text
    jarvis.say_to("нудно мені"); assert "youtube" in jarvis.opened[-1][0]
    r = jarvis.say_to("забудь усе"); assert r.ask
    jarvis.say_to("так"); assert not jarvis.mind.memory.phrases


def test_when_talk_is_off_nothing_changes(jarvis):
    jarvis.settings.put(ai="off"); n = len(jarvis.fake.seen)
    assert "Не знаю такої команди" in jarvis.say_to("чому небо синє").text and len(jarvis.fake.seen) == n


def test_notes_must_come_from_the_person():
    assert chat.grounded("Вчиться на механіка", "я вчуся на механіка") and chat.grounded("Має 25 років", "мені двадцять п'ять")
    assert not chat.grounded("Любить космос", "чому небо синє") and not chat.grounded("Зараз сьома година", "зараз котра година")


def test_first_words_come_before_the_full_stop():
    from jarvis.speech_text import split_ready
    assert split_ready("Чорна діра це дуже щільний об'єкт, який навіть світло ", eager=True) == (["Чорна діра це дуже щільний об'єкт,"], " який навіть світло ")
    assert split_ready("Так, це правда, але ", eager=True)[0] == [] and split_ready("Чорна діра це дуже щільний об'єкт, який ")[0] == []


def test_talk_is_studied_after_restart_and_failures_do_not_lose_it(tmp_path):
    script = ["Приємно!"]
    f, c, m = make(tmp_path, lambda b: script[0])
    list(c.reply("мене звати Максим і я люблю гори")); list(c.reply("мій пароль від пошти кіт дванадцять"))
    assert len(c.unread) == 1                                       # паролі не йдуть ні в пам'ять, ні на перечитування
    again = lambda: chat.Chat(Memory(m.path, m.talks_path), c.settings, c.commands, f.cfg)      # програму закрили й відкрили
    c2 = again(); assert [u[1] for u in c2.unread] == ["мене звати Максим і я люблю гори"]
    script[0] = (500, "ой")
    with pytest.raises(llm.LLMError): c2.study()
    assert len(c2.unread) == 1
    script[0] = '{"add": ["Звуть Максим", "Любить гори"], "replace": []}'
    assert c2.study() == ["Звуть Максим", "Любить гори"] and not c2.unread and not again().unread


def test_wipe_during_learning_wins(tmp_path):
    box = []

    def answer(b):
        box[0].memory.forget_everything(); box[0].unread = []       # людина каже «забудь усе», поки модель перечитує розмову
        return '{"add": ["Любить гори"], "replace": []}'
    _, c, m = make(tmp_path, answer); box.append(c)
    c.unread = [(time.time(), "я дуже люблю гори", "Гарно!")]
    assert c.study() == [] and not m.facts and not c.unread


def test_changing_a_fact_does_not_leave_a_twin(tmp_path):
    m = Memory(tmp_path / "m.json", tmp_path / "t.jsonl"); a, b = m.add("Має кота Барсика"), m.add("Має кота Рижика і пса")
    assert m.change(a["id"], "Має кота Рижика і пса.") and len(m.facts) == 1 and not m.change(a["id"], "Пароль 1234")


def test_long_talk_picks_up_new_facts(tmp_path):
    f, c, m = make(tmp_path, lambda b: "Так.")
    for i in range(13): list(c.reply(f"репліка {i}"))
    m.add("Має кота Барсика"); list(c.reply("ще одна"))
    assert len(c.turns) <= 28; list(c.reply("і ще"))
    assert "Барсика" in f.seen[-1][2]["messages"][0]["content"] and f.seen[-1][2]["messages"][1]["role"] == "user"


def test_it_learns_by_itself_when_idle(jarvis, monkeypatch):
    jarvis.script["answer"] = "Приємно познайомитися!"
    assert jarvis.state == "loading"                                # розпізнавання ще не готове: навчанню це не заважає
    jarvis.say_to("мене звати Максим і я маю кота Барсика")
    jarvis.script["answer"] = '{"add": ["Має кота Барсика"], "replace": []}'
    jarvis.mind.quiet_until = 0; jarvis.mind.chat.last -= 60; end = time.time() + 8
    while time.time() < end and not jarvis.mind.memory.facts: time.sleep(.05)
    assert [d for k, d in jarvis.events if k == "learned"] == [["Має кота Барсика"]]
