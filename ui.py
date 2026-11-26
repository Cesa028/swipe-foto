"""SwipeFoto - finestra principale: Inizio -> Swipe -> Riepilogo."""
from __future__ import annotations

import os
import threading
from datetime import datetime

from PySide6.QtCore import QByteArray, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QIcon, QKeySequence, QPainter, QPainterPath, QPixmap, QShortcut
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout,
                               QListView, QListWidget, QListWidgetItem, QMainWindow, QProgressBar,
                               QStackedWidget, QVBoxLayout, QWidget)

import dialogs
import engine
import icons
import theme
from common import APP_NAME, IMAGE_EXT, Settings, fmt_size, log, open_path, open_recycle_bin, plural, reveal
from dialogs import button, label
from engine import DELETE, KEEP
from theme import P
from widgets import AmbientPage, Loader, SwipeDeck, Toast, ZoomView, draw_cover, illustration

THUMB = 160


def rounded_thumb(source: QPixmap) -> QPixmap:
    """Miniatura quadrata con angoli arrotondati."""
    out = QPixmap(THUMB * 2, THUMB * 2)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    path = QPainterPath()
    path.addRoundedRect(0, 0, out.width(), out.height(), theme.R_MD, theme.R_MD)
    p.setClipPath(path)
    draw_cover(p, source, out.rect().toRectF())
    p.end()
    return out


class Task(QThread):
    """Lavoro lungo (scansione, Cestino, copia) con avanzamento e annullamento."""
    progress = Signal(int, int)
    finished_ok = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn
        self.stop = threading.Event()

    def run(self):
        try:
            self.finished_ok.emit(self.fn(self.progress.emit, self.stop.is_set))
        except OSError as e:
            log.exception("Operazione fallita")
            self.failed.emit(e.strerror or str(e))
        except Exception as e:
            log.exception("Errore imprevisto")
            self.failed.emit(f"Errore imprevisto: {e}")


class DropPanel(QFrame):
    dropped = Signal(list)

    def __init__(self):
        super().__init__()
        self.setObjectName("panel")
        self.setProperty("drag", False)
        self.setAcceptDrops(True)

    def _highlight(self, on: bool):
        self.setProperty("drag", on)
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() and any(u.isLocalFile() for u in e.mimeData().urls()):
            e.acceptProposedAction()
            self._highlight(True)

    def dragLeaveEvent(self, _):
        self._highlight(False)

    def dropEvent(self, e):
        self._highlight(False)
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        e.acceptProposedAction()
        # si apre dopo, così Esplora risorse non resta bloccato
        QTimer.singleShot(0, lambda: self.dropped.emit(paths))


