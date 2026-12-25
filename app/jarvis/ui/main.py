import logging, threading, time
from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QPlainTextEdit, QComboBox, QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLineEdit, QMainWindow,
                               QMenu, QMessageBox, QProgressBar, QScrollArea, QSlider, QStackedWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)
from .. import engine, llm, localai, models, paths, updater, winapi
from ..actions import REGISTRY
from ..speech import VOICES
from ..uktext import MONTHS, WEEKDAYS
from . import theme
from .editor import CommandEditor
from .hud import Deck, Panel, SystemPanel
from .orb import Orb
from .widgets import STATES, KeyEdit, button, label, pretty_keys, row

log = logging.getLogger("jarvis.ui")


class Bus(QObject):
    """Переносить події з робочих потоків у вікно."""
    event = Signal(str, object)
    call = Signal(object)


class Page(QScrollArea):
    def __init__(self, title):
        super().__init__()
        self.setWidgetResizable(True)
        self.body = QWidget(); self.body.setObjectName("scroll")
        self.l = QVBoxLayout(self.body); self.l.setContentsMargins(16, 24, 28, 24); self.l.setSpacing(16)
        if title:
            self.l.addWidget(label(title, "h1"))
        self.setWidget(self.body)


class Home(QWidget):
    def __init__(self, win):
        super().__init__()
        self.setObjectName("page")
        self.win, self.a = win, win.a
        root = QHBoxLayout(self); root.setContentsMargins(10, 18, 18, 18); root.setSpacing(18)
        l = QVBoxLayout(); l.setSpacing(6); root.addLayout(l, 1)
        self.orb = Orb(); self.orb.setCursor(Qt.PointingHandCursor); self.orb.setToolTip("Клацни, щоб говорити"); self.orb.clicked.connect(self.a.activate)
        self.state = label("", "state"); self.state.setAlignment(Qt.AlignCenter)
        self.hint = label("", "muted", True); self.hint.setAlignment(Qt.AlignCenter)
        l.addWidget(self.orb, 1); l.addWidget(self.state); l.addWidget(self.hint)
        # перший запуск
        self.setup_text = label("", "", True)
        self.setup_text.setAlignment(Qt.AlignCenter)
        self.bar = QProgressBar(); self.bar.setTextVisible(False); self.bar.setRange(0, 1000); self.bar.hide()
        self.bar_text = label("", "muted"); self.bar_text.setAlignment(Qt.AlignCenter); self.bar_text.hide()
        self.get = button("", self.win.download_model, "primary"); self.later = button("Не зараз", self._later); self.stop = button("Зупинити", self.win.cancel_model); self.stop.hide()
        self.setup = Panel("Мовлення", "ember", self.setup_text, self.bar, self.bar_text, row(None, self.get, self.later, self.stop, None)); self.setup.hide()
        l.addWidget(self.setup)
        self.upd_text = label("", "", True); self.upd_text.setAlignment(Qt.AlignCenter); self.upd_notes = label("", "muted", True); self.upd_notes.setTextFormat(Qt.PlainText)
        self.upd = Panel("Оновлення", "moss", self.upd_text, self.upd_notes, row(None, button("Оновити", self.win.start_update, "primary"), button("Пізніше", lambda: self.upd.hide()), None)); self.upd.hide()
        l.addWidget(self.upd)
        self.ai_text = label("", "", True); self.ai_text.setAlignment(Qt.AlignCenter); self.ai_bar = QProgressBar(); self.ai_bar.setTextVisible(False); self.ai_bar.setRange(0, 1000)
        self.ai_get = button("Увімкнути", self._ai_on, "primary"); self.ai_more = button("Інші варіанти", lambda: self.win.show_talk()); self.ai_no = button("Не зараз", lambda: (self.a.update(ai_offer=False), self.offer())); self.ai_stop = button("Зупинити", lambda: self.win.ai_cancel.set())
        self.ai = Panel("Розмова", "tide", self.ai_text, self.ai_bar, row(None, self.ai_get, self.ai_more, self.ai_no, self.ai_stop, None)); self.ai.hide(); l.addWidget(self.ai)
        self.yes = button("Так", lambda: self._answer(True), "primary"); self.no = button("Ні", lambda: self._answer(False))
        self.ask = row(None, self.yes, self.no, None); self.ask.hide(); l.addWidget(self.ask)
        l.addSpacing(8)
        self.input = QLineEdit(); self.input.setObjectName("command"); self.input.setPlaceholderText("Або напиши тут"); self.input.returnPressed.connect(self._send)
        l.addWidget(self.input)
        # права колонка
        self.log_body = QWidget(); self.log_body.setObjectName("scroll"); self.log_l = QVBoxLayout(self.log_body); self.log_l.setContentsMargins(0, 0, 8, 0); self.log_l.setSpacing(3)
        name = self.a.settings.wake_names[0]
        self.empty = label(f"Тут з'являтиметься наша розмова.\n\nСпробуй сказати:\n«{name}, котра година?»\n«{name}, відкрий ютуб»\n«{name}, постав таймер на десять хвилин»", "muted", True)
        self.log_l.addWidget(self.empty); self.log_l.addStretch(1)
        self.area = QScrollArea(); self.area.setWidgetResizable(True); self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff); self.area.setWidget(self.log_body)
        self.area.verticalScrollBar().rangeChanged.connect(lambda _, m: self.area.verticalScrollBar().setValue(m))
        self.planned = label("", "", True); self.planned.setTextFormat(Qt.PlainText)
        side = QWidget(); side.setFixedWidth(316); sl = QVBoxLayout(side); sl.setContentsMargins(0, 0, 0, 0); sl.setSpacing(18)
        journal = Panel("Журнал", "tide"); journal.box.addWidget(self.area); sl.addWidget(journal, 1); sl.addWidget(Panel("Заплановано", "moss", self.planned))
        root.addWidget(side)
        self.last, self.live = "ще не було", None
        self.t = QTimer(self, interval=1000, timeout=self.refresh)

    def showEvent(self, e): self.refresh(); self.t.start()
    def hideEvent(self, e): self.t.stop()

    def refresh(self):
        """Лише справжні дані: усе, що видно навколо кулі, можна перевірити."""
        a = self.a
        mic = "немає доступу" if a.mic.failed else "слухає" if a.mic.stream else "вимкнено"
        ms = a.recognizer.ms if a.recognizer else 0
        rec = f"{ms} мс" if ms else {"no_model": "потрібна модель", "loading": "запускається", "broken": "помилка"}.get(a.base, "готове") if not a.engine else "готове"
        self.orb.set_notes([("Мікрофон", mic), ("Розпізнавання", rec), ("Остання команда", self.last), ("Розмова", self._mind_state())])
        out = []
        for i in a.scheduler.pending()[:4]:
            left = max(0, int(i["at"] - time.time()))
            if i["kind"] == "timer":
                out.append(f"{left // 3600}:{left % 3600 // 60:02}:{left % 60:02}  таймер" if left >= 3600 else f"{left // 60:02}:{left % 60:02}  таймер")
            else:
                out.append(time.strftime("%H:%M" if left < 72000 else "%d.%m %H:%M", time.localtime(i["at"])) + "  " + i["text"])
        text = "\n".join(out) or "Таймерів і нагадувань немає."
        if text != self.planned.text():
            self.planned.setText(text)

    def _mind_state(self):
        m = self.a.mind
        if m.kind == "off":
            return "вимкнено"
        if not m.ready():
            return "потрібен ключ" if m.kind != "local" else "потрібна модель"
        return "думає" if self.a.thinking else "вчиться" if m.studying else "готова" if m.kind != "local" or m.server else "відпочиває"

    def offer(self):
        """Пропонує завантажити те, чого бракує: розпізнавання обов'язкове, голоси за бажанням."""
        need = models.missing()
        if not self.win.loading:
            if "asr" in need:
                mb = sum(models.SIZES[k] for k in need) / 1e6
                self.setup_text.setText(f"Щоб розуміти українську й говорити природним голосом без інтернету, мені потрібні моделі мовлення. Вони завантажуються один раз: близько {round(mb, -1):.0f} МБ.")
                self.get.setText("Завантажити")
            elif need:
                self.setup_text.setText("Є природніші голоси, десять на вибір. Модель завантажується один раз: 129 МБ. Вибрати голос можна в налаштуваннях.")
                self.get.setText("Завантажити голоси")
            self.later.setVisible(need == ["voice"])
        self.setup.setVisible(self.win.loading or "asr" in need or need == ["voice"] and self.a.settings["voice_offer"])

        busy = self.win.ai_loading
        self.ai.setVisible(busy or not self.setup.isVisibleTo(self) and not self.upd.isVisibleTo(self) and not need and self.a.settings["ai"] == "off" and self.a.settings["ai_offer"])
        for w in (self.ai_bar, self.ai_stop):
            w.setVisible(busy)
        for w in (self.ai_get, self.ai_more, self.ai_no):
            w.setVisible(not busy)
        if not busy:
            self.ai_text.setText("Хочеш, щоб я відповідав на будь-які запитання і запам'ятовував важливе про тебе? Безкоштовна модель працює на цьому комп'ютері, без інтернету. Завантаження 3–5 ГБ, один раз.")

    def _ai_on(self):
        self.a.update(ai="local"); self.win.settings.talk.sync(); self.win.download_ai()

    def _later(self):
        self.a.update(voice_offer=False); self.offer()

    def _send(self):
        t = self.input.text().strip()
        if t:
            self.input.clear(); self.a.ask(t)

    def _answer(self, v):
        self.ask.hide(); self.a.answer(v)

    def stream(self, text):
        """Відповідь моделі дописується в той самий рядок журналу."""
        if self.live is None:
            self.live = self.add(text, False)
        else:
            self.live.setText(text)

    def settle(self, text, ok):
        t, self.live = self.live, None
        t.setText(text or t.text())
        if not ok:
            t.setObjectName("bad"); t.style().unpolish(t); t.style().polish(t)

    def whisper(self, text):
        self.add(text, False).setObjectName("muted")

    def add(self, text, mine, ok=True):
        self.empty.hide()
        stamp = time.strftime("%H:%M  ") if mine else ""
        t = label(stamp + text, "you" if mine else "" if ok else "bad", True); t.setTextFormat(Qt.PlainText); t.setTextInteractionFlags(Qt.TextSelectableByMouse)
        t.setContentsMargins(0, 8 if mine else 0, 0, 0)
        self.log_l.insertWidget(self.log_l.count() - 1, t)
        while self.log_l.count() > 62:           # назавжди розмову не зберігаємо
            self.log_l.takeAt(1).widget().deleteLater()
        return t

    def set_state(self, s):
        wake = self.a.settings["wake"]
        shown = "off" if s == "idle" and not wake else s
        self.orb.set_state(shown)
        name = self.a.settings.wake_names[0]
        self.state.setText(f"Чекаю на «{name}»" if shown == "idle" else STATES.get(shown, ""))
        keys = pretty_keys(self.a.settings["hotkey"])
        self.hint.setText({"idle": f"Скажи «{name}» або натисни {keys}", "off": f"Натисни {keys} або клацни на кулю", "listen": "Говори",
                           "capture": "Замовкни на мить, і я почну виконувати", "loading": "Завантажую модель у пам'ять", "speaking": f"{keys}, щоб перебити",
                           "no_model": "Голос запрацює після завантаження. Команди текстом працюють уже зараз."}.get(shown, ""))
        self.offer()
        self.ask.setVisible(bool(self.a.brain.waiting))
        self.refresh()


