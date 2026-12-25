import copy
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLineEdit, QMessageBox, QPlainTextEdit,
                               QScrollArea, QVBoxLayout, QWidget)
from .. import winapi
from ..actions import REGISTRY
from ..matcher import Matcher, Pattern, expand
from .widgets import KeyEdit, button, label, row

ORDER = ["open", "url", "path", "keys", "type", "say", "volume", "media", "timer", "reminder", "note", "wait", "run"]


class NoWheelCombo(QComboBox):
    def wheelEvent(self, e): e.ignore()          # щоб прокрутка вікна не міняла вибір


class ActionCard(QFrame):
    moved, removed, resized = Signal(object, int), Signal(object), Signal()

    def __init__(self, data):
        super().__init__()
        self.setObjectName("action")
        self.data = dict(data)
        self.combo = NoWheelCombo()
        for t in ORDER + [t for t in REGISTRY if t not in ORDER]:
            self.combo.addItem(REGISTRY[t]["label"], t)
        self.combo.setCurrentIndex(max(0, self.combo.findData(self.data.get("type"))))
        self.combo.currentIndexChanged.connect(self._type)
        self.hint = label("", "muted", True)
        self.grid = QGridLayout(); self.grid.setHorizontalSpacing(12); self.grid.setVerticalSpacing(8); self.grid.setColumnStretch(1, 1)
        l = QVBoxLayout(self); l.setContentsMargins(14, 12, 14, 14); l.setSpacing(10)
        top = QHBoxLayout(); top.addWidget(self.combo, 1)
        for text, tip, fn in (("↑", "Вище", lambda: self.moved.emit(self, -1)), ("↓", "Нижче", lambda: self.moved.emit(self, 1)), ("✕", "Прибрати дію", lambda: self.removed.emit(self))):
            b = button(text, fn, "flat", tip); b.setFixedWidth(36); top.addWidget(b)
        l.addLayout(top); l.addLayout(self.grid); l.addWidget(self.hint)
        self._fields()

    def _type(self):
        self.data = {**self.value(), "type": self.combo.currentData()}
        self._fields()

    def _fields(self):
        while self.grid.count():
            self.grid.takeAt(0).widget().deleteLater()
        self.inputs = {}
        spec = REGISTRY[self.combo.currentData()]
        for i, f in enumerate(spec["fields"]):
            v = str(self.data.get(f["name"], f["default"]))
            if f["kind"] == "choice":
                w = NoWheelCombo()
                for val, text in f["options"]:
                    w.addItem(text, val)
                w.setCurrentIndex(max(0, w.findData(v)))
                get = w.currentData
            elif f["kind"] == "keys":
                w = KeyEdit(v); get = lambda w=w: w.value
            elif f["kind"] == "long":
                w = QPlainTextEdit(v); w.setFixedHeight(68); w.setPlaceholderText(f["placeholder"]); get = w.toPlainText
            else:
                w = QLineEdit(v); w.setPlaceholderText(f["placeholder"]); get = w.text
            self.inputs[f["name"]] = get
            self.grid.addWidget(label(f["label"], "muted"), i, 0)
            if f["kind"] == "file":
                self.grid.addWidget(row(w, button("Обрати…", lambda w=w: self._browse(w))), i, 1)
            else:
                self.grid.addWidget(w, i, 1)
        self.hint.setText(spec["hint"]); self.hint.setVisible(bool(spec["hint"]))
        self.resized.emit()

    def _browse(self, w):
        f, _ = QFileDialog.getOpenFileName(self, "Обери файл або програму", "", "Програми (*.exe *.lnk *.bat *.url);;Усі файли (*)")
        if f:
            w.setText(f.replace("/", "\\"))

    def value(self):
        return {"type": self.data.get("type") if self.data.get("type") in REGISTRY else self.combo.currentData(), **{k: g() for k, g in self.inputs.items()}}

    def result(self):
        return {"type": self.combo.currentData(), **{k: g().strip() for k, g in self.inputs.items()}}


