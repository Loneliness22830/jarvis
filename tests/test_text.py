import datetime as dt, time
import pytest
from jarvis import actions, services, winapi
from jarvis.apps import Apps
from jarvis.scheduler import Scheduler
from jarvis.uktext import *


@pytest.mark.parametrize("a, b", [("тридцять п'ять", "35"), ("два три", "2 3"), ("тисяча двісті", "1200"), ("дві тисячі п'ятсот двадцять один", "2521"),
                                  ("десять двадцять", "10 20"), ("сто п'ять", "105"), ("двадцять десять", "20 10")])
def test_numbers(a, b): assert words_to_digits(a) == b


@pytest.mark.parametrize("a, b", [("десять хвилин", 600), ("півтори години", 5400), ("1 годину 20 хвилин", 4800), ("півгодини", 1800), ("дві з половиною години", 9000), ("годину", 3600)])
def test_duration(a, b): assert parse_duration(a)[0] == b


@pytest.mark.parametrize("a, b", [("о сьомій тридцять вечора", (19, 30)), ("о 18:30", (18, 30)), ("об одинадцятій", (11, 0)), ("о двадцять першій п'ятнадцять", (21, 15)), ("на сьому ранку", (7, 0)), ("о третій дня", (15, 0))])
def test_clock(a, b): assert parse_clock(a)[0] == b


@pytest.mark.parametrize("a, b", [("Зараз 15:48", "Зараз п'ятнадцята година сорок вісім хвилин"), ("-3°", "мінус три градуси"), ("21 хвилина", "двадцять одна хвилина"),
                                  ("Гучність 30%", "Гучність тридцять відсотків"), ("41.85 грн", "сорок один кома вісімдесят п'ять гривень"), ("Kakao", "какао"), ("Google Chrome", "гугл хром")])
def test_speakable(a, b): assert speakable(a) == b


@pytest.mark.parametrize("a, b", [("два плюс два", 4), ("двадцять п'ять помножити на чотири", 100), ("сто поділити на вісім", 12.5), ("десять відсотків від п'ятисот", None),
                                  ("20 відсотків від 350", 70), ("сім на вісім", 56), ("два плюс два помножити на два", 6), ("десять мінус п'ятнадцять", -5), ("корінь з 144", 12), ("п'ять у квадраті", 25)])
def test_calc(a, b):
    if b is not None: assert services.calculate(a) == b


@pytest.mark.parametrize("bad", ["щось поділити на щось", "десять поділити на нуль", "__import__('os')"])
def test_calc_refuses(bad):
    with pytest.raises(ValueError): services.calculate(bad)


class Ctx:
    def __init__(self, tmp):
        self.settings = {"city": "Київ", "address": "сер"}; self.vars = {}; self.fired = []
        self.scheduler = Scheduler(lambda i, late: self.fired.append(i), tmp / "r.json")
        self.apps = Apps()


def test_reminders(tmp_path):
    c = Ctx(tmp_path)
    assert "подзвонити мамі" in actions._reminder(c, {"text": "через 20 хвилин подзвонити мамі"})
    assert abs(c.scheduler.items[-1]["at"] - time.time() - 1200) < 3
    r = actions._reminder(c, {"text": "про зустріч завтра о дев'ятій ранку"})
    assert "завтра о 09:00: зустріч" in r
    at = dt.datetime.fromtimestamp(c.scheduler.items[-1]["at"])
    assert at.date() == dt.date.today() + dt.timedelta(days=1) and at.hour == 9
    with pytest.raises(actions.Fail): actions._reminder(c, {"text": "купити хліб"})
    c.scheduler.add(time.time() + .2, "зараз", "timer"); time.sleep(.6)
    assert [i["text"] for i in c.fired] == ["зараз"]
    assert len(Scheduler(lambda *a: None, tmp_path / "r.json").items) == 2      # пережили перезапуск


def test_apps_are_found_by_ear(tmp_path):
    a = Apps()
    a.items = [(n, n) for n in ("Google Chrome", "Telegram Desktop", "Visual Studio Code", "Visual Studio 2022", "Word", "WordPad", "Adobe Photoshop 2025", "Obsidian",
                                "Discord", "Steam", "Калькулятор", "Counter-Strike 2", "Microsoft Edge", "OBS Studio", "VLC media player", "Spotify")]
    for said, want in {"телеграм": "Telegram Desktop", "хром": "Google Chrome", "вс код": "Visual Studio Code", "ворд": "Word", "фотошоп": "Adobe Photoshop 2025",
                       "обсідіан": "Obsidian", "діскорд": "Discord", "стім": "Steam", "контра": "Counter-Strike 2", "обс": "OBS Studio", "едж": "Microsoft Edge"}.items():
        assert (a.find_app(said) or [None])[0] == want, said
    for said in ("рецепт борщу", "ютуб", "холодильник"): assert a.find_app(said) is None, said