class Commands(QWidget):
    def __init__(self, win):
        super().__init__()
        self.setObjectName("page")
        self.win, self.a = win, win.a
        l = QVBoxLayout(self); l.setContentsMargins(16, 24, 28, 24); l.setSpacing(14)
        more = button("Ще", None, "flat"); menu = QMenu(more)
        menu.addAction("Зберегти мої команди у файл…", self._export); menu.addAction("Додати команди з файлу…", self._import); more.clicked.connect(lambda: menu.exec(more.mapToGlobal(more.rect().bottomLeft())))
        l.addWidget(row(label("Команди", "h1"), None, more, button("Нова команда", self.new, "primary")))
        self.search = QLineEdit(); self.search.setPlaceholderText("Пошук за назвою або фразою"); self.search.setClearButtonEnabled(True); self.search.textChanged.connect(self.filter)
        l.addWidget(self.search)
        self.tree = QTreeWidget(); self.tree.setColumnCount(3); self.tree.setHeaderLabels(["Команда", "Що казати", "Що зробить"]); self.tree.setRootIsDecorated(True)
        self.tree.setSelectionMode(QAbstractItemView.SingleSelection); self.tree.setColumnWidth(0, 250); self.tree.setColumnWidth(1, 250); self.tree.setIndentation(16)
        self.tree.itemDoubleClicked.connect(lambda i, _: self.edit()); self.tree.itemChanged.connect(self._toggled); self.tree.itemSelectionChanged.connect(self._sel)
        l.addWidget(self.tree, 1)
        self.b_edit = button("Змінити", self.edit); self.b_copy = button("Створити копію", self.copy); self.b_del = button("Видалити", self.delete); self.b_run = button("Виконати", self.run)
        l.addWidget(row(self.b_edit, self.b_copy, self.b_del, None, self.b_run))
        self.refresh()

    def refresh(self, select=None):
        opened = {self.tree.topLevelItem(i).data(0, Qt.UserRole + 1) for i in range(self.tree.topLevelItemCount()) if self.tree.topLevelItem(i).isExpanded()} or None
        self.tree.blockSignals(True); self.tree.clear()
        groups = {}
        for c in sorted(self.a.store.all(), key=lambda c: c["builtin"]):
            g = c["group"]
            if g not in groups:
                it = QTreeWidgetItem(self.tree, [g]); it.setData(0, Qt.UserRole + 1, g); f = it.font(0); f.setBold(True); it.setFont(0, f); it.setFirstColumnSpanned(True)
                it.setFlags(Qt.ItemIsEnabled); it.setExpanded(opened is None or g in opened or not c["builtin"]); groups[g] = it
            first = next(iter(c["phrases"]), "")
            it = QTreeWidgetItem(groups[g], [c["title"] + (" (змінено)" if c["modified"] else ""), pretty_phrase(first), ", ".join(REGISTRY[a["type"]]["label"] for a in c["actions"] if a.get("type") in REGISTRY) or "Відповісти"])
            it.setData(0, Qt.UserRole, c["id"]); it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable); it.setCheckState(0, Qt.Checked if c.get("enabled", True) else Qt.Unchecked)
            it.setToolTip(1, "\n".join(pretty_phrase(p, True) for p in c["phrases"])); it.setToolTip(0, "Зніми позначку, щоб вимкнути команду")
            if c["id"] == select:
                self.tree.setCurrentItem(it); groups[g].setExpanded(True)
        self.tree.blockSignals(False)
        self.filter(); self._sel()

    def filter(self):
        q = self.search.text().lower().strip()
        for i in range(self.tree.topLevelItemCount()):
            g = self.tree.topLevelItem(i); any_ = False
            for j in range(g.childCount()):
                c = g.child(j); hit = not q or q in (c.text(0) + " " + c.toolTip(1) + " " + g.text(0)).lower()
                c.setHidden(not hit); any_ |= hit
            g.setHidden(not any_)
            if q and any_:
                g.setExpanded(True)

    def current(self):
        it = self.tree.currentItem()
        return self.a.store.get(it.data(0, Qt.UserRole)) if it and it.isSelected() and it.data(0, Qt.UserRole) else None

    def _sel(self):
        c = self.current()
        for b in (self.b_edit, self.b_copy, self.b_run):
            b.setEnabled(bool(c))
        self.b_del.setText("Повернути як було" if c and c["builtin"] else "Видалити")
        self.b_del.setEnabled(bool(c) and (not c["builtin"] or c["modified"]))

    def _toggled(self, it, col):
        cid = it.data(0, Qt.UserRole)
        if cid and col == 0:
            self.a.store.set_enabled(cid, it.checkState(0) == Qt.Checked); self.a.brain.reload()

    def _open(self, cmd):
        d = CommandEditor(self.window(), self.a, cmd)
        if d.exec() == QDialog.Accepted:
            self.refresh(d.cmd["id"])

    def new(self): self._open(None)

    def edit(self):
        if c := self.current():
            self._open(c)

    def copy(self):
        if c := self.current():
            c = {k: v for k, v in c.items() if k not in ("id", "builtin", "modified")}
            self._open({**c, "title": c["title"] + ", копія", "group": "Мої команди"})

    def run(self):
        c = self.current()
        if c and any("{" in p for p in c["phrases"][:1]):
            self.edit()
        elif c:
            self.a.brain.waiting = None
            if c.get("confirm") and QMessageBox.question(self, c["title"], c.get("question") or f"{c['title']}?") != QMessageBox.Yes:
                return
            self.a.run(c)

    def delete(self):
        c = self.current()
        if not c:
            return
        if c["builtin"]:
            self.a.store.reset(c["id"])
        elif QMessageBox.question(self, "Видалити команду", f"Видалити «{c['title']}»? Повернути її не можна.") == QMessageBox.Yes:
            self.a.store.delete(c["id"])
        else:
            return
        self.a.brain.reload(); self.refresh(c["id"])

    def _export(self):
        f, _ = QFileDialog.getSaveFileName(self, "Зберегти мої команди", "Команди Jarvis.json", "Команди (*.json)")
        if f:
            from pathlib import Path
            self.a.store.export(Path(f))

    def _import(self):
        f, _ = QFileDialog.getOpenFileName(self, "Додати команди", "", "Команди (*.json)")
        if not f or QMessageBox.question(self, "Додати команди", "Команди з файлу можуть запускати програми на цьому комп'ютері. Додати їх, лише якщо довіряєш автору?") != QMessageBox.Yes:
            return
        from pathlib import Path
        try:
            n = self.a.store.import_(Path(f))
        except (ValueError, OSError, KeyError, AttributeError):
            QMessageBox.warning(self, "Не вийшло", "Це не файл команд Jarvis або він пошкоджений.")
            return
        self.a.brain.reload(); self.refresh()
        QMessageBox.information(self, "Готово", f"Додано команд: {n}.")


