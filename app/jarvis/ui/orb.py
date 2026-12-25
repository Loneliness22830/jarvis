"""Куля з частинок: головний індикатор стану. Рахується numpy, малюється одним зображенням."""
import math, time
import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget
from . import theme

EMBER, HOT, TIDE, FROST = (1.0, .46, .13), (1.0, .80, .52), (.10, .50, .62), (.42, .86, .98)
RED, DULL, ASH = (1.0, .28, .22), (.30, .42, .47), (.13, .22, .26)
# стан -> (колір ядра, колір гребенів, колір оболонки, оберти, жвавість, кадрів/с)
LOOK = {"idle": (EMBER, HOT, TIDE, .10, .12, 14), "off": (DULL, FROST, ASH, .05, .06, 10), "no_model": (DULL, FROST, ASH, .05, .06, 10),
        "loading": (EMBER, HOT, TIDE, .55, .25, 24), "listen": (TIDE, FROST, EMBER, .30, .35, 30), "capture": (TIDE, FROST, EMBER, .40, .45, 30),
        "busy": (EMBER, HOT, TIDE, 1.3, .30, 30), "speaking": (EMBER, HOT, TIDE, .30, .55, 30), "broken": (RED, HOT, ASH, .04, .08, 10)}


def _sphere(n):
    i = np.arange(n) + .5
    z = 1 - 2 * i / n
    a = math.pi * (1 + 5 ** .5) * i
    r = np.sqrt(1 - z * z)
    return np.stack([r * np.cos(a), z, r * np.sin(a)], 1).astype(np.float32)


