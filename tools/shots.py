"""Prova end-to-end dell'interfaccia con foto finte, e screenshot.

    python tools/shots.py <cartella-di-lavoro>

Usa il VERO Cestino di Windows, ma solo per i file finti creati qui.
"""
import os
import shutil
import sys
import time
from pathlib import Path

work = Path(sys.argv[1]).resolve()
shutil.rmtree(work, ignore_errors=True)
work.mkdir(parents=True)
os.environ["SWIPEFOTO_DATA"] = str(work / "dati")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image, ImageDraw  # noqa: E402
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog  # noqa: E402

import dialogs  # noqa: E402
from engine import DELETE, KEEP  # noqa: E402
from ui import MainWindow  # noqa: E402

photos = work / "Vacanze"
photos.mkdir()
for i, (top, bottom) in enumerate([("#5aa9e6", "#2d6a4f"), ("#ff9f68", "#6a2c70"), ("#9bd1e5", "#e9c46a"),
                                    ("#1d3557", "#457b9d"), ("#ffd6a5", "#bc4749"), ("#a8dadc", "#1b4332")]):
    im = Image.new("RGB", (1800, 1200), top)
    d = ImageDraw.Draw(im)
    d.polygon([(0, 1200), (0, 800), (600, 420), (1100, 850), (1450, 620), (1800, 900), (1800, 1200)], fill=bottom)
    d.ellipse((1250, 150, 1480, 380), fill="#fff3b0")
    im.save(photos / f"IMG_{i + 1:04}.jpg", quality=90)
(photos / "IMG_0007.jpg").write_bytes(b"rovinata")

shots = work / "shot"
shots.mkdir()
app = QApplication([])
app.setStyle("Fusion")


def wait(cond=lambda: False, t=8.0):
    end = time.time() + t
    while time.time() < end:
        app.processEvents()
        if cond():
            break
        time.sleep(0.01)
    for _ in range(40):
        app.processEvents()
        time.sleep(0.01)


def shot(name):
    wait(t=0.2)
    w.grab().save(str(shots / f"{name}.png"))


def loaded():
    return w.session.current is not None and w.view_loader.get(w.session.current) is not None


def drag(dx, dy=0, release=True):
    c = QPointF(w.deck.rect().center())
    left = Qt.MouseButton.LeftButton
    none = Qt.KeyboardModifier.NoModifier

    def send(kind, pos, btn, held):
        app.sendEvent(w.deck, QMouseEvent(kind, pos, w.deck.mapToGlobal(pos), btn, held, none))

    send(QEvent.Type.MouseButtonPress, c, left, left)
    send(QEvent.Type.MouseMove, c + QPointF(dx, dy), Qt.MouseButton.NoButton, left)
    if release:
        send(QEvent.Type.MouseButtonRelease, c + QPointF(dx, dy), left, Qt.MouseButton.NoButton)


w = MainWindow(app)
w.show()
w.resize(1080, 760)
w.set_theme("dark")
shot("01-inizio-scuro")
w.set_theme("light")
shot("02-inizio-chiaro")

(work / "vuota").mkdir()
w.open_sources([str(work / "vuota")])
wait(lambda: w.task is None)
assert w.pages.currentWidget() is w.home and "Nessuna foto" in w.home_message.text()
shot("03-cartella-vuota")

w.set_theme("dark")
w.open_sources([str(photos)])
wait(lambda: w.task is None and loaded())
assert w.pages.currentWidget() is w.swipe and len(w.session.queue) == 7
shot("04-swipe-scuro")

drag(40)  # sotto soglia: non decide
wait(t=0.4)
assert w.session.done == 0
drag(210, release=False)
shot("05-trascina-salva")
drag(210)  # rilascia
wait(loaded)
assert len(w.session.of(KEEP)) == 1, "swipe a destra"
drag(-400)
wait(loaded)
assert len(w.session.of(DELETE)) == 1, "swipe a sinistra"
drag(0, -400)  # verso l'alto non esiste più: non decide
wait(t=0.4)
assert w.session.done == 2, "il gesto in alto non deve decidere"

w.deck.setFocus()
for key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
    wait(loaded)
    QTest.keyClick(w.deck, key)
    wait(t=0.3)