def pretty_phrase(p, full=False):
    """'(відкрий|запусти) {програма}' -> 'відкрий …програма…'"""
    from ..matcher import expand
    es = expand(p)
    f = lambda e: e.replace("{", "‹").replace("}", "›")
    return " / ".join(map(f, es[:6])) + (" / …" if len(es) > 6 else "") if full else f(es[0])


class MemoryPage(QWidget):
    """Усе, що Джарвіс знає про людину. Нічого прихованого: видно, можна виправити чи стерти."""

    def __init__(self, win):
        super().__init__()
        self.setObjectName("page")
        self.win, self.a = win, win.a
        l = QVBoxLayout(self); l.setContentsMargins(16, 24, 28, 24); l.setSpacing(14)
        self.on = QCheckBox("Запам'ятовувати нове з розмов"); self.on.setChecked(self.a.settings["ai_memory"]); self.on.toggled.connect(lambda v: self.a.update(ai_memory=v))
        l.addWidget(row(label("Пам'ять", "h1"), None, self.on))
        l.addWidget(label("Після розмови я перечитую її й записую важливе про тебе. Файли лежать на цьому комп'ютері. Якщо розмовляєш через сервіс в інтернеті, доречні записи надсилаються йому разом із запитанням.", "muted", True))
        self.tree = QTreeWidget(); self.tree.setColumnCount(3); self.tree.setHeaderLabels(["Що я знаю", "Звідки", "Коли"]); self.tree.setRootIsDecorated(True); self.tree.setIndentation(16)
        self.tree.setColumnWidth(0, 560); self.tree.setColumnWidth(1, 130); self.tree.itemChanged.connect(self._changed); self.tree.itemSelectionChanged.connect(self._sel)
        l.addWidget(self.tree, 1)
        self.input = QLineEdit(); self.input.setPlaceholderText("Додай сам, наприклад: Люблю каву без цукру"); self.input.returnPressed.connect(self._add)
        l.addWidget(row(self.input, button("Запам'ятати", self._add)))
        self.b_del = button("Забути вибране", self._delete); self.count = label("", "muted")
        l.addWidget(row(self.b_del, None, self.count, button("Стерти розмови", self._wipe_talks), button("Забути все", self._wipe)))
        self.refresh()

    def showEvent(self, e): self.refresh()

    def refresh(self):
        m = self.a.mind.memory
        self.tree.blockSignals(True); self.tree.clear()
        for title, items, text, src in (("Про тебе", m.facts, lambda f: f["text"], lambda f: f.get("from", "")), ("Твої формулювання команд", m.phrases, lambda p: f"«{p['said']}» це «{p['does']}»", lambda p: "навчився")):
            g = QTreeWidgetItem(self.tree, [f"{title}: {len(items)}"]); g.setFlags(Qt.ItemIsEnabled); f = g.font(0); f.setBold(True); g.setFont(0, f); g.setFirstColumnSpanned(True); g.setExpanded(True)
            for i in reversed(items):
                it = QTreeWidgetItem(g, [text(i), src(i), time.strftime("%d.%m.%Y", time.localtime(i["at"]))]); it.setData(0, Qt.UserRole, i["id"])
                it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | (Qt.ItemIsEditable if items is m.facts else Qt.NoItemFlags)); it.setToolTip(0, "Двічі клацни, щоб виправити" if items is m.facts else "")
            if not items:
                hint = "Поки порожньо. Розкажи щось про себе в розмові або додай сам нижче." if items is m.facts else "Скажи, наприклад: «коли я кажу тиша в залі, роби вимкни звук»."
                it = QTreeWidgetItem(g, [hint]); it.setFlags(Qt.ItemIsEnabled); it.setFirstColumnSpanned(True); it.setForeground(0, QColor(theme.MUTED))
        self.tree.blockSignals(False)
        self.count.setText(f"Збережених реплік: {len(m.talks)}")
        self._sel()

    def _sel(self):
        self.b_del.setEnabled(bool(self.tree.selectedItems()))

    def _changed(self, it, col):
        if col == 0 and it.data(0, Qt.UserRole):
            self.a.mind.memory.change(it.data(0, Qt.UserRole), it.text(0)); self.a.mind.chat.prompt = None

    def _add(self):
        t = self.input.text().strip()
        if t and self.a.mind.memory.add(t, "записано тобою"):
            self.input.clear(); self.a.mind.chat.prompt = None; self.refresh()
        elif t:
            QMessageBox.information(self, "Не записав", "Таке вже є в пам'яті, або схоже на пароль чи номер картки. Їх я не зберігаю.")

    def _delete(self):
        for it in self.tree.selectedItems():
            i = it.data(0, Qt.UserRole)
            self.a.mind.memory.remove(i); self.a.mind.memory.unlearn(i)
        self.a.mind.chat.reset(); self.refresh()

    def _wipe(self):
        if QMessageBox.question(self, "Забути все", "Стерти все, що я про тебе знаю, вивчені формулювання та минулі розмови? Повернути їх не можна.") == QMessageBox.Yes:
            self.a.mind.forget(); self.refresh()

    def _wipe_talks(self):
        if QMessageBox.question(self, "Стерти розмови", "Стерти всі минулі розмови? Те, що записано вище, залишиться.") == QMessageBox.Yes:
            self.a.mind.forget(talks_only=True); self.refresh()


