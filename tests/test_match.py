import pytest
from jarvis.matcher import Matcher, expand, find_wake, split_chain
from jarvis.store import CommandStore

STORE = CommandStore()
M = Matcher(STORE.all())
SAMPLE = {"програма": "телеграм", "запит": "рецепт борщу", "текст": "купити молоко", "число": "35", "час": "десять хвилин", "місто": "львові",
          "валюта": "долара", "вираз": "два плюс два", "слово": "громада", "назва": "звіт",
          "місце": "аптека", "дата": "нового року", "сума": "сто доларів", "варіанти": "чай чи кава"}


OWN = {"google": {"запит": "нові навушники"}}      # «знайди рецепт …» тепер окрема команда


def all_phrases():
    for c in STORE.all():
        sample = {**SAMPLE, **OWN.get(c["id"], {})}
        for p in c["phrases"]:
            for e in expand(p):
                for k, v in sample.items():
                    e = e.replace("{%s}" % k, v)
                yield c["id"], e


def test_every_default_phrase_reaches_its_own_command():
    wrong = [(cid, p, M.best(p) and M.best(p)[0]["id"]) for cid, p in all_phrases() if not M.best(p) or M.best(p)[0]["id"] != cid]
    assert not wrong, wrong


@pytest.mark.parametrize("said, cid, slots", [
    ("Знайди в гуглі рецепт борщу.", "google", {"запит": "рецепт борщу"}),
    ("Зроби гучіше.", "louder", {}),
    ("Зроби гушніше", "louder", {}),
    ("Остав таймер на десять хвилин", "timer", {"час": "десять хвилин"}),
    ("Гучність тридцять відсотків.", "volume_set", {"число": "30"}),
    ("Гучність 45%", "volume_set", {"число": "45"}),
    ("Будь ласка, відкрий мені Телеграм!", "open_any", {"програма": "телеграм"}),
    ("Яка сьогодні погода у Львові?", "weather_city", {"місто": "львові"}),
    ("Вимкни комп'ютер через пів години", "shutdown_in", {"час": "пів години"}),
    ("Нагадай мені через 20 хвилин подзвонити мамі", "remind", {"текст": "через 20 хвилин подзвонити мамі"}),
    ("Скільки буде двадцять п'ять помножити на чотири?", "calc", {"вираз": "двадцять п'ять помножити на чотири"}),
    ("Запиши: купити молоко і хліб", "note", {"текст": "купити молоко і хліб"}),
])
def test_real_speech(said, cid, slots):
    hit = M.best(said)
    assert hit and hit[0]["id"] == cid and hit[1] == slots


@pytest.mark.parametrize("said, never", [
    ("увімкни комп'ютер", "shutdown"), ("увімкни звук", "mute"), ("вимкни звук", "unmute"), ("закрий телеграм", "open_any"),
    ("зроби тихіше", "louder"), ("попередня пісня", "next_track"),
])
def test_opposites_are_not_confused(said, never):
    hit = M.best(said)
    assert not hit or hit[0]["id"] != never


@pytest.mark.parametrize("said", ["сьогодні ми поїхали до бабусі в село і купили яблук", "він сказав що прийде пізніше",
                                  "а потім вона взяла і пішла додому", "це було дуже цікаво"])
def test_chatter_is_ignored(said):
    assert M.best(said) is None


@pytest.mark.parametrize("heard, rest", [
    ("Джарвіз, відкрий Ютуб.", "відкрий ютуб"), ("Гей, Джорвіс!", ""), ("Джаовис.", ""), ("Джар віз.", ""), ("Гей, Джервісь.", ""),
    ("Джарвіс котра година", "котра година"), ("Jarvis, wi-fi", "wi-fi"), ("Jarvіz зробити тихіше", "зробити тихіше"),
    ("Jar Vist запиши", "запиши"), ("Džar viz na", "na"), ("Джарвиз. Вымкный экран.", "вымкный экран")])
def test_wake(heard, rest):
    assert find_wake(heard, ["джарвіс"]) == (True, rest)


@pytest.mark.parametrize("heard", ["Джаз грає", "Гарний сервіс", "Марвел випустив фільм", "Дарую віршик", "жар вийшов", "Сьогодні бачив Джарвіса у фільмі", "сервіс працює"])
def test_not_wake(heard):
    assert not find_wake(heard, ["джарвіс"])[0]


def test_chain():
    assert split_chain("відкрий ютуб а потім зроби гучніше") == ["відкрий ютуб", "зроби гучніше"]


def test_user_changes_survive(tmp_path):
    s = CommandStore(tmp_path / "c.json")
    c = s.get("louder"); c["phrases"] = ["ану голосніше"]; s.save(c)
    s.set_enabled("coin", False)
    new = s.save({"title": "Гра", "group": "Мої", "phrases": ["запускай катку"], "actions": [{"type": "open", "name": "steam"}]})
    s2 = CommandStore(tmp_path / "c.json")
    assert s2.get("louder")["phrases"] == ["ану голосніше"] and s2.get("louder")["modified"]
    assert s2.get("louder")["actions"] == s2.defaults["louder"]["actions"]
    assert not s2.get("coin")["enabled"] and not s2.get("coin")["modified"]
    assert Matcher(s2.all()).best("запускай катку")[0]["id"] == new
    s2.reset("louder"); s2.set_enabled("coin", True); s2.delete(new)
    assert not s2.changed and not s2.custom


def test_broken_user_file_is_kept(tmp_path):
    f = tmp_path / "c.json"; f.write_text("{зіпсовано")
    assert len(CommandStore(f).all()) >= 100
    assert (tmp_path / "c.json.broken").exists()


@pytest.mark.parametrize("said, cid", [("кто ты", "who_are"), ("вымкный экран", "screen_off"), ("сколько будет 2 плюс 2", "calc"),
                                       ("увимкный звук", "unmute"), ("відкрий налаштування Wi-Fi", "set_wifi"), ("закрытое викно", "close_window")])
def test_russian_spelling_slips(said, cid):
    assert M.best(said)[0]["id"] == cid


@pytest.mark.parametrize("said, done", [("зроби гучніше", True), ("відкрий ютуб", True), ("гучність тридцять", True), ("погода", False), ("вимкни комп'ютер", False),
                                        ("відкрий гугл", False), ("запиши купити хліб", False), ("постав таймер", False), ("котра година", True)])
def test_quick_finish_only_when_nothing_can_follow(said, done, tmp_path):
    from jarvis.apps import Apps
    from jarvis.brain import Brain
    ctx = type("C", (), {"apps": Apps()})()
    assert Brain(ctx, STORE, {"match": "normal"}).complete(said) is done
