from . import paths

DEFAULTS = {
    "wake": True, "wake_name": "Джарвіс", "hotkey": "ctrl+alt+j", "mic": "", "match": "normal",
    "voice_on": True, "voice": "ostap", "speed": 1.05, "volume": 0.9, "sounds": True, "overlay": True,
    "address": "сер", "city": "Київ", "repo": "", "auto_update": True, "skip_version": "", "tray_hint_shown": False, "voice_offer": True, "last_version": "",
    "ai": "off", "ai_offer": True, "ai_size": "", "ai_device": "auto", "ai_model": {}, "ai_base": "", "ai_style": "", "ai_memory": True, "follow_up": True,
}


class Settings(dict):
    def __init__(self, path=None):
        self.path = path or paths.SETTINGS
        raw = paths.read_json(self.path, {})
        super().__init__({k: raw[k] if isinstance(raw, dict) and isinstance(raw.get(k), (type(v), int) if isinstance(v, float) else type(v)) else v
                          for k, v in DEFAULTS.items()})

    def put(self, **kw):
        self.update(kw)
        paths.write_json(self.path, dict(self))

    @property
    def wake_names(self):
        return [n.strip() for n in self["wake_name"].split(",") if n.strip()] or ["Джарвіс"]