AI_KINDS = [("off", "Вимкнено, лише команди"), ("local", "На цьому комп'ютері: безкоштовно і приватно"), ("claude", "Claude через інтернет: значно розумніший, платний"),
            ("gemini", "Google Gemini через інтернет"), ("other", "Інший сервіс, сумісний з OpenAI")]
AI_NOTES = {"claude": "Оплата за використання, з окремого рахунку розробника, не з підписки Claude. Одна відповідь зазвичай коштує частку цента. Текст розмови й доречні нотатки про тебе надсилаються до Anthropic. Звук не надсилається.",
            "gemini": "Є безкоштовний тариф з обмеженнями. На ньому Google може використовувати твої тексти для своїх продуктів, і їх можуть переглядати люди. Звук не надсилається.",
            "other": "Адреса має закінчуватися на /v1. Підійде і Ollama чи LM Studio: http://127.0.0.1:11434/v1. Текст розмови й доречні нотатки надсилаються туди."}


class TalkPanel(Panel):
    tested = Signal(str, bool)

    def __init__(self, page):
        self.page, self.win, self.a = page, page.win, page.a
        s = self.a.settings
        self.kind = page._combo(AI_KINDS, s["ai"], self._kind)
        self.size_ = page._combo([("", "Підібрати самому"), ("medium", "Більша, 5,2 ГБ: розумніша, від 12 ГБ пам'яті"), ("small", "Менша, 3,3 ГБ: швидша, але простіша")], s["ai_size"], self._size)
        self.dev = page._combo([("auto", "Відеокарта, якщо вона є"), ("cpu", "Лише процесор")], s["ai_device"], lambda v: self.a.update(ai_device=v))
        self.status = label("", "muted", True); self.bar = QProgressBar(); self.bar.setTextVisible(False); self.bar.setRange(0, 1000)
        self.get = button("Завантажити", lambda: self.win.download_ai(), "primary"); self.halt = button("Зупинити", lambda: self.win.ai_cancel.set())
        self.local = QWidget(); ll = QVBoxLayout(self.local); ll.setContentsMargins(0, 0, 0, 0); ll.setSpacing(12)
        for w in (page._grid(("Модель", self.size_), ("Обчислює", self.dev)), self.status, self.bar, row(self.get, self.halt, None)):
            ll.addWidget(w)
        self.note = label("", "muted", True)
        self.key = QLineEdit(); self.key.setEchoMode(QLineEdit.Password); self.key.editingFinished.connect(self._save_key)
        self.model = QLineEdit(); self.model.editingFinished.connect(self._save_model); self.base = QLineEdit(s["ai_base"]); self.base.setPlaceholderText("https://…/v1"); self.base.editingFinished.connect(lambda: self.a.update(ai_base=self.base.text().strip()))
        self.base_label = label("Адреса", "muted"); self.link = button("Де взяти ключ", self._link); self.try_ = button("Перевірити", self._test); self.result = label("", "muted", True)
        self.cloud = QWidget(); cl = QVBoxLayout(self.cloud); cl.setContentsMargins(0, 0, 0, 0); cl.setSpacing(12)
        g = page._grid(("Ключ", self.key), ("Модель", self.model)); g.layout().addWidget(self.base_label, 2, 0); g.layout().addWidget(self.base, 2, 1)
        for w in (self.note, g, row(self.try_, self.link, None), self.result):
            cl.addWidget(w)
        self.style_ = QPlainTextEdit(s["ai_style"]); self.style_.setFixedHeight(64); self.style_.setPlaceholderText("Як мені поводитися? Наприклад: жартуй частіше, відповідай одним реченням")
        self.style_timer = QTimer(singleShot=True, interval=1500, timeout=lambda: self.a.update(ai_style=self.style_.toPlainText().strip())); self.style_.textChanged.connect(self.style_timer.start)
        self.rest = QWidget(); rl = QVBoxLayout(self.rest); rl.setContentsMargins(0, 0, 0, 0); rl.setSpacing(12)
        for w in (page._grid(("Характер", self.style_)), page._check("Після відповіді слухати далі без імені", s["follow_up"], lambda v: self.a.update(follow_up=v))):
            rl.addWidget(w)
        super().__init__("Розмова", "tide", self.kind, self.local, self.cloud, self.rest, spacing=12)
        self.tested.connect(self._tested)
        self.sync()

    def _kind(self, v):
        self.a.update(ai=v, ai_offer=False); self.result.clear(); self.sync(); self.win.home.offer()

    def _size(self, v):
        self.a.update(ai_size=v); self.sync()

    def _link(self):
        QDesktopServices.openUrl(QUrl(llm.SERVICES[self.a.settings["ai"]]["keys"]))

    def _save_key(self):
        k = self.key.text().strip()
        if k:
            try:
                self.a.mind.keys.put(self.a.settings["ai"], k)
            except OSError as e:
                self._tested(str(e), False); return
            self.key.clear(); self.sync()

    def _save_model(self):
        k = self.a.settings["ai"]; m = {**self.a.settings["ai_model"], k: self.model.text().strip()}
        if m != self.a.settings["ai_model"] and self.model.text().strip() != llm.SERVICES.get(k, {}).get("model"):
            self.a.update(ai_model=m)

    def _test(self):
        self._save_key(); self._save_model(); self.result.setText("Питаю…"); self.try_.setEnabled(False)

        def go():
            try:
                self.tested.emit("Працює. Відповідь: " + llm.ask(self.a.mind.cloud(), "Відповідай українською одним коротким реченням.", "Привітайся.", max_tokens=100, timeout=30)[:200], True)
            except llm.LLMError as e:
                self.tested.emit(f"{e}.", False)
            except Exception as e:
                log.exception("ai test"); self.tested.emit(f"Не вийшло: {e}", False)
        threading.Thread(target=go, daemon=True).start()

    def _tested(self, text, ok):
        self.try_.setEnabled(True); self.result.setObjectName("good" if ok else "bad"); self.result.setText(text); self.result.style().unpolish(self.result); self.result.style().polish(self.result)

    def sync(self):
        s, busy = self.a.settings, self.win.ai_loading
        k = s["ai"]
        self.kind.blockSignals(True); self.kind.setCurrentIndex(self.kind.findData(k)); self.kind.blockSignals(False)
        self.local.setVisible(k == "local"); self.cloud.setVisible(k in llm.SERVICES); self.rest.setVisible(k != "off")
        if k == "local":
            have, want = localai.any_installed(), s["ai_size"]
            done = bool(have) and want in ("", have)
            self.bar.setVisible(busy); self.halt.setVisible(busy); self.get.setVisible(not busy and not done)
            if not busy:
                self.status.setText(f"Готово, працює {localai.MODELS[have]['name']}." if done else "Модель завантажується один раз і далі працює без інтернету." + (" Попередню я видалю." if have else ""))
        if k in llm.SERVICES:
            v = llm.SERVICES[k]
            self.note.setText(AI_NOTES[k]); self.key.setPlaceholderText("збережено, встав новий, щоб замінити" if self.a.mind.keys.get(k) else "встав ключ сюди" + (", якщо він потрібен" if k == "other" else ""))
            self.model.setText(s["ai_model"].get(k) or v["model"]); self.link.setVisible(bool(v["keys"])); self.base.setVisible(k == "other"); self.base_label.setVisible(k == "other")

    def progress(self, stage, d, t):
        text = {"engine": "Готую рушій", "model": f"Завантажено {d / 1e9:.2f} з {t / 1e9:.1f} ГБ".replace(".", ","), "check": "Перевіряю файл", "tune": "Підбираю найшвидший режим, це до хвилини"}[stage]
        self.bar.setValue(int(d / t * 1000) if t else 0); self.status.setText(text + ".")


