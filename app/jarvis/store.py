"""Команди: готові з програми плюс зміни й додавання користувача.

Готові оновлюються разом із програмою. Змінене користувачем лежить окремо і оновленням не затирається.
"""
import copy, json, uuid
from . import paths


class CommandStore:
    def __init__(self, user_path=None, defaults_path=None):
        self.path = user_path or paths.USER_COMMANDS
        d = json.loads((defaults_path or paths.PACKAGE / "data" / "commands.json").read_text(encoding="utf-8"))
        self.defaults = {c["id"]: {**c, "builtin": True} for c in d}
        self.reload()

    def reload(self):
        raw = paths.read_json(self.path, {})
        raw = raw if isinstance(raw, dict) else {}
        self.changed = {k: v for k, v in raw.get("changed", {}).items() if isinstance(v, dict)}
        self.custom = [c for c in raw.get("custom", []) if isinstance(c, dict) and c.get("id")]

    def _save(self):
        paths.write_json(self.path, {"changed": self.changed, "custom": self.custom})

    def all(self):
        out = []
        for cid, c in self.defaults.items():
            m = {**copy.deepcopy(c), **copy.deepcopy(self.changed.get(cid, {}))}
            m["modified"] = bool(set(self.changed.get(cid, {})) - {"enabled"})
            m.setdefault("enabled", True)
            out.append(m)
        for c in self.custom:
            out.append({"enabled": True, **copy.deepcopy(c), "builtin": False, "modified": False})
        return out

    def get(self, cid):
        return next((c for c in self.all() if c["id"] == cid), None)

    def save(self, cmd):
        cmd = {k: v for k, v in copy.deepcopy(cmd).items() if k not in ("builtin", "modified")}
        base = self.defaults.get(cmd.get("id"))
        if base:
            diff = {k: v for k, v in cmd.items() if k != "id" and v != base.get(k, True if k == "enabled" else None)
                    and not (v in ("", False, None) and not base.get(k) and k != "enabled")}
            if diff:
                self.changed[cmd["id"]] = diff
            else:
                self.changed.pop(cmd["id"], None)
        else:
            cmd.setdefault("id", "")
            cmd["id"] = cmd["id"] or "my_" + uuid.uuid4().hex[:8]
            for i, c in enumerate(self.custom):
                if c["id"] == cmd["id"]:
                    self.custom[i] = cmd
                    break
            else:
                self.custom.append(cmd)
        self._save()
        return cmd["id"]

    def set_enabled(self, cid, on):
        c = self.get(cid)
        c["enabled"] = bool(on)
        self.save(c)

    def reset(self, cid):
        if self.changed.pop(cid, None) is not None:
            self._save()

    def delete(self, cid):
        self.custom = [c for c in self.custom if c["id"] != cid]
        self._save()

    def export(self, path):
        paths.write_json(path, {"changed": self.changed, "custom": self.custom})

    def import_(self, path):
        raw = json.loads(path.read_text(encoding="utf-8"))
        items = raw.get("custom", [])
        if not isinstance(items, list) or any(not isinstance(c, dict) or not c.get("phrases") for c in items):
            raise ValueError("Це не файл команд Jarvis.")
        have = {c["id"] for c in self.custom}
        for c in items:
            c = dict(c)
            if c.get("id") in have or not c.get("id") or c["id"] in self.defaults:
                c["id"] = "my_" + uuid.uuid4().hex[:8]
            self.custom.append(c)
        self._save()
        return len(items)
