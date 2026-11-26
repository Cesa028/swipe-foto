"""SwipeFoto - finestre di dialogo: conferma, impostazioni, informazioni, dettagli errori."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout,
                               QLabel, QPlainTextEdit, QPushButton, QVBoxLayout)

import engine
import theme
from common import APP_AUTHOR, APP_DIR, APP_NAME, APP_VERSION, DATA_DIR, open_path


def label(text: str, role: str = "", wrap: bool = False) -> QLabel:
    w = QLabel(text)
    w.setTextFormat(Qt.TextFormat.PlainText)  # nomi di file non vanno interpretati come HTML
    if role:
        w.setProperty("role", role)
    w.setWordWrap(wrap)
    return w


def button(text: str, kind: str = "", slot=None, tip: str = "") -> QPushButton:
    b = QPushButton(text)
    if kind:
        b.setProperty("kind", kind)
    if slot:
        b.clicked.connect(lambda *_: slot())
    if tip:
        b.setToolTip(tip)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


class _Base(QDialog):
    def __init__(self, parent, title: str, width: int = 440):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(width)
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(theme.SP_6, theme.SP_6, theme.SP_6, theme.SP_5)
        self.box.setSpacing(theme.SP_3)

    def buttons(self, *widgets, left=None):
        row = QHBoxLayout()
        row.setSpacing(theme.SP_2)
        if left:
            row.addWidget(left)
        row.addStretch()
        for w in widgets:
            row.addWidget(w)
        self.box.addSpacing(theme.SP_2)
        self.box.addLayout(row)

    def showEvent(self, e):
        theme.dark_titlebar(self)
        super().showEvent(e)


def confirm(parent, title: str, text: str, action: str, kind: str = "delete") -> bool:
    d = _Base(parent, title)
    d.box.addWidget(label(title, "h2", wrap=True))
    d.box.addWidget(label(text, "sub", wrap=True))
    cancel = button("Annulla", slot=d.reject)
    ok = button(action, kind, slot=d.accept)
    ok.setAutoDefault(False)
    cancel.setDefault(True)  # Invio non deve eliminare per sbaglio
    d.buttons(cancel, ok)
    cancel.setFocus()
    return d.exec() == QDialog.DialogCode.Accepted


def problems(parent, title: str, summary: str, details: str):
    d = _Base(parent, title, 520)
    d.box.addWidget(label(title, "h2", wrap=True))
    d.box.addWidget(label(summary, "sub", wrap=True))
    text = QPlainTextEdit(details)
    text.setReadOnly(True)
    text.setAccessibleName("Dettagli")
    text.setMinimumHeight(160)
    d.box.addWidget(text)
    d.buttons(button("Copia dettagli", slot=lambda: QApplication.clipboard().setText(details)),
              button("Chiudi", "primary", slot=d.accept))
    d.exec()


def settings_dialog(window):
    s = window.settings
    d = _Base(window, "Impostazioni")
    d.box.addWidget(label("Aspetto", "h2"))
    form = QFormLayout()
    combo = QComboBox()
    for key, text in theme.THEMES.items():
        combo.addItem(text, key)
    combo.setCurrentIndex(combo.findData(s["theme"]))
    combo.currentIndexChanged.connect(lambda _: window.set_theme(combo.currentData()))
    form.addRow("Tema", combo)
    d.box.addLayout(form)

    d.box.addSpacing(theme.SP_3)
    d.box.addWidget(label("Caricamento foto", "h2"))
    form = QFormLayout()
    order = QComboBox()
    for key, text in engine.ORDERS.items():
        order.addItem(text, key)
    order.setCurrentIndex(order.findData(s["order"]))
    order.currentIndexChanged.connect(lambda _: window.set_option("order", order.currentData()))
    form.addRow("Ordine", order)
    d.box.addLayout(form)
    rec = QCheckBox("Includi le sottocartelle")
    rec.setChecked(s["recursive"])
    rec.toggled.connect(lambda on: window.set_option("recursive", on))
    d.box.addWidget(rec)
    d.box.addWidget(label("Ordine e sottocartelle valgono dal prossimo caricamento.", "muted", wrap=True))
    d.buttons(button("Chiudi", "primary", slot=d.accept),
              left=button("Apri cartella dati e log", "ghost", slot=lambda: open_path(DATA_DIR)))
    d.exec()


def about(parent):
    d = _Base(parent, "Informazioni")
    d.box.addWidget(label(f"{APP_NAME} {APP_VERSION}", "h2"))
    d.box.addWidget(label("Smista le tue foto con uno swipe. Funziona tutto sul tuo computer: "
                          "nessuna foto viene inviata in rete.", "sub", wrap=True))
    d.box.addWidget(label(f"© 2026 {APP_AUTHOR} — Licenza MIT", "muted"))
    d.box.addWidget(label("Usa Qt / PySide6 (LGPL v3), Pillow, pi-heif con libheif e libde265 (LGPL v3), "
                          "icone Lucide (ISC). Dettagli nelle note di terze parti.", "muted", wrap=True))
    d.box.addSpacing(theme.SP_2)
    d.box.addWidget(label("Tasti: freccia destra salva · freccia sinistra elimina · "
                          "Ctrl+Z annulla · Z ingrandisci · Ctrl+Invio riepilogo · Ctrl+O cartella · "
                          "Ctrl+Maiusc+O foto · Ctrl+, impostazioni · F1 informazioni", "sub", wrap=True))
    row = QHBoxLayout()
    row.addWidget(button("Licenza", slot=lambda: open_path(APP_DIR / "LICENSE.txt")))
    row.addWidget(button("Componenti di terze parti",
                         slot=lambda: open_path(APP_DIR / "licenses" / "THIRD-PARTY-NOTICES.txt")))
    row.addStretch()
    d.box.addLayout(row)
    d.buttons(button("Chiudi", "primary", slot=d.accept))
    d.exec()