class SettingsPage(Page):
    def __init__(self, win):
        super().__init__("Налаштування")
        self.win, self.a = win, win.a
        s = self.a.settings
        self.wake = self._check("Відгукуватися на ім'я", s["wake"], lambda v: self.a.update(wake=v))
        self.name = QLineEdit(s["wake_name"]); self.name.editingFinished.connect(lambda: self.a.update(wake_name=self.name.text().strip() or "Джарвіс") or win.home.set_state(self.a.state))
        self.key = KeyEdit(s["hotkey"], True); self.key.changed.connect(self._key)
        self.key_msg = label("", "bad", True); self.key_msg.hide()
        self.match = self._combo([("strict", "Точно: менше хибних спрацювань"), ("normal", "Звичайно"), ("loose", "Поблажливо: якщо часто не розуміє")], s["match"], lambda v: self.a.update(match=v))
        self._section("Як мене покликати", "ember", self.wake, self._grid(("Ім'я", self.name), ("Гаряча клавіша", self.key), ("Розпізнавання фраз", self.match)), self.key_msg,
                      label("Мовлення розпізнається тут, на твоєму комп'ютері: звук не записується й нікуди не надсилається. Якщо вимкнути ім'я, мікрофон вмикатиметься тільки від клавіші.", "muted", True))
        self.talk = TalkPanel(self); self.l.addWidget(self.talk)
        self.mic = self._combo([("", "Типовий мікрофон Windows")] + [(n, n) for n in engine.input_devices()], s["mic"], lambda v: self.a.update(mic=v))
        self.mic_msg = label("", "bad", True); self.mic_msg.hide()
        self._section("Мікрофон", "tide", self.mic, self.mic_msg, row(button("Дозволи мікрофона у Windows", lambda: self._open("ms-settings:privacy-microphone")), None))
        self.voice_on = self._check("Відповідати голосом", s["voice_on"], lambda v: self.a.update(voice_on=v))
        self.voice = self._combo([(k, t) for k, _, t, _ in VOICES], s["voice"], self._voice)
        self.voice_msg = label("Для цього голосу потрібна модель на 129 МБ. Поки її немає, говорить простий голос.", "muted", True)
        self.voice_get = row(button("Завантажити голоси", self._get_voice), None)
        self.speed = self._slider(70, 150, s["speed"] * 100, lambda v: self.a.update(speed=v / 100)); self.vol = self._slider(10, 100, s["volume"] * 100, lambda v: self.a.update(volume=v / 100))
        self.address = QLineEdit(s["address"]); self.address.setPlaceholderText("порожньо = ніяк"); self.address.editingFinished.connect(lambda: self.a.update(address=self.address.text().strip()))
        self._section("Голос", "moss", self.voice_on, self._grid(("Хто говорить", self.voice), ("Швидкість", self.speed), ("Гучність", self.vol), ("Звертатися до мене", self.address)), self.voice_msg, self.voice_get,
                      row(button("Послухати", lambda: self.a.say("Вітаю. Так я звучатиму.")), None),
                      self._check("Звукові сигнали", s["sounds"], lambda v: self.a.update(sounds=v)), self._check("Панель унизу екрана, коли слухаю", s["overlay"], lambda v: self.a.update(overlay=v)))
        self.city = QLineEdit(s["city"]); self.city.editingFinished.connect(lambda: self.a.update(city=self.city.text().strip() or "Київ"))
        self._section("Загальне", "sand", self._grid(("Місто для погоди", self.city)), self._check("Запускати разом із Windows", winapi.autostart(), winapi.autostart))
        self.l.addStretch(1); self.sync_voice()

    def _voice(self, v):
        self.a.update(voice=v); self.sync_voice()

    def _get_voice(self):
        self.a.update(voice_offer=True); self.win.go(0); self.win.download_model()

    def sync_voice(self):
        cur = self.a.settings["voice"]
        self.voice.blockSignals(True); self.voice.setCurrentIndex(max(0, self.voice.findData(cur))); self.voice.blockSignals(False)
        lack = not models.voice_ready() and next(k for v, _, _, k in VOICES if v == self.voice.currentData()) == "new"
        self.voice_msg.setVisible(lack); self.voice_get.setVisible(lack)

    def _section(self, title, tone, *items): self.l.addWidget(Panel(title, tone, *items, spacing=12))

    def _grid(self, *rows):
        w = QWidget(); g = QGridLayout(w); g.setContentsMargins(0, 0, 0, 0); g.setHorizontalSpacing(18); g.setVerticalSpacing(10); g.setColumnStretch(1, 1); g.setColumnMinimumWidth(0, 170)
        for i, (t, x) in enumerate(rows):
            g.addWidget(label(t, "muted"), i, 0); g.addWidget(x, i, 1)
        return w

    def _check(self, text, on, fn):
        c = QCheckBox(text); c.setChecked(bool(on)); c.toggled.connect(fn); return c

    def _combo(self, items, cur, fn):
        c = QComboBox(); c.wheelEvent = lambda e: e.ignore()
        for v, t in items:
            c.addItem(t, v)
        i = c.findData(cur)
        if i < 0:
            c.addItem(f"{cur} (не під'єднано)", cur); i = c.count() - 1
        c.setCurrentIndex(i); c.currentIndexChanged.connect(lambda _: fn(c.currentData())); return c

    def _slider(self, lo, hi, v, fn):
        s = QSlider(Qt.Horizontal); s.setRange(lo, hi); s.setValue(int(v)); s.wheelEvent = lambda e: e.ignore(); s.sliderReleased.connect(lambda: fn(s.value()))
        s.valueChanged.connect(lambda x: None if s.isSliderDown() else fn(x)); return s

    def _open(self, uri):
        try:
            winapi.shell_open(uri)
        except Exception as e:
            log.warning("%s", e)

    def _key(self, combo):
        err = self.a.update(hotkey=combo)
        self.show_key_error(err)
        self.win.home.set_state(self.a.state)

    def show_key_error(self, err):
        self.key_msg.setText(err or ""); self.key_msg.setVisible(bool(err))

    def show_mic_error(self, err):
        self.mic_msg.setText(err); self.mic_msg.setVisible(bool(err))