class Cloud:
    """Самі частинки, без вікон: можна використати і для іконки."""

    def __init__(self, scale=1.0, seed=5):
        rng = np.random.default_rng(seed)
        self.core = _sphere(int(6200 * scale))
        self.shell = _sphere(int(6500 * scale))
        self.shell += rng.normal(0, .05, self.shell.shape).astype(np.float32)
        patches = np.sin(self.shell[:, 0] * 3.1 + 1) * np.sin(self.shell[:, 1] * 2.3 + .4) + np.sin(self.shell[:, 2] * 4.2) * .5
        self.shell_w = (np.clip(patches + .35, .05, 1.2) * rng.uniform(.2, 1, len(self.shell)) ** 2.5 * 1.7).astype(np.float32)
        self.shell_r = (1.60 + np.abs(rng.normal(0, .07, len(self.shell))) * rng.choice([-1, 1], len(self.shell))).astype(np.float32)
        self.core_w = (rng.uniform(.25, 1, len(self.core)) ** 1.6 * 1.25).astype(np.float32)
        self.look = [np.array(c, np.float32) for c in LOOK["loading"][:3]]
        self.angle, self.phase, self.energy = .6, 0.0, .2

    def step(self, state, level, dt):
        core, hot, shell, spin, life, _ = LOOK.get(state, LOOK["idle"])
        k = 1 - math.exp(-dt * 5)
        for cur, goal in zip(self.look, (core, hot, shell)):
            cur += (np.array(goal, np.float32) - cur) * k
        self.angle += dt * spin
        self.phase += dt * (1.2 + life * 5)
        self.energy += (life + level * 1.1 - self.energy) * min(1, dt * 12)

    def render(self, size):
        """-> зображення size×size, RGBA з домноженою прозорістю"""
        n, half = size, size / 2
        unit = half / 1.86
        ca, sa, ct, st = math.cos(self.angle), math.sin(self.angle), math.cos(.38), math.sin(.38)
        rot = np.array([[ca, 0, sa], [st * sa, ct, -st * ca], [-ct * sa, st, ct * ca]], np.float32).T
        t, e = self.phase, self.energy
        c = self.core
        wave = np.sin(c[:, 1] * 15 + np.sin(c[:, 0] * 3 + t * .6) * 1.8 + t * 1.7) * .62 + np.sin(c[:, 0] * 8 - t * 1.1 + c[:, 2] * 6) * .38       # хвилі голосу по поверхні
        p = (c * (1 + wave * (.012 + .075 * e))[:, None]) @ rot
        depth = (p[:, 2] + 1.1) / 2.2
        rim = 1 - np.abs(p[:, 2])
        ridge = np.clip(wave - .1, 0, 1) ** 1.5
        w = self.core_w * (.10 + .55 * np.clip(depth, 0, 1) ** 2 + .35 * np.clip(rim, 0, 1) ** 3) * (.55 + 1.5 * ridge) * (.8 + .5 * e)
        col = self.look[0] * (1 - ridge[:, None] * .8) + self.look[1] * (ridge[:, None] * (1.1 + e))
        q = (self.shell * self.shell_r[:, None] * (1 + .03 * e)) @ np.array([[math.cos(self.angle * .4), 0, math.sin(self.angle * .4)], [0, 1, 0],
                                                                          [-math.sin(self.angle * .4), 0, math.cos(self.angle * .4)]], np.float32).T
        lit = np.clip((q[:, 0] * .55 + q[:, 1] * .6) / 1.62, 0, 1) ** 2                                       # один край підсвічено кольором ядра
        qw = self.shell_w * (.25 + .5 * np.clip((q[:, 2] + 1.6) / 3.2, 0, 1)) * 1.25
        qcol = self.look[2] * (1 - lit[:, None]) + self.look[0] * lit[:, None] * 1.25
        xy = np.concatenate([p[:, :2], q[:, :2]]) * unit + half
        rgb = np.concatenate([col * w[:, None], qcol * qw[:, None]])
        # кожна частинка розподіляється між чотирма сусідніми пікселями: рух плавний, без тремтіння
        base = np.floor(xy).astype(np.int32)
        f = xy - base
        ok = (base[:, 0] > 0) & (base[:, 1] > 0) & (base[:, 0] < n - 2) & (base[:, 1] < n - 2)
        base, f, rgb = base[ok], f[ok], rgb[ok]
        at = base[:, 1] * n + base[:, 0]
        idx = np.concatenate([at, at + 1, at + n, at + n + 1])
        fx, fy = f[:, 0], f[:, 1]
        share = np.concatenate([(1 - fx) * (1 - fy), fx * (1 - fy), (1 - fx) * fy, fx * fy])
        m = max(24, n // 10)                                                                                  # сяйво рахуємо на дрібній сітці
        gi = (base[:, 1] * m // n) * m + (base[:, 0] * m // n)
        out = np.empty((n * n, 4), np.uint8)
        glow = np.empty((m, m, 4), np.uint8)
        big, gmax = [], []
        gain = 5.4 * (n / 560) ** .6
        for ch in range(3):
            big.append(np.bincount(idx, weights=np.tile(rgb[:, ch], 4) * share, minlength=n * n).astype(np.float32) * gain)
            g = np.bincount(gi, weights=rgb[:, ch], minlength=m * m).astype(np.float32).reshape(m, m)
            for _ in range(2):
                g = (np.roll(g, 1, 0) + np.roll(g, -1, 0) + 2 * g) / 4
                g = (np.roll(g, 1, 1) + np.roll(g, -1, 1) + 2 * g) / 4
            gmax.append(g * (m * m) / (len(self.core) + len(self.shell)) * (.17 + .12 * e))
        for ch in range(3):
            big[ch] = 1 - np.exp(-big[ch])                                                                    # яскраве не вибілюється, а насичується
            gmax[ch] = .75 * (1 - np.exp(-gmax[ch]))
        for ch in range(3):
            np.clip(big[ch] * 255, 0, 255, out=big[ch]); out[:, 2 - ch] = big[ch]
            glow[:, :, 2 - ch] = np.clip(gmax[ch] * 255, 0, 255)
        out[:, 3] = out[:, :3].max(1)
        glow[:, :, 3] = glow[:, :, :3].max(2)
        self._keep = (out, glow)
        F = QImage.Format_ARGB32_Premultiplied
        return QImage(out.data, n, n, n * 4, F), QImage(glow.data, m, m, m * 4, F)


class Orb(QWidget):
    clicked = Signal()

    def __init__(self, scale=1.0, rings=True):
        super().__init__()
        self.cloud, self.rings = Cloud(scale), rings
        self.state, self.level, self.last, self.notes = "loading", 0.0, time.time(), []
        self.img = None
        self.setMinimumSize(40, 40)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.timer = QTimer(self, timeout=self._tick)

    def set_state(self, s): self.state = s; self._pace()
    def set_level(self, v): self.level = max(self.level, v)
    def set_notes(self, notes): self.notes = notes; self.update()        # [(підпис, значення)]: виноски навколо кулі
    def showEvent(self, e): self.last = time.time(); self._pace()
    def hideEvent(self, e): self.timer.stop()
    def mousePressEvent(self, e): self.clicked.emit()

    def _pace(self):
        if self.isVisible():
            self.timer.start(1000 // LOOK.get(self.state, LOOK["idle"])[5])

    def _tick(self):
        if self.window().isMinimized():
            return
        now = time.time()
        if self.state in ("idle", "off", "no_model") and self.rings and not self.window().isActiveWindow() and now - self.last < .3:
            return                               # вікно позаду інших: оновлюємо зрідка, щоб не їсти процесор
        dt = min(.35, now - self.last); self.last = now
        self.cloud.step(self.state, self.level, dt)
        self.level *= math.exp(-dt * 7)
        self.img = None
        self.update()

    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        side = min(self.width() * (.90 if self.rings else 1), self.height())
        cx, cy = self.width() / 2, self.height() / 2
        box = QRectF(cx - side / 2, cy - side / 2, side, side)
        if self.rings:
            self._rings(p, cx, cy, side / 2)
        if self.img is None:
            self.img = self.cloud.render(int(min(760, max(40, side * self.devicePixelRatioF()))))
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        p.drawImage(box, self.img[1]); p.drawImage(box, self.img[0])
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        if self.rings and self.notes:
            self._callouts(p, cx, cy, side / 2)

    def _rings(self, p, cx, cy, r):
        line = QColor(theme.LINE)
        p.setBrush(Qt.NoBrush)
        turn = self.cloud.angle * 14
        for k, (rad, squash, tilt) in enumerate(((.985, 1, 0), (.99, .30, -18), (.93, .16, 24))):
            p.save(); p.translate(cx, cy); p.rotate(tilt)
            line.setAlpha(150 if k == 0 else 95); p.setPen(QPen(line, 1, Qt.DashLine if k == 2 else Qt.SolidLine))
            p.drawEllipse(QRectF(-r * rad, -r * rad * squash, 2 * r * rad, 2 * r * rad * squash))
            a = math.radians(turn * (1 + k * .6) + k * 130)
            p.setPen(Qt.NoPen); p.setBrush(QColor(theme.EMBER if k == 1 else theme.TIDE))
            p.drawEllipse(QPointF(math.cos(a) * r * rad, math.sin(a) * r * rad * squash), 2.6, 2.6); p.setBrush(Qt.NoBrush)
            p.restore()

    def _callouts(self, p, cx, cy, r):
        small, big = QFont("Exo 2"), QFont("Jura"); small.setPixelSize(12); big.setPixelSize(15); big.setBold(True)
        spots = ((-.62, -.62, -1), (.62, -.62, 1), (-.62, .66, -1), (.62, .66, 1))
        for (name, value), (dx, dy, side) in zip(self.notes, spots):
            y = cy + r * dy * 1.12
            edge = 132                                                       # підпис завжди вміщається біля краю
            x = max(cx + r * dx * 1.12, edge + 32) if side < 0 else min(cx + r * dx * 1.12, self.width() - edge - 32)
            tip = QPointF(cx + r * dx * .64, cy + r * dy * .62)
            p.setPen(QPen(QColor(theme.LINE), 1)); p.drawLine(tip, QPointF(x, y)); p.drawLine(QPointF(x, y), QPointF(x + side * 24, y))
            p.setPen(Qt.NoPen); p.setBrush(QColor(theme.EMBER)); p.drawEllipse(tip, 2.4, 2.4); p.setBrush(Qt.NoBrush)
            if self.width() < 470:
                continue
            al = Qt.AlignLeft if side > 0 else Qt.AlignRight
            left = x + 30 if side > 0 else 4
            width = self.width() - left - 4 if side > 0 else x - 34
            p.setFont(small); p.setPen(QColor(theme.MUTED)); p.drawText(QRectF(left, y - 19, width, 17), al | Qt.AlignVCenter, name)
            p.setFont(big); p.setPen(QColor(theme.TEXT)); p.drawText(QRectF(left, y - 1, width, 20), al | Qt.AlignVCenter, p.fontMetrics().elidedText(value, Qt.ElideRight, int(width)))
