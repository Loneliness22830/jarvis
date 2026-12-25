VOID, DEEP, PANEL, RAISED, LINE = "#04080b", "#071014", "#0a161c", "#10232b", "#29505c"
TEXT, MUTED = "#d8e6ea", "#88a5af"
EMBER, TIDE, EMBER_INK = "#ff9a4a", "#38b0cf", "#1d0e03"
ACCENT, INK = EMBER, VOID
GOOD, BAD = "#86d08c", "#ff7a68"
TABS = {"ember": ("#7a4314", "#ffe6d2"), "tide": ("#0f5f78", "#dcf5fc"), "moss": ("#3f6420", "#e9f7dc"), "sand": ("#655717", "#f8f0cc")}

_QSS = f"""
* {{ font-family: "Exo 2", "Segoe UI", sans-serif; font-size: 14px; color: {TEXT}; }}
QMainWindow, QDialog {{ background: {VOID}; }}
QWidget#page, QScrollArea, QWidget#scroll {{ background: transparent; border: none; }}
QDialog QWidget#scroll {{ background: {VOID}; }}
QLabel {{ background: transparent; }}
QLabel#h1 {{ font-family: "Jura"; font-size: 26px; font-weight: 700; }}
QLabel#h2 {{ font-family: "Jura"; font-size: 16px; font-weight: 700; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#state {{ font-family: "Jura"; font-size: 24px; font-weight: 700; }}
QLabel#clock {{ font-family: "Jura"; font-size: 40px; }}
QLabel#word {{ font-family: "Jura"; font-size: 25px; font-weight: 700; letter-spacing: 6px; }}
QLabel#bad {{ color: {BAD}; }}
QLabel#good {{ color: {GOOD}; }}
QLabel#you {{ color: {EMBER}; }}
QPushButton {{ background: rgba(16,35,43,190); border: 1px solid {LINE}; border-radius: 2px; padding: 8px 16px; }}
QPushButton:hover {{ border-color: {TIDE}; background: {RAISED}; }}
QPushButton:pressed {{ background: {LINE}; }}
QPushButton:focus {{ border-color: {EMBER}; }}
QPushButton:disabled {{ color: #56707a; border-color: #17303a; background: transparent; }}
QPushButton#primary {{ background: {EMBER}; color: {EMBER_INK}; border: 1px solid {EMBER}; font-weight: 700; }}
QPushButton#primary:hover {{ background: #ffb478; }}
QPushButton#primary:focus {{ border-color: {TEXT}; }}
QPushButton#primary:disabled {{ background: #5c3a1f; border-color: #5c3a1f; color: {VOID}; }}
QPushButton#flat {{ background: transparent; border: 1px solid transparent; padding: 6px 10px; color: {MUTED}; }}
QPushButton#flat:hover {{ color: {TEXT}; background: {RAISED}; }}
QPushButton#nav {{ background: transparent; border: none; border-left: 3px solid #17303a; border-radius: 0; text-align: left; padding: 10px 14px; color: {MUTED}; font-size: 15px; }}
QPushButton#nav:hover {{ color: {TEXT}; border-left-color: {LINE}; }}
QPushButton#nav:checked {{ color: {TEXT}; font-weight: 700; border-left-color: {EMBER}; background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 rgba(255,154,74,46),stop:1 rgba(255,154,74,0)); }}
QPushButton#nav:focus {{ color: {EMBER}; }}
QLineEdit, QPlainTextEdit, QComboBox {{ background: rgba(7,16,20,220); border: 1px solid {LINE}; border-radius: 2px; padding: 8px 10px; selection-background-color: {EMBER}; selection-color: {EMBER_INK}; }}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{ border-color: {EMBER}; }}
QLineEdit#command {{ padding: 11px 14px; font-size: 15px; }}
QComboBox::drop-down {{ border: none; width: 30px; }}
QComboBox::down-arrow {{ image: url(%DOWN%); width: 14px; height: 14px; }}
QComboBox QAbstractItemView {{ background: {PANEL}; border: 1px solid {LINE}; selection-background-color: {RAISED}; selection-color: {TEXT}; outline: none; padding: 4px; }}
QSlider {{ min-height: 26px; background: transparent; }}
QTreeWidget {{ background: rgba(7,16,20,170); border: 1px solid {LINE}; border-radius: 2px; outline: none; }}
QTreeWidget::item {{ padding: 7px 4px; border: none; }}
QTreeWidget::item:hover {{ background: rgba(16,35,43,200); }}
QTreeWidget::item:selected {{ background: #1a3a46; color: {TEXT}; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{ background: {PANEL}; color: {MUTED}; border: none; border-bottom: 1px solid {LINE}; padding: 8px 6px; }}
QFrame#action {{ background: rgba(16,35,43,170); border: 1px solid {LINE}; border-radius: 2px; }}
QCheckBox {{ spacing: 10px; background: transparent; }}
QCheckBox::indicator, QTreeWidget::indicator {{ width: 16px; height: 16px; border: 1px solid {MUTED}; border-radius: 2px; background: {VOID}; }}
QCheckBox::indicator:checked, QTreeWidget::indicator:checked {{ background: {EMBER}; border-color: {EMBER}; image: url(%CHECK%); }}
QCheckBox:focus {{ color: {EMBER}; }}
QSlider::groove:horizontal {{ height: 2px; background: {LINE}; }}
QSlider::sub-page:horizontal {{ background: {EMBER}; }}
QSlider::handle:horizontal {{ width: 8px; height: 18px; margin: -8px 0; background: {TEXT}; border-radius: 1px; }}
QProgressBar {{ background: #17303a; border: none; border-radius: 0; max-height: 4px; min-height: 4px; }}
QProgressBar::chunk {{ background: {EMBER}; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {LINE}; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; height: 0; }}
QMenu {{ background: {PANEL}; border: 1px solid {LINE}; padding: 6px; }}
QMenu::item {{ padding: 7px 22px; }}
QMenu::item:selected {{ background: {RAISED}; }}
QToolTip {{ background: {PANEL}; color: {TEXT}; border: 1px solid {LINE}; padding: 5px; }}
"""


def load_fonts():
    from PySide6.QtGui import QFontDatabase
    from .. import paths
    for f in sorted((paths.PACKAGE / "data" / "fonts").glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(f))


def qss():
    from .. import paths
    data = paths.PACKAGE / "data"
    return _QSS.replace("%CHECK%", (data / "check.png").as_posix()).replace("%DOWN%", (data / "down.png").as_posix())
