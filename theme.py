"""SwipeFoto - design token e temi. `P` contiene i colori del tema attivo."""
from __future__ import annotations

import ctypes
from types import SimpleNamespace

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette

import icons
from common import DATA_DIR, log

SP_1, SP_2, SP_3, SP_4, SP_5, SP_6, SP_8 = 4, 8, 12, 16, 20, 24, 32
R_SM, R_MD, R_LG = 12, 20, 28
DUR_FAST, DUR_BASE = 140, 220
BIG, SMALL = 76, 52  # pulsanti tondi (px)
FONT = "'Segoe UI Variable Text', 'Segoe UI', sans-serif"

THEMES = {"system": "Come il sistema", "dark": "Scuro", "light": "Chiaro"}

DARK = dict(
    dark=True, bg="#0c0b12", surf="#17151f", surf2="#221f30", surf3="#2c283d", card="#221f30",
    border="#322e45", border_hi="#77728f", text="#f1effa", text2="#c9c5da", muted="#a29db8",
    accent="#5b4be8", accent2="#8b3fd9", accent_hi="#6a5bf0", on_accent="#ffffff", focus="#b4aaff",
    keep_btn="#067a4c", keep_hi="#08905a", delete_btn="#d92d4a", delete2="#b4235f", delete_hi="#e63c58",
    warn="#f5b452", warn_soft="#33270f", shadow=130,
)
LIGHT = dict(
    dark=False, bg="#f7f6fc", surf="#ffffff", surf2="#ece9f7", surf3="#e0dcf0", card="#ffffff",
    border="#dedaee", border_hi="#7d7899", text="#17142b", text2="#3d3858", muted="#59547a",
    accent="#5b4be8", accent2="#8b3fd9", accent_hi="#4a3ad6", on_accent="#ffffff", focus="#3c2fb0",
    keep_btn="#067a4c", keep_hi="#056a42", delete_btn="#d92d4a", delete2="#b4235f", delete_hi="#bd223d",
    warn="#8a5208", warn_soft="#fcf0d9", shadow=55,
)

P = SimpleNamespace(**DARK)


def reduced_motion() -> bool:
    """Windows: 'Effetti di animazione' disattivati."""
    try:
        flag = ctypes.c_int(1)
        ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(flag), 0)
        return not flag.value
    except (AttributeError, OSError):
        return False


def system_is_dark() -> bool:
    return QGuiApplication.styleHints().colorScheme() != Qt.ColorScheme.Light


def apply(app, choice: str):
    dark = system_is_dark() if choice == "system" else choice == "dark"
    P.__dict__.update(DARK if dark else LIGHT)
    pal = QPalette()
    for role, color in (
        (QPalette.ColorRole.Window, P.bg), (QPalette.ColorRole.Base, P.surf),
        (QPalette.ColorRole.AlternateBase, P.surf2), (QPalette.ColorRole.Button, P.surf2),
        (QPalette.ColorRole.WindowText, P.text), (QPalette.ColorRole.Text, P.text),
        (QPalette.ColorRole.ButtonText, P.text), (QPalette.ColorRole.ToolTipBase, P.surf2),
        (QPalette.ColorRole.ToolTipText, P.text), (QPalette.ColorRole.Highlight, P.accent),
        (QPalette.ColorRole.HighlightedText, P.on_accent), (QPalette.ColorRole.PlaceholderText, P.muted),
        (QPalette.ColorRole.Link, P.focus),
    ):
        pal.setColor(role, QColor(color))
    app.setPalette(pal)
    app.setStyleSheet(qss())


def dark_titlebar(window):
    """Barra del titolo di Windows coerente col tema."""
    try:
        value = ctypes.c_int(1 if P.dark else 0)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(int(window.winId()), 20, ctypes.byref(value), 4)
    except (AttributeError, OSError):
        pass


def _asset(name: str, icon_name: str, color: str) -> str:
    """I fogli di stile Qt vogliono un file per le icone: lo si scrive nella cartella dati."""
    path = DATA_DIR / "ui" / name
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(icons.svg(icon_name, color), encoding="utf-8")
    except OSError:
        log.warning("Icona non scritta: %s", path)
    return path.as_posix()


