from PySide6.QtCore import QPointF, QPropertyAnimation, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPolygonF
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget
from . import theme
from .orb import Orb
from .widgets import button, row


class Overlay(QWidget):
    """Невелика панель унизу екрана. Не забирає фокус, тому команди йдуть у твоє активне вікно."""
    answered = Signal(bool)

    def __init__(self):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.orb = Orb(.16, False); self.orb.setFixedSize(76, 76)
        self.top = QLabel(); self.top.setObjectName("muted")
        self.main = QLabel(); self.main.setWordWrap(True); self.main.setMaximumWidth(460)
        self.main.setStyleSheet("font-size: 16px;")
        self.yes, self.no = button("Так", lambda: self._answer(True), "primary"), button("Ні", lambda: self._answer(False))
        self.buttons = row(self.yes, self.no, None)
        text = QVBoxLayout(); text.setSpacing(4)
        for w in (self.top, self.main, self.buttons):
            text.addWidget(w)
        l = QHBoxLayout(self); l.setContentsMargins(14, 12, 24, 14); l.setSpacing(16)
        l.addWidget(self.orb, 0, Qt.AlignVCenter); l.addLayout(text, 1)
        self.hider = QTimer(self, singleShot=True, timeout=self.fade)
        self.anim = QPropertyAnimation(self, b"windowOpacity", self, duration=180)
        self.anim.finished.connect(lambda: self.windowOpacity() < .05 and self.hide())

    def _answer(self, v):
        self.buttons.hide(); self.answered.emit(v)

    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        w, h, c = self.width() - 1.5, self.height() - 1.5, 14
        fill = QColor(theme.DEEP); fill.setAlpha(238)
        p.setPen(QColor(theme.LINE)); p.setBrush(fill)
        p.drawPolygon(QPolygonF([QPointF(1, 1), QPointF(w - c, 1), QPointF(w, 1 + c), QPointF(w, h), QPointF(1 + c, h), QPointF(1, h - c)]))
        p.setPen(Qt.NoPen); p.setBrush(QColor(theme.EMBER)); p.drawRect(QRectF(1, 1, 46, 2))

    def present(self, state, top="", main="", ask=False, hide_after=0, tail=False):
        self.orb.set_state(state)
        self.top.setText(top); self.top.setVisible(bool(top))
        self.main.setText(main if len(main) < 260 else "…" + main[-250:].partition(" ")[2] if tail else main[:257] + "…"); self.main.setVisible(bool(main))
        self.buttons.setVisible(ask)
        self.setMinimumWidth(300)
        self.layout().activate()
        self.adjustSize()
        scr = (QGuiApplication.screenAt(self.cursor().pos()) or QGuiApplication.primaryScreen()).availableGeometry()
        self.move(scr.center().x() - self.width() // 2, scr.bottom() - self.height() - 36)
        if not self.isVisible():
            self.setWindowOpacity(0); self.show()
        self.anim.stop(); self.anim.setStartValue(self.windowOpacity()); self.anim.setEndValue(1.0); self.anim.start()
        self.hider.stop()
        if hide_after:
            self.hider.start(hide_after)

    def fade(self):
        if self.isVisible():
            self.anim.stop(); self.anim.setStartValue(self.windowOpacity()); self.anim.setEndValue(0.0); self.anim.start()
