from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QWidget
from ..winapi import VK

STATES = {"loading": "Прокидаюся…", "no_model": "Залишився один крок", "broken": "Не можу слухати", "idle": "Чекаю на ім'я", "listen": "Слухаю",
          "capture": "Слухаю", "busy": "Думаю…", "speaking": "Відповідаю", "off": "Чекаю на клавішу"}


def label(text, name="", wrap=False):
    w = QLabel(text)
    if name:
        w.setObjectName(name)
    w.setWordWrap(wrap)
    return w


def button(text, fn=None, name="", tip=""):
    b = QPushButton(text)
    if name:
        b.setObjectName(name)
    if tip:
        b.setToolTip(tip)
    if fn:
        b.clicked.connect(lambda *_: fn())
    b.setCursor(Qt.PointingHandCursor)
    return b


def row(*items, spacing=10):
    w = QWidget(); l = QHBoxLayout(w); l.setContentsMargins(0, 0, 0, 0); l.setSpacing(spacing)
    for i in items:
        l.addStretch(1) if i is None else l.addWidget(i)
    return w


NAMES = {"ctrl": "Ctrl", "alt": "Alt", "shift": "Shift", "win": "Win", "space": "Пробіл", "enter": "Enter", "esc": "Esc", "pageup": "Page Up", "pagedown": "Page Down",
         "printscreen": "Print Screen", "scrolllock": "Scroll Lock"}


def pretty_keys(combo):
    return " + ".join(NAMES.get(k, k.upper() if len(k) <= 3 else k.capitalize()) for k in combo.split("+") if k)


class KeyEdit(QLineEdit):
    """Поле, яке записує натиснуту комбінацію. Не залежить від розкладки: зчитує саму клавішу, а не літеру."""
    changed = Signal(str)
    QT = {Qt.Key_Return: "enter", Qt.Key_Enter: "enter", Qt.Key_Escape: "esc", Qt.Key_Tab: "tab", Qt.Key_Backtab: "tab", Qt.Key_Space: "space", Qt.Key_Backspace: "backspace",
          Qt.Key_Delete: "delete", Qt.Key_Insert: "insert", Qt.Key_Home: "home", Qt.Key_End: "end", Qt.Key_PageUp: "pageup", Qt.Key_PageDown: "pagedown",
          Qt.Key_Left: "left", Qt.Key_Right: "right", Qt.Key_Up: "up", Qt.Key_Down: "down", Qt.Key_Pause: "pause", Qt.Key_Print: "printscreen", Qt.Key_ScrollLock: "scrolllock",
          Qt.Key_Plus: "plus", Qt.Key_Minus: "minus", Qt.Key_Comma: ",", Qt.Key_Period: ".", Qt.Key_Slash: "/"}

    def __init__(self, value="", hotkey=False):
        super().__init__()
        self.value, self.hotkey, self.error = value, hotkey, ""
        self.setReadOnly(True)
        self.setPlaceholderText("Клацни сюди й натисни клавіші")
        self._show()

    def _show(self): self.setText(pretty_keys(self.value))
    def set(self, v): self.value = v; self._show()
    def event(self, e):
        if e.type() == e.Type.KeyPress and e.key() in (Qt.Key_Tab, Qt.Key_Backtab) and not self.hotkey:
            self.keyPressEvent(e); return True
        if e.type() == e.Type.ShortcutOverride:
            e.accept(); return True
        return super().event(e)

    def keyPressEvent(self, e):
        k, m = e.key(), e.modifiers()
        if k in (Qt.Key_Control, Qt.Key_Shift, Qt.Key_Alt, Qt.Key_Meta, Qt.Key_AltGr):
            return
        name = self.QT.get(k)
        if not name:
            vk = e.nativeVirtualKey()
            name = next((n for n, v in VK.items() if v == vk and v), None)
        if not name:
            s = QKeySequence(k).toString().lower()
            name = s if s in VK else None
        if not name:
            return
        mods = [n for f, n in ((Qt.ControlModifier, "ctrl"), (Qt.AltModifier, "alt"), (Qt.ShiftModifier, "shift"), (Qt.MetaModifier, "win")) if m & f]
        single_ok = name.startswith("f") and name[1:].isdigit() or name in ("pause", "insert", "scrolllock", "printscreen", "home", "end")
        if self.hotkey and not (set(mods) - {"shift"}) and not single_ok:
            self.setText("Додай Ctrl, Alt або Win, чи обери F1–F12")
            return
        self.value = "+".join(mods + [name])
        self._show()
        self.changed.emit(self.value)

    def focusOutEvent(self, e):
        self._show(); super().focusOutEvent(e)