def test_lists_and_notes(tmp_path, monkeypatch):
    from jarvis import paths
    monkeypatch.setattr(paths, "documents", lambda: tmp_path)
    c = Ctx(tmp_path)
    assert actions._list_read(c, {"list": "Покупки"}) == "Список порожній."
    actions._list_add(c, {"list": "Покупки", "text": "молоко і хліб та сир"})
    assert actions._list_read(c, {"list": "Покупки"}) == "Покупки: молоко, хліб, сир."
    actions._list_clear(c, {"list": "Покупки"})
    assert not actions.list_file("Покупки").exists()
    actions._note(c, {"text": "перша"}); actions._note(c, {"text": "друга"})
    assert actions._note_undo(c, {}) == "Видалив: Друга."
    assert actions._notes_read(c, {"count": "3"}) == "Перша."


def test_open_last_never_runs_programs(tmp_path, monkeypatch):
    from jarvis import paths
    opened = []
    monkeypatch.setattr(paths, "downloads", lambda: tmp_path); monkeypatch.setattr(winapi, "shell_open", lambda *a: opened.append(a))
    import os
    (tmp_path / "фото.png").write_text("x"); os.utime(tmp_path / "фото.png", (1, 1))
    (tmp_path / "setup.exe").write_text("x")
    actions._open_last(None, {"where": "downloads"})
    assert opened[-1][0] == "explorer.exe" and "/select" in opened[-1][1]
    (tmp_path / "setup.exe").unlink(); actions._open_last(None, {"where": "downloads"})
    assert opened[-1][0].endswith("фото.png")


def test_new_folder_name_is_safe(tmp_path, monkeypatch):
    from jarvis import paths
    monkeypatch.setattr(paths, "desktop", lambda: tmp_path)
    actions._folder(None, {"name": r"..\..\звіти/2026"})
    assert [f.name for f in tmp_path.iterdir()] == ["Звіти2026"]


def test_alarm_dates_and_choice(tmp_path):
    c = Ctx(tmp_path)
    assert "07:00" in actions._alarm(c, {"when": "сьому ранку"}) and "06:30" in actions._alarm(c, {"when": "6:30"})
    assert all(i["at"] > time.time() for i in c.scheduler.items)
    assert "1 січня" in actions._days_until(c, {"day": "нового року"}) or "сьогодні" in actions._days_until(c, {"day": "нового року"})
    picked = actions._choose(c, {"options": "чай чи кава"})
    assert "чай" in picked or "кава" in picked
    with pytest.raises(actions.Fail): actions._choose(c, {"options": "чай"})


def test_every_command_uses_known_actions_and_slots():
    import re
    from jarvis.store import CommandStore
    cmds = CommandStore().all()
    assert len(cmds) >= 200
    known = {"звертання", "моє місто", "час", "дата", "день", "рік", "назва", "гучність", "тривалість", "результат", "файл"}
    for c in cmds:
        slots = set(re.findall(r"\{([^{}]+)\}", " ".join(c["phrases"])))
        for a in c["actions"]:
            assert a["type"] in actions.REGISTRY, c["id"]
            fields = {f["name"] for f in actions.REGISTRY[a["type"]]["fields"]}
            assert set(a) - {"type"} <= fields, (c["id"], a)
            used = set(re.findall(r"\{([^{}]+)\}", " ".join(map(str, a.values()))))
            assert used <= slots | known, (c["id"], used)
            if a["type"] == "keys": winapi.parse_keys(a["keys"])


def test_voice_text_cannot_inject_into_shell_or_url():
    assert actions.fill("echo {x}", {"x": 'a" & del * | %PATH%'}, "shell") == "echo a  del   PATH"
    assert actions.fill("https://g.com/?q={x}", {"x": "борщ & сало"}, "url").endswith("%26+%D1%81%D0%B0%D0%BB%D0%BE")


def test_keys():
    assert winapi.parse_keys("Ctrl+Shift+T") == ["ctrl", "shift", "t"]
    with pytest.raises(ValueError): winapi.parse_keys("ctrl+щось")


def test_weather_and_currency_text(monkeypatch):
    def fake(url, timeout=8):
        if "geocoding" in url: return {"results": [{"name": "Львів", "latitude": 49.8, "longitude": 24}]}
        if "open-meteo" in url: return {"current": {"temperature_2m": -2.4, "apparent_temperature": -7.1, "weather_code": 71, "wind_speed_10m": 4},
                                        "daily": {"weather_code": [71, 3, 0], "temperature_2m_max": [0, 1.2, 3], "temperature_2m_min": [-5, -4, -1], "precipitation_probability_max": [80, 10, 0]}}
        return [{"rate": 41.8512, "cc": "USD"}]
    monkeypatch.setattr(services, "get_json", fake)
    assert services.weather("у Львові") == "Львів: зараз -2°, відчувається як -7°, невеликий сніг. Сьогодні від -5° до 0°. Імовірність опадів 80%."
    assert services.weather("Львів", 1) == "Львів, завтра: хмарно, від -4° до 1°."
    assert services.currency("долара") == "Долар за курсом НБУ: 41.85 грн."
    assert services.currency("сто доларів") == "100 USD за курсом НБУ це 4185.12 грн."
    assert actions.fill("https://x.ua/q-{q}/", {"q": "дитячий ліжко"}, "url").endswith("%B9%20%D0%BB%D1%96%D0%B6%D0%BA%D0%BE/")