class UpdatesPage(Page):
    done = Signal(object, object)
    prog = Signal(int, int)

    def __init__(self, win):
        super().__init__("Оновлення")
        self.win, self.a, self.info, self.busy = win, win.a, None, False
        self.done.connect(self._done); self.prog.connect(self._prog)
        self.msg = label(f"Встановлено версію {self.a.version}.", "", True)
        self.notes = label("", "muted", True); self.notes.setTextFormat(Qt.PlainText); self.notes.hide()
        self.bar = QProgressBar(); self.bar.setTextVisible(False); self.bar.hide()
        self.b = button("Перевірити оновлення", self.check, "primary"); self.page = button("Відкрити на GitHub", self._page); self.page.hide()
        self.l.addWidget(Panel("Версія", "ember", self.msg, self.notes, self.bar, row(self.b, self.page, None), spacing=12))
        self.repo = QLineEdit(self.a.settings["repo"]); self.repo.setPlaceholderText(self.a.built_repo or "власник/назва або посилання"); self.repo.editingFinished.connect(self._repo)
        self.repo_msg = label("", "bad", True); self.repo_msg.hide()
        auto = QCheckBox("Перевіряти під час запуску"); auto.setChecked(self.a.settings["auto_update"]); auto.toggled.connect(lambda v: self.a.update(auto_update=v))
        self.l.addWidget(Panel("Звідки брати оновлення", "tide", label("Репозиторій на GitHub, у якому виходять нові версії. Він має бути публічним.", "muted", True), self.repo, self.repo_msg, auto))
        self.l.addWidget(Panel("Якщо щось пішло не так", "sand", label("У журналі записано, що я почув і яка команда спрацювала. Звук не записується.", "muted", True), row(button("Відкрити журнал", self._log), None)))
        self.l.addStretch(1)

    def _repo(self):
        t = self.repo.text().strip(); ok = not t or updater.parse_repo(t)
        self.repo_msg.setText("" if ok else "Не схоже на репозиторій GitHub. Приклад: ivan/jarvis"); self.repo_msg.setVisible(not ok)
        if ok:
            self.a.update(repo=updater.parse_repo(t) if t else "")

    def _page(self):
        if self.info and self.info["page"].startswith("https://github.com/"):
            QDesktopServices.openUrl(QUrl(self.info["page"]))

    def _log(self):
        try:
            winapi.shell_open(str(paths.LOG))
        except Exception as e:
            log.warning("%s", e)

    def _work(self, fn, quiet=False):
        self.busy = True; self.b.setEnabled(False)

        def go():
            try:
                r = fn()
            except updater.UpdateError as e:
                r = e
            except Exception as e:
                log.exception("update"); r = updater.UpdateError(f"Щось пішло не так: {e}")
            self.done.emit(r, quiet)
        threading.Thread(target=go, daemon=True).start()

    def check(self, quiet=False):
        if self.busy:
            return
        if self.info and not quiet:
            return self._download()
        if not self.a.repo:
            if not quiet:
                self.msg.setText("Спершу вкажи нижче репозиторій, звідки брати оновлення."); self.repo.setFocus()
            return
        self.msg.setText("Перевіряю…"); self._work(lambda: ("check", updater.check(self.a.repo, self.a.version)), quiet)

    def _download(self):
        self.msg.setText(f"Завантажую версію {self.info['version']}…"); self.bar.setRange(0, 1000); self.bar.setValue(0); self.bar.show()
        self._work(lambda: ("file", updater.download(self.info, self.prog.emit)))

    def _prog(self, d, t): self.bar.setValue(int(d / t * 1000) if t else 0)

    def _done(self, r, quiet):
        self.busy = False; self.b.setEnabled(True); self.bar.hide()
        if isinstance(r, updater.UpdateError):
            self.msg.setText(f"Встановлено версію {self.a.version}. {r}." if quiet else f"{r}.")
            return
        kind, v = r
        if kind == "check":
            self.info = v
            if v:
                self.msg.setText(f"Є нова версія {v['version']}. Зараз встановлено {self.a.version}."); self.notes.setText(v["notes"][:1500]); self.notes.setVisible(bool(v["notes"]))
                self.b.setText("Оновити"); self.page.show(); self.win.update_found(v)
            else:
                self.msg.setText(f"Встановлено останню версію, {self.a.version}.")
        else:
            try:
                updater.install(v)
            except Exception as e:
                self.msg.setText(f"Не вдалося запустити оновлення: {e}")
                return
            self.msg.setText("Встановлюю. Jarvis зараз закриється і відкриється вже оновленим.")
            QTimer.singleShot(800, self.win.quit)