assert (len(w.session.of(DELETE)), len(w.session.of(KEEP))) == (2, 2), "frecce"
assert not hasattr(w, "skip_btn")
QTest.keyClick(w.deck, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
wait(loaded)
assert len(w.session.of(KEEP)) == 1, "annulla"

w.set_theme("light")
wait(loaded)
shot("06-swipe-chiaro")
w.resize(760, 560)
wait(t=0.5)
assert w.height() <= 560 and w.deck.height() >= 240, ("swipe a finestra minima", w.height(), w.deck.height())
shot("06b-swipe-minimo")
w.resize(1080, 760)
wait(t=0.3)
w.open_zoom()
wait(lambda: w.zoom.pix is not None)
shot("07-zoom")
w.close_zoom()

# decide tutto: la rovinata deve mostrare il messaggio d'errore
saw_error = False
while w.session.current:
    wait(loaded)
    if w.session.current.name == "IMG_0007.jpg":
        assert w.deck.error
        shot("08-foto-rovinata")
        saw_error = True
    w.act(DELETE)
    wait(t=0.3)
assert saw_error and w.pages.currentWidget() is w.review

w.set_theme("dark")
w._show_tab(DELETE)
wait(lambda: not w._thumb_items)
shot("09-riepilogo-scuro")
w.grid.setFocus()
w.grid.setCurrentRow(0)
QTest.keyClick(w.grid, Qt.Key.Key_Right)
assert w.grid.currentRow() == 1, "frecce nella griglia"
w.grid.clearSelection()
before = len(w.session.of(DELETE))
w.grid.item(0).setSelected(True)
w.change_selected()
assert len(w.session.of(DELETE)) == before - 1, "recupera"
w.set_theme("light")
w._show_tab(DELETE)
wait(lambda: not w._thumb_items)
shot("10-riepilogo-chiaro")

dest = work / "salvate"
kept = len(w.session.of(KEEP))
import ui  # noqa: E402
ui.open_path = lambda p: None
w.start_copy(w.session.of(KEEP), str(dest))
wait(lambda: w.task is None)
assert len(list(dest.iterdir())) == kept, "copia"

gone = [p.path for p in w.session.of(DELETE)]
w.start_trash(w.session.of(DELETE))
wait(lambda: w.task is None)
assert gone and not any(os.path.exists(p) for p in gone), "Cestino"
assert not w.session.of(DELETE) and len(list(photos.iterdir())) == kept
shot("11-dopo-cestino")

# dialoghi: si fotografano senza bloccare
for name, call in (("12-informazioni", lambda: dialogs.about(w)),
                   ("13-impostazioni", lambda: dialogs.settings_dialog(w)),
                   ("14-conferma", lambda: dialogs.confirm(w, "Spostare 3 foto nel Cestino?",
                                                           "Finché non lo svuoti puoi ripristinarle.",
                                                           "Sposta nel Cestino"))):
    original = QDialog.exec

    def fake(self, name=name):
        self.show()
        wait(t=0.2)
        self.grab().save(str(shots / f"{name}.png"))
        self.close()
        return 0

    QDialog.exec = fake
    call()
    QDialog.exec = original

many = work / "tante"
many.mkdir()
for i in range(400):
    Image.new("RGB", (64, 48), (i % 255, 90, 120)).save(many / f"m{i}.jpg")
w.open_sources([str(many)])
wait(lambda: w.task is None)
w.session.change(w.session.photos, DELETE)
w.go_review()
wait(t=1.5)
first = 400 - len(w._thumb_items)
assert 0 < first < 200, ("miniature iniziali", first)
w.grid.scrollToBottom()
wait(t=1.5)
assert w.grid.item(399).data(Qt.ItemDataRole.UserRole).name == "m399.jpg"
assert f"{w.session.photos[399].key}|{w.session.photos[399].mtime_ns}" not in w._thumb_items, "miniature dopo scroll"

w.go_home()
w.resize(760, 560)
wait(t=0.4)
assert w.drop.geometry().bottom() < w.recursive_box.geometry().top(), "opzioni sovrapposte al riquadro"
shot("15-inizio-minimo")
w.go_home("Nessuna foto trovata. Scegli un'altra cartella.")
wait(t=0.4)
assert w.drop.geometry().bottom() < w.recursive_box.geometry().top(), "sovrapposizione con avviso"
shot("15b-minimo-avviso")
w.open_sources([str(photos)])
wait(lambda: w.task is None)
shot("16-ripresa-minimo")
w.close()
print("OK", len(gone), "file finti nel Cestino,", kept, "salvati. Screenshot in", shots)
