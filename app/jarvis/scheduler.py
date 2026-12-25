"""Таймери й нагадування. Переживають перезапуск програми."""
import threading, time, uuid
from . import paths


class Scheduler:
    def __init__(self, on_fire, path=None):
        self.on_fire, self.path = on_fire, path or paths.REMINDERS
        self.items = [i for i in paths.read_json(self.path, []) if isinstance(i, dict) and "at" in i]
        self.cond = threading.Condition()
        self.alive = True
        threading.Thread(target=self._loop, daemon=True, name="scheduler").start()

    def add(self, at, text, kind="reminder"):
        item = {"id": uuid.uuid4().hex[:8], "at": at, "text": text, "kind": kind}
        with self.cond:
            self.items.append(item)
            self._save()
            self.cond.notify()
        return item

    def pending(self, kind=None):
        with self.cond:
            return sorted((i for i in self.items if not kind or i["kind"] == kind), key=lambda i: i["at"])

    def clear(self, kind=None):
        with self.cond:
            n = len(self.items)
            self.items = [i for i in self.items if kind and i["kind"] != kind]
            self._save()
            return n - len(self.items)

    def stop(self):
        with self.cond:
            self.alive = False
            self.cond.notify()

    def _save(self):
        paths.write_json(self.path, self.items)

    def _loop(self):
        while True:
            with self.cond:
                if not self.alive:
                    return
                now = time.time()
                due = [i for i in self.items if i["at"] <= now]
                if due:
                    self.items = [i for i in self.items if i["at"] > now]
                    self._save()
                else:
                    nxt = min((i["at"] for i in self.items), default=now + 60)
                    self.cond.wait(max(.05, min(30, nxt - now)))
            for i in due:
                self.on_fire(i, time.time() - i["at"] > 90)