class MainWindow(QMainWindow):
    def __init__(self, app, settings: Settings | None = None):
        super().__init__()
        self.app = app
        self.settings = settings or Settings()
        self.session = engine.Session()
        self.task: Task | None = None
        self.view_loader = Loader(2200, 8, parent=self)
        self.full_loader = Loader(None, 1, 1, parent=self)
        self.thumb_loader = Loader(THUMB * 2, 600, 3, parent=self)
        self.view_loader.ready.connect(lambda _: self._show_current())
        self.full_loader.ready.connect(lambda _: self._show_zoom())
        self.thumb_loader.ready.connect(self._thumb_ready)
        self._thumb_items: dict[str, QListWidgetItem] = {}
        self._pix: dict[str, QPixmap] = {}
        self._themed_icons: list[tuple] = []

        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(icons.app_icon())
        self.setMinimumSize(760, 560)
        self.resize(1080, 760)
        self.setAcceptDrops(True)

        root = QWidget()
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._build_header())
        self.pages = QStackedWidget()
        self.home = self._build_home()
        self.busy = self._build_busy()
        self.swipe = self._build_swipe()
        self.review = self._build_review()
        self.zoom = ZoomView()
        self.zoom.closed.connect(self.close_zoom)
        for page in (self.home, self.busy, self.swipe, self.review, self.zoom):
            self.pages.addWidget(page)
        outer.addWidget(self.pages)
        self.setCentralWidget(root)
        self.toast = Toast(root)
        self._shortcuts()
        self.app.styleHints().colorSchemeChanged.connect(self._system_theme_changed)
        self.set_theme(self.settings["theme"])
        self._restore_geometry()
        self.go_home()

    # ================= costruzione =====================================
    def _iconize(self, widget, name: str, color_token: str = "text", size: int = 20):
        self._themed_icons.append((widget, name, color_token, size))
        widget.setIcon(icons.icon(name, getattr(P, color_token, color_token), size, P.muted))
        widget.setIconSize(QSize(size, size))
        return widget

    def _build_header(self):
        bar = QFrame()
        bar.setObjectName("bar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(theme.SP_4, theme.SP_2, theme.SP_4, theme.SP_2)
        self.back_btn = self._iconize(button("Inizio", "ghost", self.go_back, "Torna indietro (Esc)"), "back")
        row.addWidget(self.back_btn)
        self.title = label(APP_NAME, "h2")
        row.addWidget(self.title)
        row.addStretch()
        self.review_btn = self._iconize(button("Rivedi e conferma", "primary", self.go_review,
                                               "Controlla le scelte (Ctrl+Invio)"), "next", "#ffffff")
        self.review_btn.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        row.addWidget(self.review_btn)
        for name, text, slot, tip in (("settings", "Impostazioni", lambda: dialogs.settings_dialog(self),
                                       "Impostazioni (Ctrl+,)"),
                                      ("info", "Informazioni", lambda: dialogs.about(self), "Informazioni (F1)")):
            b = self._iconize(button("", "ghost", slot, tip), name)
            b.setAccessibleName(text)
            row.addWidget(b)
        return bar

    def _build_home(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(theme.SP_8, theme.SP_5, theme.SP_8, theme.SP_5)
        v.setSpacing(theme.SP_3)
        v.addStretch()
        h1 = label("Fai ordine tra le tue foto", "h1")
        h1.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(h1)
        sub = label("A destra le salvi, a sinistra le elimini. Nulla viene toccato finché non confermi.",
                    "sub", wrap=True)
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(sub)

        self.drop = DropPanel()
        self.drop.setMaximumWidth(680)
        self.drop.dropped.connect(self.open_sources)
        inner = QVBoxLayout(self.drop)
        inner.setContentsMargins(theme.SP_6, theme.SP_6, theme.SP_6, theme.SP_6)
        inner.setSpacing(theme.SP_3)
        self.drop_icon = label("")
        self.drop_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        inner.addWidget(self.drop_icon)
        hint = label("Trascina qui una cartella o delle foto", "h2", wrap=True)
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        inner.addWidget(hint)
        row = QHBoxLayout()
        row.setSpacing(theme.SP_2)
        row.addStretch()
        self.folder_btn = self._iconize(button("Scegli cartella", "primary", self.pick_folder, "Ctrl+O"),
                                        "folder", "#ffffff")
        row.addWidget(self.folder_btn)
        row.addWidget(self._iconize(button("Scegli foto", slot=self.pick_files, tip="Ctrl+Maiusc+O"), "images"))
        row.addStretch()
        inner.addLayout(row)
        formats = label("JPG, PNG, HEIC, WEBP, AVIF, GIF, TIFF, BMP", "muted")
        formats.setAlignment(Qt.AlignmentFlag.AlignCenter)
        inner.addWidget(formats)
        wrap = QHBoxLayout()
        wrap.addStretch()
        wrap.addWidget(self.drop, 10)
        wrap.addStretch()
        v.addSpacing(theme.SP_3)
        v.addLayout(wrap)

        opts = QHBoxLayout()
        opts.setSpacing(theme.SP_4)
        opts.addStretch()
        self.recursive_box = QCheckBox("Includi le sottocartelle")
        self.recursive_box.toggled.connect(lambda on: self.set_option("recursive", on))
        opts.addWidget(self.recursive_box)
        self.order_box = QComboBox()
        self.order_box.setAccessibleName("Ordine delle foto")
        for key, text in engine.ORDERS.items():
            self.order_box.addItem(text, key)
        self.order_box.currentIndexChanged.connect(
            lambda _: self.set_option("order", self.order_box.currentData()))
        opts.addWidget(self.order_box)
        opts.addStretch()
        v.addLayout(opts)

        self.home_message = label("", "warn", wrap=True)
        self.home_message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(self.home_message, 0, Qt.AlignmentFlag.AlignHCenter)
        self.home_message.setMinimumWidth(520)
        self.resume_btn = self._iconize(button("", slot=self.resume), "next")
        v.addWidget(self.resume_btn, 0, Qt.AlignmentFlag.AlignHCenter)
        v.addStretch()
        steps = label("1. Carica le foto   2. Scorri: destra salva, sinistra elimina   "
                      "3. Conferma: le scartate vanno nel Cestino", "muted", wrap=True)
        steps.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(steps)
        return page

    def _fit_home(self):
        """Nelle finestre basse l'illustrazione lascia il posto a opzioni e pulsanti."""
        tall = self.height() >= 700
        self.drop_icon.setVisible(tall)
        self.drop.setMinimumHeight(290 if tall else 170)

    def _build_busy(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setSpacing(theme.SP_3)
        v.addStretch()
        self.busy_title = label("", "h2")
        self.busy_detail = label("", "muted")
        self.busy_bar = QProgressBar()
        self.busy_bar.setTextVisible(False)
        self.busy_bar.setFixedWidth(360)
        self.busy_cancel = button("Annulla", slot=self.cancel_task, tip="Esc")
        for w in (self.busy_title, self.busy_bar, self.busy_detail, self.busy_cancel):
            v.addWidget(w, 0, Qt.AlignmentFlag.AlignHCenter)
        v.addStretch()
        return page

    def _round(self, icon_name: str, name: str, kind: str, slot, tip: str, token: str, size: int):
        b = self._iconize(button("", kind, slot, tip), icon_name, token, size)
        b.setAccessibleName(name)
        b.setAutoRepeat(False)
        return b

    def _build_swipe(self):
        page = AmbientPage()
        v = QVBoxLayout(page)
        v.setContentsMargins(theme.SP_5, theme.SP_2, theme.SP_5, theme.SP_4)
        v.setSpacing(theme.SP_2)
        top = QHBoxLayout()
        top.setSpacing(theme.SP_2)
        self.count_label = label("", "h2")
        self.keep_chip = label("", "keep")
        self.delete_chip = label("", "delete")
        top.addWidget(self.count_label)
        top.addStretch()
        top.addWidget(self.delete_chip)
        top.addWidget(self.keep_chip)
        v.addLayout(top)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setAccessibleName("Avanzamento")
        v.addWidget(self.progress)

        self.deck = SwipeDeck()
        self.deck.swiped.connect(self._apply_swipe)
        self.deck.zoomRequested.connect(self.open_zoom)
        v.addWidget(self.deck, 1)

        info = QHBoxLayout()
        info.addStretch()
        names = QVBoxLayout()
        names.setSpacing(0)
        self.name_label = label("", "h2")
        self.meta_label = label("", "muted")
        for w in (self.name_label, self.meta_label):
            w.setAlignment(Qt.AlignmentFlag.AlignCenter)
            names.addWidget(w)
        info.addLayout(names)
        self.zoom_btn = self._iconize(button("", "ghost", self.open_zoom, "Ingrandisci al 100% (Z)"), "zoom")
        self.zoom_btn.setAccessibleName("Ingrandisci")
        self.reveal_btn = self._iconize(button("", "ghost", self.reveal_current, "Mostra in Esplora risorse"),
                                        "external")
        self.reveal_btn.setAccessibleName("Mostra in Esplora risorse")
        info.addWidget(self.zoom_btn)
        info.addWidget(self.reveal_btn)
        info.addStretch()
        v.addLayout(info)

        actions = QHBoxLayout()
        actions.setSpacing(theme.SP_8)
        actions.addStretch()
        self.delete_btn = self._round("trash", "Elimina", "roundDelete", lambda: self.act(DELETE),
                                      "Elimina (freccia sinistra)", "#ffffff", 30)
        self.undo_btn = self._round("undo", "Annulla", "round", self.undo, "Annulla (Ctrl+Z)", "text", 22)
        self.keep_btn = self._round("heart", "Salva", "roundKeep", lambda: self.act(KEEP),
                                    "Salva (freccia destra)", "#ffffff", 30)
        for b in (self.delete_btn, self.undo_btn, self.keep_btn):
            actions.addWidget(b, 0, Qt.AlignmentFlag.AlignVCenter)
        actions.addStretch()
        v.addLayout(actions)
        hint = label("Freccia sinistra elimina  ·  Ctrl+Z annulla  ·  freccia destra salva", "muted")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(hint)
        return page

    def _build_review(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(theme.SP_4, theme.SP_3, theme.SP_4, theme.SP_4)
        v.setSpacing(theme.SP_3)
        top = QHBoxLayout()
        segment = QFrame()
        segment.setObjectName("segment")
        tabs = QHBoxLayout(segment)
        tabs.setContentsMargins(theme.SP_1, theme.SP_1, theme.SP_1, theme.SP_1)
        tabs.setSpacing(theme.SP_1)
        top.addWidget(segment)
        self.tab_delete = button("", "tab", lambda: self._show_tab(DELETE))
        self.tab_keep = button("", "tab", lambda: self._show_tab(KEEP))
        group = QButtonGroup(page)
        for b in (self.tab_delete, self.tab_keep):
            b.setCheckable(True)
            group.addButton(b)
            tabs.addWidget(b)
        top.addStretch()
        self.reset_btn = button("Ricomincia da capo", "ghost", self.reset_choices,
                                "Dimentica le scelte di queste foto")
        top.addWidget(self.reset_btn)
        v.addLayout(top)
        summary = QFrame()
        summary.setObjectName("card")
        box = QHBoxLayout(summary)
        box.setContentsMargins(theme.SP_5, theme.SP_3, theme.SP_5, theme.SP_3)
        box.setSpacing(theme.SP_5)
        self.review_size = label("", "display")
        self.review_hint = label("", "sub", wrap=True)
        box.addWidget(self.review_size)
        box.addWidget(self.review_hint, 1)
        v.addWidget(summary)

        self.grid = QListWidget()
        self.grid.setViewMode(QListView.ViewMode.IconMode)
        self.grid.setIconSize(QSize(THUMB, THUMB))
        self.grid.setGridSize(QSize(THUMB + 24, THUMB + 48))
        self.grid.setResizeMode(QListView.ResizeMode.Adjust)
        self.grid.setMovement(QListView.Movement.Static)
        self.grid.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.grid.setUniformItemSizes(True)
        self.grid.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.grid.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.grid.setAccessibleName("Foto scelte")
        self.grid.itemSelectionChanged.connect(self._update_review_buttons)
        self.grid.itemDoubleClicked.connect(lambda item: reveal(item.data(Qt.ItemDataRole.UserRole).path))
        self.grid.verticalScrollBar().valueChanged.connect(lambda _: self._request_thumbs())
        v.addWidget(self.grid, 1)
        self.empty_label = label("", "sub", wrap=True)
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(self.empty_label, 1)

        bottom = QHBoxLayout()
        bottom.setSpacing(theme.SP_2)
        self.move_btn = button("", slot=self.change_selected, tip="Seleziona una o più foto (Spazio)")
        bottom.addWidget(self.move_btn)
        self.bin_btn = self._iconize(button("Apri Cestino", "ghost", open_recycle_bin), "external")
        bottom.addWidget(self.bin_btn)
        bottom.addStretch()
        self.copy_btn = self._iconize(button("Copia le salvate…", slot=self.copy_kept, tip="Copiale in una cartella a scelta"), "copy")
        bottom.addWidget(self.copy_btn)
        self.trash_btn = self._iconize(button("", "delete", self.confirm_trash), "trash", "#ffffff")
        bottom.addWidget(self.trash_btn)
        v.addLayout(bottom)
        return page

    def _shortcuts(self):
        def add(keys, fn, repeat=False):
            s = QShortcut(QKeySequence(keys), self)
            s.setAutoRepeat(repeat)
            s.activated.connect(fn)
            return s

        self._swipe_keys = []

        def on_swipe(keys, fn):
            self._swipe_keys.append(add(keys, fn))

        on_swipe("Right", lambda: self.act(KEEP))
        on_swipe("Left", lambda: self.act(DELETE))
        on_swipe("Ctrl+Z", self.undo)
        on_swipe("Backspace", self.undo)
        add("Z", self.toggle_zoom)
        add("Esc", self.escape)
        on_swipe("Ctrl+Return", self.go_review)
        add("Ctrl+O", self.pick_folder)
        add("Ctrl+Shift+O", self.pick_files)
        add("Ctrl+,", lambda: dialogs.settings_dialog(self))
        add("F1", lambda: dialogs.about(self))
        space = QShortcut(QKeySequence("Space"), self.grid)
        space.setContext(Qt.ShortcutContext.WidgetShortcut)
        space.activated.connect(self.change_selected)

    # ================= tema e impostazioni =============================
    def set_theme(self, choice: str):
        self.settings["theme"] = choice
        theme.apply(self.app, choice)
        for widget, name, token, size in self._themed_icons:
            widget.setIcon(icons.icon(name, getattr(P, token, token), size, P.muted))
        self.drop_icon.setPixmap(illustration())
        for w in [self, *self.app.topLevelWidgets()]:
            theme.dark_titlebar(w)
        self.toast.hide()
        if self.pages.currentWidget() is self.review:
            self._show_tab(self.tab)
        self.deck.update()

    def _system_theme_changed(self, _):
        if self.settings["theme"] == "system":
            self.set_theme("system")

    def set_option(self, key, value):
        self.settings[key] = value
        self._sync_options()

    def _sync_options(self):
        for w in (self.recursive_box, self.order_box):
            w.blockSignals(True)
        self.recursive_box.setChecked(self.settings["recursive"])
        self.order_box.setCurrentIndex(max(0, self.order_box.findData(self.settings["order"])))
        for w in (self.recursive_box, self.order_box):
            w.blockSignals(False)

    def _restore_geometry(self):
        if self.settings["geometry"]:
            self.restoreGeometry(QByteArray.fromBase64(self.settings["geometry"].encode()))
        if self.settings["maximized"]:
            self.setWindowState(Qt.WindowState.WindowMaximized)

    # ================= navigazione =====================================
    def _page(self, page, title: str):
        self.pages.setCurrentWidget(page)
        for shortcut in self._swipe_keys:
            shortcut.setEnabled(page is self.swipe)
        self.title.setText(title)
        self.back_btn.setVisible(page not in (self.home, self.busy))
        self.back_btn.setText("Foto" if page in (self.review, self.zoom) and self.session.queue else "Inizio")
        self.review_btn.setVisible(page is self.swipe)
        self.toast.hide()

    def go_home(self, message: str = ""):
        self._sync_options()
        self.home_message.setText(message)
        self.home_message.setVisible(bool(message))
        sources = [s for s in self.session.sources if os.path.exists(s)]
        if sources:
            name = os.path.basename(sources[0].rstrip("\\/")) or sources[0]
            extra = f" e altri {len(sources) - 1}" if len(sources) > 1 else ""
            self.resume_btn.setText(f"Riprendi: {name[:40]}{extra}")
            self.resume_btn.setToolTip("\n".join(sources[:10]))
        self.resume_btn.setVisible(bool(sources))
        self._page(self.home, APP_NAME)
        self.folder_btn.setFocus()

    def go_back(self):
        if self.pages.currentWidget() is self.zoom:
            self.close_zoom()
        elif self.pages.currentWidget() is self.review and self.session.queue:
            self.go_swipe()
        else:
            self.go_home()

    def escape(self):
        page = self.pages.currentWidget()
        if page is self.busy:
            self.cancel_task()
        elif page is not self.home:
            self.go_back()

    def resume(self):
        self.open_sources([s for s in self.session.sources if os.path.exists(s)])

    # ================= caricamento =====================================
    def pick_folder(self):
        if self.task is None:
            folder = QFileDialog.getExistingDirectory(self, "Scegli la cartella delle foto")
            if folder:
                self.open_sources([folder])

    def pick_files(self):
        if self.task is None:
            exts = " ".join(f"*{e}" for e in sorted(IMAGE_EXT))
            files, _ = QFileDialog.getOpenFileNames(self, "Scegli le foto", "", f"Foto ({exts})")
            if files:
                self.open_sources(files)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() and self.task is None:
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        e.acceptProposedAction()
        QTimer.singleShot(0, lambda: self.open_sources(paths))

    def open_sources(self, paths: list[str]):
        if self.task is not None or not paths:
            return
        paths = [os.path.abspath(p) for p in paths]
        recursive, order = self.settings["recursive"], self.settings["order"]

        def work(progress, cancelled):
            photos, errors = engine.scan(paths, recursive, order, cancelled, lambda n: progress(n, 0))
            return photos, errors, cancelled()

        def done(result):
            photos, errors, cancelled = result
            if cancelled:
                self.go_home("Caricamento annullato.")
            elif not photos:
                why = ("Non riesco a leggere la cartella: controlla i permessi o il collegamento." if errors
                       else "Nessuna foto trovata. Scegli un'altra cartella"
                       + ("." if recursive else " o attiva «Includi le sottocartelle»."))
                self.go_home(why)
            else:
                self.view_loader.clear()
                self.thumb_loader.clear()
                self._pix.clear()
                self.session.load(photos, paths)
                if self.session.queue:
                    self.go_swipe()
                    if errors:
                        self.toast.show_message(f"{plural(errors, 'elemento non leggibile', 'elementi non leggibili')}: saltati.")
                else:
                    self.go_review()
                    self.toast.show_message("Hai già deciso per tutte queste foto.")

        self._run(work, done, "Cerco le foto…", "{0} trovate",
                  on_error=lambda msg: self.go_home(f"Caricamento non riuscito: {msg}"))

    def _run(self, work, done, title: str, detail: str, on_error):
        self.task = Task(work, self)
        self.busy_title.setText(title)
        self.busy_detail.setText("")
        self.busy_bar.setRange(0, 0)
        self.busy_cancel.setEnabled(True)
        self.busy_cancel.setText("Annulla")

        def progress(i, n):
            if n:
                self.busy_bar.setRange(0, n)
                self.busy_bar.setValue(i)
            self.busy_detail.setText(detail.format(i, n))

        def end(callback, value):
            task, self.task = self.task, None
            task.wait()
            task.deleteLater()
            callback(value)

        self.task.progress.connect(progress)
        self.task.finished_ok.connect(lambda r: end(done, r))
        self.task.failed.connect(lambda m: end(on_error, m))
        self._page(self.busy, APP_NAME)
        self.busy_cancel.setFocus()
        self.task.start()

    def cancel_task(self):
        if self.task:
            self.task.stop.set()
            self.busy_cancel.setEnabled(False)
            self.busy_cancel.setText("Annullo…")

    # ================= swipe ===========================================
    def go_swipe(self):
        self._page(self.swipe, "Smista")
        self._show_current()
        self.deck.setFocus()

    def _qpix(self, photo):
        """Pixmap pronta per lo schermo, (None, errore) se non apribile, None se in arrivo."""
        entry = self.view_loader.get(photo)
        if entry is None:
            return None
        loaded, error = entry
        if loaded is None:
            return None, error
        key = f"{photo.key}|{photo.mtime_ns}"
        if key not in self._pix:
            if len(self._pix) >= 6:
                self._pix.pop(next(iter(self._pix)))
            pm = QPixmap.fromImage(loaded.image)
            pm.setDevicePixelRatio(self.devicePixelRatioF())
            self._pix[key] = pm
        return self._pix[key], loaded

    def _show_current(self):
        if self.pages.currentWidget() is not self.swipe:
            return
        s = self.session
        photo = s.current
        if photo is None:
            return
        upcoming = s.upcoming(4)
        for p in upcoming[1:]:
            self.view_loader.get(p)  # precarica le prossime
        entry = self._qpix(photo)
        next_pix = None
        if len(upcoming) > 1 and (nxt := self._qpix(upcoming[1])):
            next_pix = nxt[0]

        meta = [fmt_size(photo.size)]
        date = datetime.fromtimestamp(photo.mtime_ns / 1e9)
        if entry is None:
            self.deck.set_content(None, "Carico la foto…", next_pix=next_pix)
            self.swipe.set_photo(None)
        elif entry[0] is None:
            self.deck.set_content(None, f"Non riesco a mostrare questa foto.\n{entry[1]}\n\n"
                                  "Puoi comunque salvarla o eliminarla.", True, next_pix)
            self.swipe.set_photo(None)
        else:
            pix, loaded = entry
            self.deck.set_content(pix, next_pix=next_pix)
            self.swipe.set_photo(pix)
            meta.insert(0, f"{loaded.width} × {loaded.height}")
            date = loaded.taken or date
        meta.insert(0, date.strftime("%d/%m/%Y %H:%M"))
        folder = os.path.basename(os.path.dirname(photo.path))
        if folder:
            meta.append(folder[:30])
        name = photo.name if len(photo.name) <= 48 else f"{photo.name[:30]}…{photo.name[-14:]}"
        self.name_label.setText(name)
        self.name_label.setToolTip(photo.path)
        self.meta_label.setText("  ·  ".join(meta))
        self.deck.setAccessibleName(f"Foto {photo.name}. Freccia destra salva, sinistra elimina.")

        total = len(s.photos)
        self.count_label.setText(f"{s.done} di {total} decise · {plural(len(s.queue), 'rimasta', 'rimaste')}")
        self.progress.setRange(0, total)
        self.progress.setValue(s.done)
        self._update_counters()
        self.zoom_btn.setEnabled(entry is not None and entry[0] is not None)
        self.undo_btn.setEnabled(bool(s.history))

    def _update_counters(self):
        n_del, n_keep = len(self.session.of(DELETE)), len(self.session.of(KEEP))
        self.delete_chip.setText(f"{n_del} da eliminare")
        self.keep_chip.setText(plural(n_keep, "salvata", "salvate"))
        self.review_btn.setEnabled(bool(n_del or n_keep))

    def _ready_to_decide(self) -> bool:
        """Non si decide su una foto che non si è ancora vista."""
        photo = self.session.current
        return photo is not None and self.view_loader.get(photo) is not None

    def act(self, action: str):
        if self.pages.currentWidget() is not self.swipe or not self._ready_to_decide():
            return
        self.deck.fling(action)

    def _apply_swipe(self, action: str):
        if not self._ready_to_decide():
            return
        self.session.decide(action)
        if not self.session.store.exists():
            self.toast.show_message("Attenzione: non riesco a salvare le scelte su disco.")
        if self.session.current is None:
            self.go_review()
            self.toast.show_message("Finito! Controlla le scelte e conferma.")
        else:
            self._show_current()

    def undo(self):
        undone = self.session.undo()
        if undone:
            self.deck.come_back(undone[0])
            self._show_current()

    def reveal_current(self):
        if self.session.current:
            reveal(self.session.current.path)

    # ---- ingrandimento
    def toggle_zoom(self):
        if self.pages.currentWidget() is self.zoom:
            self.close_zoom()
        elif self.pages.currentWidget() is self.swipe:
            self.open_zoom()

    def open_zoom(self):
        if self.session.current and self.zoom_btn.isEnabled():
            self._page(self.zoom, "Ingrandimento: trascina per spostarti")
            self.back_btn.setText("Chiudi")
            self.zoom.set_image(None, "Carico a piena risoluzione…")
            self.zoom.setFocus()
            self._show_zoom()

    def _show_zoom(self):
        if self.pages.currentWidget() is self.zoom and self.session.current:
            entry = self.full_loader.get(self.session.current)
            if entry:
                loaded, error = entry
                self.zoom.set_image(loaded.image if loaded else None, error)

    def close_zoom(self):
        self.zoom.set_image(None)
        self.full_loader.clear()
        self.go_swipe()

    # ================= riepilogo =======================================
    def go_review(self):
        self._page(self.review, "Riepilogo")
        tab = DELETE if self.session.of(DELETE) or not self.session.of(KEEP) else KEEP
        self._show_tab(tab)

    def _show_tab(self, tab: str):
        self.tab = tab
        s = self.session
        deleted, kept = s.of(DELETE), s.of(KEEP)
        size = lambda items: fmt_size(sum(p.size for p in items))
        self.tab_delete.setText(f"Da eliminare: {len(deleted)}")
        self.tab_keep.setText(f"Salvate: {len(kept)}")
        (self.tab_delete if tab == DELETE else self.tab_keep).setChecked(True)
        photos = deleted if tab == DELETE else kept

        self.grid.clear()
        self._thumb_items.clear()
        self.thumb_loader.pool.clear()
        self.thumb_loader.pending.clear()
        placeholder = QIcon(icons.centered("images", P.muted, THUMB, 40))
        self.review_size.setText(size(photos))
        for p in photos:
            item = QListWidgetItem(placeholder, p.name)
            item.setData(Qt.ItemDataRole.UserRole, p)
            item.setToolTip(f"{p.path}\n{fmt_size(p.size)}\nDoppio clic: mostra in Esplora risorse")
            self.grid.addItem(item)
            self._thumb_items[f"{p.key}|{p.mtime_ns}"] = item
        self.grid.setVisible(bool(photos))
        self.empty_label.setVisible(not photos)
        self.empty_label.setText("Nessuna foto da eliminare." if tab == DELETE else "Nessuna foto salvata.")
        self.review_hint.setText(
            "di spazio da recuperare. Vanno nel Cestino solo quando premi il pulsante rosso; "
            "selezionane una per recuperarla." if tab == DELETE
            else "di foto salvate. Restano dove sono: puoi anche copiarle in un'altra cartella.")
        n_left = len(s.queue)
        if n_left:
            self.review_hint.setText(self.review_hint.text()
                                     + f"  Ancora da decidere: {n_left}.")
        self._update_review_buttons()
        QTimer.singleShot(0, self._request_thumbs)

    def _request_thumbs(self):
        """Solo le miniature in vista (più un margine): regge cartelle da migliaia di foto."""
        if self.pages.currentWidget() is not self.review:
            return
        view = self.grid.viewport().rect().adjusted(0, -THUMB * 2, 0, THUMB * 3)
        for key, item in list(self._thumb_items.items()):
            if self.grid.visualItemRect(item).intersects(view):
                entry = self.thumb_loader.get(item.data(Qt.ItemDataRole.UserRole))
                if entry:
                    self._thumb_ready(key)

    def _thumb_ready(self, key: str):
        item = self._thumb_items.get(key)
        entry = self.thumb_loader.cache.get(key)
        if item is None or entry is None:
            return
        loaded, _ = entry
        pm = (rounded_thumb(QPixmap.fromImage(loaded.image)) if loaded
              else icons.centered("alert", P.warn, THUMB, 40))
        item.setIcon(QIcon(pm))
        del self._thumb_items[key]

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "drop"):
            self._fit_home()
        if hasattr(self, "toast"):
            if self.toast.isVisible():
                self.toast.place()
            QTimer.singleShot(0, self._request_thumbs)

    def _update_review_buttons(self):
        s = self.session
        selected = len(self.grid.selectedItems())
        verb = "Recupera" if self.tab == DELETE else "Segna da eliminare"
        self.move_btn.setText(f"{verb} ({selected})" if selected else verb)
        self.move_btn.setEnabled(bool(selected))
        deleted = s.of(DELETE)
        self.trash_btn.setText(f"Sposta {len(deleted)} nel Cestino" if deleted else "Sposta nel Cestino")
        self.trash_btn.setEnabled(bool(deleted))
        self.trash_btn.setToolTip("" if deleted else "Non hai segnato foto da eliminare")
        self.copy_btn.setEnabled(bool(s.of(KEEP)))
        self.copy_btn.setToolTip("Copiale in una cartella a scelta" if s.of(KEEP) else "Non hai ancora salvato foto")
        self.reset_btn.setEnabled(s.done > 0)

    def change_selected(self):
        photos = [i.data(Qt.ItemDataRole.UserRole) for i in self.grid.selectedItems()]
        if not photos:
            return
        new = KEEP if self.tab == DELETE else DELETE
        self.session.change(photos, new)
        self._show_tab(self.tab)
        what = "recuperate: ora sono tra le salvate" if new == KEEP else "segnate da eliminare"
        self.toast.show_message(f"{plural(len(photos), 'foto', 'foto')} {what}.")

    def reset_choices(self):
        if dialogs.confirm(self, "Ricominciare da capo?",
                           "Le scelte fatte su queste foto verranno dimenticate. I file non cambiano.",
                           "Ricomincia", "primary"):
            self.session.reset()
            self.go_swipe()

    def confirm_trash(self):
        photos = self.session.of(DELETE)
        if not photos or not dialogs.confirm(
                self, f"Spostare {len(photos)} foto nel Cestino?",
                f"Libererai fino a {fmt_size(sum(p.size for p in photos))} quando svuoterai il Cestino. "
                "Finché non lo svuoti puoi ripristinarle.", "Sposta nel Cestino"):
            return
        self.start_trash(photos)

    def start_trash(self, photos):
        def work(progress, cancelled):
            return engine.trash(photos, progress, cancelled)

        def done(res: engine.Result):
            self.session.remove(res.done)
            self.go_review()
            msg = f"{len(res.done)} foto nel Cestino ({fmt_size(res.bytes)})."
            if res.cancelled:
                msg = "Interrotto. " + msg
            self.toast.show_message(msg, 6000)
            self._report(res, "Alcune foto non sono state spostate",
                         "Sono rimaste al loro posto e restano segnate da eliminare.")

        self._run(work, done, "Sposto nel Cestino…", "{0} di {1}", on_error=self._operation_failed)

    def copy_kept(self):
        photos = self.session.of(KEEP)
        if not photos:
            return
        folder = QFileDialog.getExistingDirectory(self, "Dove copio le foto salvate?",
                                                  self.settings["copy_dir"])
        if folder:
            self.start_copy(photos, folder)

    def start_copy(self, photos, folder: str):
        self.settings["copy_dir"] = folder

        def work(progress, cancelled):
            return engine.copy_photos(photos, folder, progress, cancelled)

        def done(res: engine.Result):
            self.go_review()
            msg = f"{len(res.done)} foto copiate."
            if res.cancelled:
                msg = "Interrotto. " + msg
            self.toast.show_message(msg, 6000)
            if res.done:
                open_path(folder)
            self._report(res, "Alcune foto non sono state copiate",
                         "Controlla lo spazio libero e i permessi della cartella di destinazione.")

        self._run(work, done, "Copio le foto salvate…", "{0} di {1}", on_error=self._operation_failed)

    def _report(self, res: engine.Result, title: str, summary: str):
        if res.failed:
            details = "\n".join(f"{p.path}\n    {why}" for p, why in res.failed)
            dialogs.problems(self, title, f"{len(res.failed)} foto. {summary}", details)

    def _operation_failed(self, message: str):
        self.go_review()
        dialogs.problems(self, "Operazione non riuscita",
                         "Controlla che la cartella sia raggiungibile e riprova.", message)

    # ================= chiusura ========================================
    def showEvent(self, e):
        theme.dark_titlebar(self)
        super().showEvent(e)

    def closeEvent(self, e):
        if self.task:
            self.task.stop.set()  # ci si ferma tra un file e l'altro, mai a metà
            self.task.wait()
        self.settings["maximized"] = self.isMaximized()
        self.settings["geometry"] = bytes(self.saveGeometry().toBase64()).decode()
        for loader in (self.view_loader, self.full_loader, self.thumb_loader):
            loader.shutdown()
        super().closeEvent(e)
