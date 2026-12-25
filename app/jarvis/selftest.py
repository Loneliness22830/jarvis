"""Перевірка встановленої програми без мікрофона. Її запускає збірка перед кожним випуском."""
import sys, traceback


def run(report):
    out, bad = open(report, "w", encoding="utf-8"), []

    def check(name, fn):
        try:
            out.write(f"ok    {name}: {fn()}\n")
        except BaseException:
            bad.append(name); out.write(f"FAIL  {name}\n{traceback.format_exc()}\n")
        out.flush()

    from . import paths

    def commands():
        from .matcher import Matcher
        from .store import CommandStore
        s = CommandStore(); m = Matcher(s.all())
        assert m.best("відкрий телеграм")[0]["id"] == "open_any"
        return f"{len(s.all())} команд"

    def voice():
        from .speech import Speaker
        import time
        s = Speaker(); s.synth("Готово"); t = time.time()
        x, r = s.synth("Перевірка голосу, раз, два, три")
        assert len(x) > r * .5
        return f"{'новий' if 'new' in s.tts else 'простий'}, {len(x) / r:.1f} с звуку за {time.time() - t:.1f} с"

    def vad():
        import numpy as np
        from .speech import Vad, WINDOW
        return Vad().speech(np.zeros(WINDOW, np.float32))

    def hearing():
        from . import models
        if not models.asr_ready():
            return "модель ще не завантажено, пропущено"
        import numpy as np
        from .speech import RATE, Recognizer, Speaker
        x, r = Speaker().synth("Джарвіс, котра година")
        n = int(len(x) * RATE / r)
        return Recognizer().text(np.interp(np.arange(n) * r / RATE, np.arange(len(x)), x).astype(np.float32))

    def audio():
        import sounddevice as sd
        return f"{len(sd.query_hostapis())} аудіосистем, {len(sd.query_devices())} пристроїв"

    def https():
        import ssl
        return f"{len(ssl.create_default_context().get_ca_certs())} сертифікатів"

    def windows_api():
        from . import winapi
        if not winapi.WINDOWS:
            return "не Windows"
        h = winapi.Hotkey(lambda: None); err = h.set("ctrl+alt+shift+f11"); h.clear()
        import sys as _s
        from . import paths as _p
        winapi.cpu()
        extra = f"Windows {_s.getwindowsversion().build}, увімкнено {winapi.uptime() // 60} хв, процесор {winapi.cpu()}%, стіл {_p.desktop()}, завантаження {_p.downloads()}"
        return f"{extra}, вікон {len(winapi.windows())}, пам'ять {winapi.memory()}, батарея {winapi.battery()}, клавіша {err or 'ok'}"

    def talk():
        import subprocess, tempfile
        from pathlib import Path
        from . import winapi
        from .memory import Memory
        d = Path(tempfile.mkdtemp())
        m = Memory(d / "m.json", d / "t.jsonl"); m.add("Любить каву"); assert m.find("про каву")
        if winapi.WINDOWS:
            assert winapi.unprotect(winapi.protect("ключ-123")) == "ключ-123"
            p = subprocess.Popen(["cmd", "/c", "ping -n 30 127.0.0.1 >nul"], creationflags=0x08000000)
            job = winapi.bind_child(p); winapi.kernel32.CloseHandle(job); p.wait(10)      # дочірній процес не переживає нас
        return "пам'ять, шифрування ключів, запуск моделі"

    def window():
        from PySide6.QtWidgets import QApplication
        from .assistant import Assistant
        from .ui import theme
        from .ui.editor import CommandEditor
        from .ui.main import MainWindow
        app = QApplication.instance() or QApplication(sys.argv[:1]); app.setStyle("Fusion"); theme.load_fonts(); app.setStyleSheet(theme.qss())
        a = Assistant(lambda *x: None); w = MainWindow(a, app.windowIcon(), lambda: None); w.show()
        for i in range(5):
            w.go(i); app.processEvents()
        CommandEditor(w, a, a.store.get("work_mode")).show(); app.processEvents()
        return app.platformName()

    out.write(f"Jarvis {paths.build_info()[0]}  {sys.version}\nпрограма: {paths.ROOT}\nдані: {paths.LOCAL}\n")
    for n, f in (("команди", commands), ("голос", voice), ("виявлення мовлення", vad), ("розпізнавання", hearing), ("звук", audio), ("https", https), ("windows", windows_api), ("розмова", talk), ("вікно", window)):
        check(n, f)
    out.write("УСЕ ГАРАЗД\n" if not bad else f"ПОМИЛКИ: {', '.join(bad)}\n"); out.close()
    sys.stdout and sys.stdout.flush()
    import os
    os._exit(1 if bad else 0)