class MainWindow(QMainWindow):
    model_prog = Signal(str, object, object)
    model_done = Signal(object)
    model_ready = Signal(str)
    ai_prog = Signal(str, object, object)
    ai_done = Signal(object, str, str)

    def __init__(self, assistant, icon, quit_fn):
        super().__init__()
        self.a, self.quit, self.loading = assistant, quit_fn, False
        self.offered, self.on_update = "", lambda version: None
        self.ai_loading, self.ai_cancel = False, threading.Event()
        self.setWindowTitle("Jarvis"); self.setWindowIcon(icon); self.resize(1240, 780); self.setMinimumSize(980, 640)
        self.home, self.commands, self.memory, self.settings, self.updates = Home(self), Commands(self), MemoryPage(self), SettingsPage(self), UpdatesPage(self)
        self.stack = QStackedWidget()
        side = QWidget(); side.setFixedWidth(248); sl = QVBoxLayout(side); sl.setContentsMargins(18, 18, 8, 18); sl.setSpacing(2)
        sl.addWidget(label("JARVIS", "word")); v = label(f"Версія {self.a.version}", "muted"); sl.addWidget(v); sl.addSpacing(18)
        self.nav = QButtonGroup(self)
        for i, (t, p) in enumerate((("Пульт", self.home), ("Команди", self.commands), ("Пам'ять", self.memory), ("Налаштування", self.settings), ("Оновлення", self.updates))):
            b = button(t, lambda i=i: self.go(i), "nav"); b.setCheckable(True); b.setFocusPolicy(Qt.TabFocus); self.nav.addButton(b, i); sl.addWidget(b); self.stack.addWidget(p)
        sl.addStretch(1)
        self.clock, self.date = label("", "clock"), label("", "muted")
        sl.addWidget(self.clock); sl.addWidget(self.date); sl.addSpacing(16); sl.addWidget(SystemPanel())
        self.tick = QTimer(self, interval=1000, timeout=self._clock); self.tick.start(); self._clock()
        root = Deck(); rl = QHBoxLayout(root); rl.setContentsMargins(0, 0, 0, 0); rl.setSpacing(0); rl.addWidget(side); rl.addWidget(self.stack, 1)
        self.setCentralWidget(root); self.go(0); self.home.input.setFocus()
        self.model_prog.connect(self._mprog); self.model_done.connect(self._mdone); self.model_ready.connect(self._mready); self.ai_prog.connect(self._aprog); self.ai_done.connect(self._adone); self.cancelled = threading.Event()

    def go(self, i):
        self.nav.button(i).setChecked(True); self.stack.setCurrentIndex(i)

    def _clock(self):
        n = time.localtime(); hm = time.strftime("%H:%M", n)
        if hm != self.clock.text():
            self.clock.setText(hm); self.date.setText(f"{WEEKDAYS[n.tm_wday].capitalize()}, {n.tm_mday} {MONTHS[n.tm_mon]}")

    def showEvent(self, e):
        winapi.dark_title(int(self.winId())); super().showEvent(e)

    def front(self):
        self.showNormal() if self.isMinimized() else self.show()
        self.raise_(); self.activateWindow()

    def update_found(self, v):
        """Викликається після кожної перевірки, але про ту саму версію нагадуємо лише раз."""
        if v["version"] == self.offered:
            return
        self.offered = v["version"]
        self.nav.button(4).setText("Оновлення  •")
        self.home.upd_text.setText(f"Вийшла версія {v['version']}. Твої налаштування й команди збережуться.")
        notes = v["notes"].strip().replace("\r", ""); notes = notes if len(notes) < 400 else notes[:397] + "…"
        self.home.upd_notes.setText(notes); self.home.upd_notes.setVisible(bool(notes)); self.home.upd.show()
        self.on_update(v["version"])

    def start_update(self):
        self.home.upd.hide(); self.go(4); self.updates.check()

    # ----- розмова -----
    def show_talk(self):
        self.go(3); self.settings.ensureWidgetVisible(self.settings.talk, 0, 40)

    def download_ai(self):
        if self.ai_loading:
            return
        self.ai_loading = True; self.ai_cancel.clear(); self._aprog("engine", 0, 1); self.settings.talk.sync(); self.home.offer()
        want, last = self.a.settings["ai_size"], [None]

        def prog(stage, d, t):
            now = (stage, int(d / t * 1000) if t else 0)
            if now != last[0]:
                last[0] = now; self.ai_prog.emit(stage, d, t)

        def go():
            try:
                self.a.mind.restart()
                size = localai.install(want, prog, self.ai_cancel.is_set)
                dev = localai.fastest(size, prog) if self.a.settings["ai_device"] == "auto" else self.a.settings["ai_device"]
                self.ai_done.emit(None, size, dev)
            except models.Cancelled:
                self.ai_done.emit("Зупинено. Продовжу з того самого місця.", "", "")
            except Exception as e:
                log.exception("ai"); self.ai_done.emit(f"Не вийшло завантажити: {e}. Перевір інтернет і спробуй ще раз.", "", "")
        threading.Thread(target=go, daemon=True, name="ai-model").start()

    def _aprog(self, stage, d, t):
        self.settings.talk.progress(stage, d, t); self.home.ai_text.setText(self.settings.talk.status.text() + " Вікно можна згорнути."); self.home.ai_bar.setValue(self.settings.talk.bar.value())

    def _adone(self, err, size, dev):
        self.ai_loading = False
        if not err:
            self.a.update(ai="local", ai_size=size, ai_device=dev, ai_offer=False)
            self.home.whisper("Тепер можеш питати мене про що завгодно. Перед першою відповіддю подумаю трохи довше.")
            QTimer.singleShot(1500, self.a.mind.wake)
        self.settings.talk.sync(); self.home.offer()
        if err:
            self.settings.talk.status.setText(err); self.home.whisper(err)

    # ----- моделі -----
    def download_model(self):
        if self.loading:
            return
        self.loading = True; self.cancelled.clear(); h = self.home
        h.later.hide(); h.get.hide(); h.stop.show(); h.bar.show(); h.bar_text.show(); h.bar.setValue(0); h.bar_text.setText("З'єднуюся…"); h.setup_text.setText("Можна згорнути вікно, я продовжу.")
        h.offer()
        last = [None]

        def go():
            try:
                for kind in models.missing():
                    def prog(stage, d, t, kind=kind):
                        pct = (kind, stage, int(d / t * 1000) if t else 0)
                        if pct != last[0]:
                            last[0] = pct; self.model_prog.emit(kind + " " + stage, d, t)
                    models.install(kind, prog, self.cancelled.is_set); self.model_ready.emit(kind)
                self.model_done.emit(None)
            except models.Cancelled:
                self.model_done.emit("Зупинено. Продовжу з того самого місця.")
            except Exception as e:
                log.exception("model"); self.model_done.emit(f"Не вийшло завантажити: {e}. Перевір інтернет і спробуй ще раз.")
        threading.Thread(target=go, daemon=True, name="model").start()

    def cancel_model(self): self.cancelled.set()

    def _mprog(self, stage, d, t):
        kind, stage = stage.split(); what = "Розпізнавання" if kind == "asr" else "Голоси"
        self.home.bar.setValue(int(d / t * 1000) if t else 0)
        self.home.bar_text.setText(f"{what}: завантажено {d / 1e6:.0f} з {t / 1e6:.0f} МБ" if stage == "download" else f"{what}: розпаковую, {d / t * 100:.0f}%")

    def _mready(self, kind):
        self.a.load_model() if kind == "asr" else self.a.voice_installed()
        self.settings.sync_voice()

    def _mdone(self, err):
        self.loading = False
        h = self.home; h.stop.hide(); h.get.show(); h.bar.hide(); h.bar_text.hide()
        h.offer()
        if err:
            h.setup_text.setText(err); h.get.setText("Продовжити завантаження")