class CommandEditor(QDialog):
    def __init__(self, parent, assistant, cmd=None):
        super().__init__(parent)
        self.a = assistant
        self.cmd = copy.deepcopy(cmd) if cmd else {"title": "", "group": "Мої команди", "phrases": [], "actions": [{"type": "open"}]}
        self.setWindowTitle("Зміна команди" if cmd and cmd.get("id") else "Нова команда")
        self.resize(680, 780); winapi.dark_title(int(self.winId()))
        self.title = QLineEdit(self.cmd["title"]); self.title.setPlaceholderText("Наприклад: Запустити гру")
        self.group = QComboBox(); self.group.setEditable(True)
        self.group.addItems(sorted({c["group"] for c in self.a.store.all()} | {"Мої команди"})); self.group.setCurrentText(self.cmd["group"])
        lines = [e for p in self.cmd["phrases"] for e in expand(p)]
        self.shown = "\n".join(lines if len(lines) <= 14 else self.cmd["phrases"])
        self.phrases = QPlainTextEdit(self.shown); self.phrases.setFixedHeight(104)
        self.phrases.setPlaceholderText("запускай гру\nпогнали грати")
        self.reply = QLineEdit(self.cmd.get("reply", "")); self.reply.setPlaceholderText("Готово. Кілька варіантів розділяй знаком |")
        self.confirm = QCheckBox("Перепитати перед виконанням"); self.confirm.setChecked(bool(self.cmd.get("confirm")))
        self.test = QLineEdit(); self.test.setPlaceholderText("Напиши фразу так, як сказав би її вголос")
        self.test.textChanged.connect(self._try); self.phrases.textChanged.connect(self._try)
        self.verdict = label("", "muted", True)

        self.box = QVBoxLayout(); self.box.setSpacing(10)
        self.cards = []
        body = QWidget(); body.setObjectName("scroll"); b = QVBoxLayout(body); b.setContentsMargins(26, 22, 26, 22); b.setSpacing(8)
        names = QGridLayout(); names.setHorizontalSpacing(14); names.setVerticalSpacing(6); names.setColumnStretch(0, 3); names.setColumnStretch(1, 2)
        names.addWidget(label("Назва", "h2"), 0, 0); names.addWidget(label("Група", "h2"), 0, 1); names.addWidget(self.title, 1, 0); names.addWidget(self.group, 1, 1)
        b.addLayout(names); b.addSpacing(10)
        b.addWidget(label("Що казати", "h2"))
        b.addWidget(label("Кожен варіант з нового рядка. Змінну частину бери у дужки: «знайди фільм {назва}», а потім став {назва} у дії нижче.", "muted", True))
        b.addWidget(self.phrases); b.addSpacing(10)
        b.addWidget(label("Що зробити", "h2"))
        b.addWidget(label("Дії виконуються по черзі.", "muted")); b.addLayout(self.box)
        b.addWidget(row(button("Додати дію", lambda: self._add({"type": "open"})), None)); b.addSpacing(10)
        b.addWidget(label("Що відповісти", "h2")); b.addWidget(self.reply); b.addWidget(self.confirm); b.addSpacing(10)
        b.addWidget(label("Перевірити", "h2")); b.addWidget(self.test); b.addWidget(self.verdict); b.addStretch(1)
        area = QScrollArea(); area.setWidgetResizable(True); area.setWidget(body)
        foot = row(button("Виконати зараз", self._run), None, button("Скасувати", self.reject), button("Зберегти", self._save, "primary"))
        l = QVBoxLayout(self); l.setContentsMargins(0, 0, 0, 0); l.setSpacing(0); l.addWidget(area, 1)
        fw = QWidget(); fl = QVBoxLayout(fw); fl.setContentsMargins(26, 14, 26, 18); fl.addWidget(foot); l.addWidget(fw)
        for a in self.cmd["actions"] or [{"type": "open"}]:
            self._add(a)
        self._try()

    def _add(self, data):
        c = ActionCard(data); c.moved.connect(self._move); c.removed.connect(self._remove)
        self.cards.append(c); self.box.addWidget(c)

    def _remove(self, c):
        self.cards.remove(c); self.box.removeWidget(c); c.deleteLater()

    def _move(self, c, d):
        i = self.cards.index(c); j = i + d
        if 0 <= j < len(self.cards):
            self.cards.insert(j, self.cards.pop(i)); self.box.removeWidget(c); self.box.insertWidget(j, c)

    def _phrases(self):
        text = self.phrases.toPlainText()
        return self.cmd["phrases"] if text == self.shown and self.cmd["phrases"] else [p.strip() for p in text.splitlines() if p.strip()]

    def collect(self):
        return {**self.cmd, "title": self.title.text().strip(), "group": self.group.currentText().strip() or "Мої команди",
                "phrases": self._phrases(), "actions": [c.result() for c in self.cards],
                "reply": self.reply.text().strip(), "confirm": self.confirm.isChecked()}

    def _matcher(self, cmd):
        cid = cmd.get("id") or "__new__"
        return Matcher([c for c in self.a.store.all() if c["id"] != cid] + [{**cmd, "id": cid, "enabled": True}], self.a.brain.matcher.threshold), cid

    def conflicts(self, cmd):
        m, cid = self._matcher(cmd)
        out = []
        for p in cmd["phrases"]:
            for e in expand(p)[:20]:
                if "{" not in e and (hit := m.best(e)) and hit[0]["id"] != cid:
                    out.append((e, hit[0]["title"]))
        return out

    def _try(self):
        text = self.test.text().strip()
        if not text:
            self.verdict.setText("")
            return
        m, cid = self._matcher(self.collect())
        hit = m.best(text)
        if not hit:
            self.verdict.setText("Не впізнаю. Додай цей варіант у «Що казати».")
        elif hit[0]["id"] == cid:
            slots = ", ".join(f"{k} = «{v}»" for k, v in hit[1].items())
            self.verdict.setText("Так, це ця команда." + (f" Почую: {slots}." if slots else ""))
        else:
            self.verdict.setText(f"Спрацює інша команда: «{hit[0]['title']}».")

    def _check(self):
        c = self.collect()
        if not c["phrases"]:
            return "Напиши хоча б одну фразу у «Що казати»."
        for p in c["phrases"]:
            if p.count("{") != p.count("}") or p.count("(") != p.count(")") or p.count("[") != p.count("]"):
                return f"У фразі «{p}» не закрито дужку."
            if any(not Pattern(e).lits for e in expand(p)):
                return f"У фразі «{p}» має бути хоча б одне постійне слово, інакше вона перехоплюватиме все."
        if not c["actions"] and not c["reply"]:
            return "Додай хоча б одну дію або відповідь."
        for a in c["actions"]:
            spec = REGISTRY[a["type"]]
            first = spec["fields"][0] if spec["fields"] else None
            if first and first["kind"] != "choice" and not first["default"] and not a.get(first["name"]) and a["type"] not in ("weather", "say"):
                return f"Заповни поле «{first['label']}» у дії «{spec['label']}»."
        return ""

    def _save(self):
        if err := self._check():
            QMessageBox.warning(self, "Ще не все", err)
            return
        c = self.collect()
        c["title"] = c["title"] or c["phrases"][0][:1].upper() + c["phrases"][0][1:]
        if bad := self.conflicts(c):
            q = QMessageBox(QMessageBox.Question, "Фраза вже зайнята", f"На «{bad[0][0]}» зараз відгукується команда «{bad[0][1]}», і вона матиме перевагу. Зберегти все одно?", parent=self)
            save = q.addButton("Зберегти", QMessageBox.AcceptRole); q.addButton("Змінити фразу", QMessageBox.RejectRole); q.exec()
            if q.clickedButton() is not save:
                return
        c["id"] = self.a.store.save(c)
        self.a.brain.reload()
        self.cmd = c
        self.accept()

    def _run(self):
        c = self.collect()
        if err := self._check():
            QMessageBox.warning(self, "Ще не все", err)
            return
        m, cid = self._matcher(c)
        hit = m.best(self.test.text()) if self.test.text().strip() else None
        slots = hit[1] if hit and hit[0]["id"] == cid else {}
        if any("{" in p for p in c["phrases"]) and not slots:
            QMessageBox.information(self, "Потрібен приклад", "Ця команда має змінну частину. Напиши приклад фрази у полі «Перевірити», і я виконаю її.")
            return
        self.a.run({**c, "id": cid, "title": c["title"] or "Нова команда"}, slots)
