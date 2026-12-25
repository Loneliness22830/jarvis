import numpy as np
import pytest
from jarvis import engine as E
from jarvis.speech import RATE


class Vad:
    def speech(self, w): return float(np.abs(w).max()) > .1
    def reset(self): pass


class Rec:
    """Замість моделі: довжина голосної частини каже, що «почуто»."""
    def __init__(self, script): self.script, self.calls = script, 0
    def text(self, x):
        self.calls += 1
        voiced = float((np.abs(x) > .1).sum()) / RATE
        return next(t for lim, t in self.script if voiced <= lim)


def sound(sec): return np.full(int(RATE * sec), .5, np.float32)
def quiet(sec): return np.zeros(int(RATE * sec), np.float32)


def run(rec, complete, *parts):
    ev, clock = [], [0.0]
    eng = E.Engine(rec, Vad(), lambda k, d: ev.append((round(clock[0], 2), k, d)) if k in ("text", "prompt", "timeout") else None, complete=complete)
    for p in parts:
        for i in range(0, len(p), 512):
            clock[0] += 512 / RATE
            eng.feed(p[i:i + 512])
    return ev, eng


def test_known_command_finishes_early_and_is_recognized_once():
    rec = Rec([(9, "Джарвіс, котра година")])
    ev, _ = run(rec, lambda t: t == "котра година", quiet(.5), sound(1.5), quiet(1.5))
    assert [e[1:] for e in ev] == [("text", "котра година")] and ev[0][0] - 2.0 < .55


def test_open_ended_command_waits_and_reuses_the_result():
    rec = Rec([(9, "Джарвіс, запиши купити хліб")])
    ev, _ = run(rec, lambda t: False, quiet(.5), sound(1.5), quiet(1.5))
    assert .75 < ev[0][0] - 2.0 < .95 and rec.calls == 2          # ім'я + сама фраза, без третього разу


def test_pause_inside_a_phrase_does_not_cut_it():
    rec = Rec([(1.6, "Джарвіс, запиши купити"), (9, "Джарвіс, запиши купити хліб і сіль")])
    ev, _ = run(rec, lambda t: False, quiet(.5), sound(1.5), quiet(.6), sound(1), quiet(1.5))
    assert [e[2] for e in ev] == ["запиши купити хліб і сіль"]


def test_name_alone_prompts_then_listens():
    rec = Rec([(.8, "Джарвіс"), (9, "відкрий ютуб")])
    ev, eng = run(rec, lambda t: True, quiet(.5), sound(.7), quiet(1), sound(1.2), quiet(1.2))
    assert [e[1] for e in ev] == ["prompt", "text"] and ev[1][2] == "відкрий ютуб" and eng.state == "busy"


def test_other_talk_is_ignored():
    ev, eng = run(Rec([(9, "Сьогодні гарна погода")]), lambda t: True, quiet(.5), sound(4), quiet(1))
    assert not ev and eng.state == "idle"
