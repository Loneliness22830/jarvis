"""Панелі, шкали й тло пульта."""
import datetime as dt, shutil, sys
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPixmap, QPolygonF, QRadialGradient
from PySide6.QtWidgets import QSizePolicy, QVBoxLayout, QWidget
from . import theme
from .. import winapi

HEAD = 24


class Deck(QWidget):
    """Тло: ледь помітна сітка і світлова пляма. Малюється один раз на розмір."""

    def __init__(self):
        super().__init__(); self.pix = None

    def resizeEvent(self, e): self.pix = None

    def paintEvent(self, e):
        if self.pix is None:
            r = self.devicePixelRatioF()
            self.pix = QPixmap(self.size() * r); self.pix.setDevicePixelRatio(r); self.pix.fill(QColor(theme.VOID))
            p = QPainter(self.pix); g = QRadialGradient(self.width() * .48, self.height() * .4, self.width() * .55)
            g.setColorAt(0, QColor(18, 46, 56, 120)); g.setColorAt(1, QColor(4, 8, 11, 0)); p.fillRect(self.rect(), g)
            p.setPen(QPen(QColor(120, 180, 195, 26), 1))
            for x in range(20, self.width(), 40):
                for y in range(20, self.height(), 40):
                    p.drawPoint(x, y)
            p.end()
        QPainter(self).drawPixmap(0, 0, self.pix)


class Panel(QWidget):
    """Панель зі скошеним кутом і кольоровою закладкою, як на пульті керування."""

    def __init__(self, title, tone="tide", *items, spacing=10, margins=(16, 12, 16, 16)):
        super().__init__()
        self.title, self.tone = title, tone
        self.box = QVBoxLayout(self); a, b, c, d = margins
        self.box.setContentsMargins(a, b + HEAD, c, d); self.box.setSpacing(spacing)
        for i in items:
            self.box.addWidget(i)

    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        w, h, cut = self.width() - .5, self.height() - .5, 12
        body = QPolygonF([QPointF(.5, .5), QPointF(w, .5), QPointF(w, h - cut), QPointF(w - cut, h), QPointF(.5, h)])
        fill = QColor(theme.PANEL); fill.setAlpha(205); line = QColor(theme.LINE); line.setAlpha(170)
        p.setPen(QPen(line, 1)); p.setBrush(fill); p.drawPolygon(body)
        f = QFont("Jura"); f.setPixelSize(12); f.setBold(True); f.setCapitalization(QFont.AllUppercase); f.setLetterSpacing(QFont.AbsoluteSpacing, 1.2); p.setFont(f)
        tw = p.fontMetrics().horizontalAdvance(self.title) + 30
        back, ink = map(QColor, theme.TABS[self.tone])
        p.setPen(Qt.NoPen); p.setBrush(back)
        p.drawPolygon(QPolygonF([QPointF(.5, .5), QPointF(tw + 10, .5), QPointF(tw, HEAD - 2), QPointF(.5, HEAD - 2)]))
        p.setPen(ink); p.drawText(QRectF(12, 0, tw, HEAD - 2), Qt.AlignVCenter | Qt.AlignLeft, self.title)
        back.setAlpha(190); p.setPen(QPen(back, 1)); p.drawLine(QPointF(tw, HEAD - 2.5), QPointF(w, HEAD - 2.5))


class Meter(QWidget):
    """Назва, значення і шкала з поділками; для процесора ще й історія за хвилину."""

    def __init__(self, name, history=False, bad=lambda v: v >= 90):
        super().__init__(); self.bad = bad; self.name, self.value, self.pct = name, "", 0
        self.hist = [0] * 40 if history else None
        self.setFixedHeight(62 if history else 36); self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set(self, value, pct):
        if self.hist is not None:
            self.hist = self.hist[1:] + [pct]
        elif (value, pct) == (self.value, self.pct):
            return
        self.value, self.pct = value, pct; self.update()

    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); w = self.width()
        f = QFont("Exo 2"); f.setPixelSize(13); p.setFont(f); p.setPen(QColor(theme.MUTED)); p.drawText(QRectF(0, 0, w, 20), Qt.AlignLeft | Qt.AlignVCenter, self.name)
        f = QFont("Jura"); f.setPixelSize(16); f.setBold(True); p.setFont(f); p.setPen(QColor(theme.TEXT)); p.drawText(QRectF(0, 0, w, 20), Qt.AlignRight | Qt.AlignVCenter, self.value)
        p.setPen(Qt.NoPen); n = 32; gap = w / n
        hot = QColor(theme.BAD if self.bad(self.pct) else theme.EMBER)
        for i in range(n):
            p.setBrush(hot if (i + .5) / n * 100 <= self.pct else QColor("#17303a")); p.drawRect(QRectF(i * gap, 26, gap - 2, 5))
        if self.hist is not None:
            y0, hh, step = 59, 20, w / (len(self.hist) - 1)
            p.setPen(QPen(QColor(theme.TIDE), 1.3)); p.setBrush(Qt.NoBrush)
            p.drawPolyline(QPolygonF([QPointF(i * step, y0 - v / 100 * hh) for i, v in enumerate(self.hist)]))


class SystemPanel(Panel):
    def __init__(self):
        self.cpu, self.mem, self.disk, self.bat = Meter("Процесор", True), Meter("Пам'ять"), Meter("Диск"), Meter("Батарея", bad=lambda v: v <= 15)
        super().__init__("Система", "sand", self.cpu, self.mem, self.disk, self.bat, spacing=8)
        self.bat.hide()
        self.t = QTimer(self, interval=1500, timeout=self.poll); self.n = 0

    def showEvent(self, e): self.poll(); self.t.start()
    def hideEvent(self, e): self.t.stop()

    def poll(self):
        if self.window().isMinimized():
            return
        try:
            if self.n % 20 == 0:
                d = shutil.disk_usage(sys.prefix); used = round(d.used / d.total * 100); self.disk.set(f"{d.free / 2 ** 30:.0f} ГБ вільно", used)
            c = winapi.cpu(); self.cpu.set(f"{c}%", c)
            m, total = winapi.memory(); self.mem.set(f"{m}% з {total} ГБ", m)
            b, ac = winapi.battery(); self.bat.setVisible(b is not None)
            if b is not None:
                self.bat.set(f"{b}%" + (", заряд" if ac else ""), b)
        except (winapi.NotSupported, OSError):
            pass
        self.n += 1