def qss() -> str:
    c = P.__dict__
    mode = "scuro" if P.dark else "chiaro"
    arrow = _asset(f"freccia-{mode}.svg", "down", P.muted)
    check = _asset("spunta.svg", "check", P.on_accent)
    return f"""
* {{ font-family: {FONT}; font-size: 10.5pt; color: {c['text']}; }}
QMainWindow, QDialog {{ background: {c['bg']}; }}
QLabel {{ background: transparent; }}
QLabel[role="h1"] {{ font-size: 24pt; font-weight: 800; }}
QLabel[role="h2"] {{ font-size: 13pt; font-weight: 700; }}
QLabel[role="display"] {{ font-size: 24pt; font-weight: 800; color: {c['focus']}; }}
QLabel[role="muted"] {{ color: {c['muted']}; font-size: 9.5pt; }}
QLabel[role="sub"] {{ color: {c['text2']}; }}
QLabel[role="keep"] {{ color: #ffffff; background: {c['keep_btn']}; border-radius: 13px;
    padding: {SP_1}px {SP_3}px; min-height: 18px; font-weight: 700; }}
QLabel[role="delete"] {{ color: #ffffff; background: {c['delete_btn']}; border-radius: 13px;
    padding: {SP_1}px {SP_3}px; min-height: 18px; font-weight: 700; }}
QLabel[role="warn"] {{ color: {c['warn']}; background: {c['warn_soft']}; border-radius: {R_SM}px;
    padding: {SP_2}px {SP_3}px; }}
QFrame#bar {{ background: {c['bg']}; border: none; }}
QFrame#card {{ background: {c['surf']}; border: 1px solid {c['border']}; border-radius: {R_MD}px; }}
QFrame#segment {{ background: {c['surf2']}; border: none; border-radius: 23px; }}
QFrame#panel {{ background: {c['surf']}; border: 2px dashed {c['border_hi']}; border-radius: {R_LG}px; }}
QFrame#panel[drag="true"] {{ border-color: {c['accent']}; background: {c['surf2']}; }}
QPushButton, QToolButton {{ background: {c['surf2']}; border: 2px solid transparent;
    border-radius: 20px; padding: {SP_2}px {SP_5}px; min-height: 20px; font-weight: 600; }}
QPushButton:hover, QToolButton:hover {{ background: {c['surf3']}; }}
QPushButton:pressed, QToolButton:pressed {{ background: {c['border']}; }}
QPushButton:focus, QToolButton:focus {{ border-color: {c['focus']}; }}
QPushButton:disabled, QToolButton:disabled {{ color: {c['muted']}; background: {c['surf']}; }}
QPushButton[kind="primary"] {{ color: {c['on_accent']}; font-weight: 700;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {c['accent']}, stop:1 {c['accent2']}); }}
QPushButton[kind="primary"]:hover {{ background: {c['accent_hi']}; }}
QPushButton[kind="delete"] {{ color: #ffffff; font-weight: 700;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {c['delete_btn']}, stop:1 {c['delete2']}); }}
QPushButton[kind="delete"]:hover {{ background: {c['delete_hi']}; }}
QPushButton[kind="primary"]:focus, QPushButton[kind="delete"]:focus {{ border-color: {c['focus']}; }}
QPushButton[kind="primary"]:disabled, QPushButton[kind="delete"]:disabled
    {{ background: {c['surf2']}; color: {c['muted']}; }}
QPushButton[kind="round"], QPushButton[kind="roundDelete"], QPushButton[kind="roundKeep"] {{ padding: 0; }}
QPushButton[kind="round"] {{ min-width: {SMALL - 4}px; max-width: {SMALL - 4}px;
    min-height: {SMALL - 4}px; max-height: {SMALL - 4}px; border-radius: {SMALL // 2}px; }}
QPushButton[kind="roundDelete"], QPushButton[kind="roundKeep"] {{ min-width: {BIG - 6}px;
    max-width: {BIG - 6}px; min-height: {BIG - 6}px; max-height: {BIG - 6}px;
    border-radius: {BIG // 2}px; border: 3px solid transparent; }}
QPushButton[kind="roundDelete"] {{ background: {c['delete_btn']}; }}
QPushButton[kind="roundDelete"]:hover {{ background: {c['delete_hi']}; }}
QPushButton[kind="roundKeep"] {{ background: {c['keep_btn']}; }}
QPushButton[kind="roundKeep"]:hover {{ background: {c['keep_hi']}; }}
QPushButton[kind="roundDelete"]:focus, QPushButton[kind="roundKeep"]:focus {{ border-color: {c['focus']}; }}
QPushButton[kind="ghost"], QToolButton[kind="ghost"] {{ background: transparent; }}
QPushButton[kind="ghost"]:hover, QToolButton[kind="ghost"]:hover {{ background: {c['surf3']}; }}
QPushButton[kind="tab"] {{ background: transparent; color: {c['muted']}; border-radius: 19px; }}
QPushButton[kind="tab"]:checked {{ background: {c['surf']}; color: {c['text']}; }}
QComboBox {{ background: {c['surf2']}; border: 1px solid {c['border']}; border-radius: {R_SM}px;
    padding: {SP_1}px {SP_3}px; min-height: 26px; min-width: 190px; }}
QComboBox::drop-down {{ border: none; width: 28px; }}
QComboBox::down-arrow {{ image: url("{arrow}"); width: 14px; height: 14px; }}
QComboBox:focus {{ border: 2px solid {c['focus']}; }}
QComboBox QAbstractItemView {{ background: {c['surf2']}; border: 1px solid {c['border']};
    selection-background-color: {c['accent']}; selection-color: #ffffff; }}
QCheckBox {{ spacing: {SP_2}px; padding: {SP_1}px; border: 2px solid transparent; border-radius: {R_SM}px; }}
QCheckBox:focus {{ border-color: {c['focus']}; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid {c['border_hi']};
    border-radius: 4px; background: {c['surf']}; }}
QCheckBox::indicator:checked {{ background: {c['accent']}; border-color: {c['accent']};
    image: url("{check}"); }}
QProgressBar {{ background: {c['surf3']}; border: none; border-radius: 3px; max-height: 6px;
    min-height: 6px; }}
QProgressBar::chunk {{ background: {c['accent']}; border-radius: 3px; }}
QListWidget {{ background: {c['bg']}; border: none; outline: 0; }}
QListWidget::item {{ border: 2px solid transparent; border-radius: {R_MD}px; padding: {SP_1}px;
    color: {c['text2']}; }}
QListWidget::item:hover {{ background: {c['surf2']}; }}
QListWidget::item:selected {{ background: {c['surf3']}; border-color: {c['accent']}; color: {c['text']}; }}
QListWidget:focus::item:selected {{ border-color: {c['focus']}; }}
QPlainTextEdit {{ background: {c['surf']}; border: 1px solid {c['border']}; border-radius: {R_SM}px; }}
QToolTip {{ background: {c['surf2']}; color: {c['text']}; border: 1px solid {c['border_hi']};
    padding: {SP_1}px {SP_2}px; }}
QScrollBar:vertical {{ background: transparent; width: 12px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {c['surf3']}; border-radius: 4px; min-height: 32px; }}
QScrollBar::handle:vertical:hover {{ background: {c['border_hi']}; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page
    {{ height: 0; background: none; }}
"""
