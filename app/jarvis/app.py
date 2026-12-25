"""Точка входу: одне вікно, трей, зв'язок між помічником і вікнами."""
import argparse, logging, logging.handlers, os, sys, threading, time
from . import paths


def setup_log():
    paths.ensure()
    h = logging.handlers.RotatingFileHandler(paths.LOG, maxBytes=600_000, backupCount=1, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, handlers=[h], format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    sys.excepthook = lambda *e: logging.getLogger("jarvis").critical("crash", exc_info=e)
    threading.excepthook = lambda a: logging.getLogger("jarvis").error("thread", exc_info=(a.exc_type, a.exc_value, a.exc_traceback))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="Jarvis")
    ap.add_argument("--tray", action="store_true", help="запустити згорнутим")
    ap.add_argument("--quit", action="store_true", help="закрити запущений Jarvis")
    ap.add_argument("--selftest", metavar="FILE", help="перевірити всі частини й записати звіт")
    a = ap.parse_args(argv)
    if a.selftest:
        from .selftest import run
        return run(a.selftest)
    setup_log()
    if paths.WINDOWS:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Jarvis.Assistant")

    from PySide6.QtCore import QLocale, QTimer
    from PySide6.QtGui import QAction, QGuiApplication, QIcon
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

    app = QApplication(sys.argv[:1])
    app.setApplicationName("Jarvis"); app.setQuitOnLastWindowClosed(False); QLocale.setDefault(QLocale(QLocale.Ukrainian))
    name = "Jarvis-" + (os.environ.get("USERNAME") or os.environ.get("USER") or "user")
    s = QLocalSocket(); s.connectToServer(name)
    if s.waitForConnected(400):                  # уже запущено: передати прохання й вийти
        s.write(b"quit" if a.quit else b"show"); s.waitForBytesWritten(1000); s.disconnectFromServer()
        if a.quit:
            for _ in range(60):                  # інсталятор чекає, поки ми справді закриємося
                time.sleep(.1)
                t = QLocalSocket(); t.connectToServer(name)
                if not t.waitForConnected(100):
                    break
            time.sleep(.5)
        return 0
    if a.quit:
        return 0
    QLocalServer.removeServer(name)
    server = QLocalServer(); server.listen(name)

    from .assistant import Assistant
    from .ui import theme
    from .ui.main import Bus, MainWindow
    from .ui.overlay import Overlay
    app.setStyle("Fusion"); theme.load_fonts()
    app.setStyleSheet(theme.qss())
    icon = QIcon(str(paths.PACKAGE / "data" / "icon.png")); app.setWindowIcon(icon)
    bus = Bus()

    def ui_call(what, arg):
        """Виконує у головному потоці й чекає на результат."""
        box, ev = [None], threading.Event()

        def job():
            try:
                if what == "clipboard":
                    box[0] = QGuiApplication.clipboard().text()
                elif what == "screenshot":
                    overlay.hide(); app.processEvents(); time.sleep(.15)
                    scr = QGuiApplication.screenAt(overlay.cursor().pos()) or QGuiApplication.primaryScreen()
                    box[0] = scr.grabWindow(0).save(arg)
            finally:
                ev.set()
        bus.call.emit(job)
        ev.wait(8)
        return box[0]

    assistant = Assistant(bus.event.emit, ui_call)

    def quit_():
        tray.hide(); overlay.hide(); server.close(); assistant.shutdown(); app.quit()
        threading.Timer(3, lambda: os._exit(0)).start()      # якщо якийсь потік зависне

    win = MainWindow(assistant, icon, quit_)
    overlay = Overlay(); overlay.answered.connect(assistant.answer)
    tray = QSystemTrayIcon(icon); tray.setToolTip("Jarvis")
    menu = QMenu()
    act_wake = QAction("Відгукуватися на ім'я", menu, checkable=True); act_wake.setChecked(assistant.settings["wake"])
    act_wake.toggled.connect(lambda v: v != assistant.settings["wake"] and assistant.update(wake=v))
    menu.addAction("Відкрити Jarvis", win.front); menu.addAction("Сказати команду", assistant.activate); menu.addAction(act_wake); menu.addSeparator(); menu.addAction("Закрити Jarvis", quit_)
    tray.setContextMenu(menu); tray.activated.connect(lambda r: win.front() if r in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) else None); tray.show()

    def close_event(e):
        e.ignore(); win.hide()
        if not assistant.settings["tray_hint_shown"]:
            assistant.settings.put(tray_hint_shown=True)
            tray.showMessage("Jarvis працює далі", "Вікно сховано біля годинника. Щоб закрити зовсім, клацни там правою кнопкою.", icon)
    win.closeEvent = close_event

    heard = [""]

    def on_event(kind, data):
        show = assistant.settings["overlay"] and not (win.isActiveWindow() and win.stack.currentIndex() == 0)
        if kind == "level":
            win.home.orb.set_level(data); overlay.orb.set_level(data)
        elif kind == "state":
            win.home.set_state(data)
            if show and data in ("listen", "capture") and not overlay.buttons.isVisible():
                overlay.present(data, "", "Слухаю…")
            elif show and data in ("listen", "capture"):
                overlay.orb.set_state(data)
            elif data == "speaking":
                overlay.orb.set_state(data)
            elif data == "idle" and not overlay.hider.isActive():
                overlay.hider.start(1800)
        elif kind == "heard":
            heard[0] = data; win.home.add(data, True); win.home.ask.hide()
            if show:
                overlay.present("busy", data)
        elif kind == "partial":
            win.home.stream(data)
            if show:
                overlay.present("speaking" if assistant.settings["voice_on"] else "busy", heard[0], data, tail=True)
        elif kind == "learned":
            win.home.whisper("Запам'ятав: " + "; ".join(data) + ".")
            win.memory.refresh()
        elif kind == "memory":
            win.memory.refresh()
        elif kind == "reply":
            told = bool(win.home.live)
            if told:                    # розмова вже на екрані, лишилося позначити помилку
                win.home.settle(data.text, data.ok)
            elif data.text:
                win.home.add(data.text, False, data.ok)
            if data.title:
                win.home.last = data.title
            win.home.ask.setVisible(data.ask)
            if show:
                overlay.present("speaking" if data.voice or assistant.talking else "idle", heard[0], data.text or data.title, data.ask, 0 if data.ask else 3500 + 45 * len(data.text), told)
        elif kind == "notify":
            win.home.add(data, False)
            overlay.present("speaking", "Нагадування", data, hide_after=12000)
            tray.showMessage("Jarvis", data, icon, 10000)
        elif kind == "timeout":
            overlay.hider.start(400)
        elif kind == "mic":
            win.settings.show_mic_error(data)
            if data:
                win.home.add(data + ". Перевір мікрофон у налаштуваннях.", False, False)
        elif kind == "hotkey_error":
            win.settings.show_key_error(data); win.home.add(f"Гаряча клавіша не працює. {data}.", False, False)
        elif kind == "error":
            win.home.add(data, False, False)
        elif kind == "not_ready":
            win.front(); win.go(0)
        elif kind == "settings":
            for w in (act_wake, win.settings.wake):
                w.blockSignals(True); w.setChecked(assistant.settings["wake"]); w.blockSignals(False)
            win.home.set_state(assistant.state)
        elif kind == "control":
            {"show": win.front, "commands": lambda: (win.go(1), win.front()), "update": lambda: (win.go(4), win.front(), win.updates.check()),
             "quit": lambda: QTimer.singleShot(1600, quit_)}.get(data, lambda: None)()
    bus.event.connect(on_event); bus.call.connect(lambda f: f())

    def incoming():
        c = server.nextPendingConnection()
        c.waitForReadyRead(500)
        quit_() if bytes(c.readAll().data()) == b"quit" else win.front()
    server.newConnection.connect(incoming)

    from .models import asr_ready
    if not a.tray or not asr_ready():
        win.show()
    QTimer.singleShot(0, assistant.start)
    def look_for_update():
        if assistant.settings["auto_update"]:
            win.updates.check(quiet=True)
    QTimer.singleShot(8000, look_for_update)
    recheck = QTimer(app, interval=4 * 3600 * 1000, timeout=look_for_update); recheck.start()
    win.on_update = lambda version: None if win.isActiveWindow() else tray.showMessage("Є нова версія Jarvis", f"Версія {version} готова. Клацни, щоб відкрити.", icon, 12000)
    tray.messageClicked.connect(lambda: (win.go(0), win.front()))
    if assistant.settings["last_version"] != assistant.version:
        if assistant.settings["last_version"]:
            win.home.add(f"Оновлено до версії {assistant.version}.", False)
        assistant.settings.put(last_version=assistant.version)
    app.aboutToQuit.connect(lambda: tray.hide())
    app._keep = (server, tray, menu, overlay, win, bus)
    return app.exec()
