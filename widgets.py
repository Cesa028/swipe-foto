"""SwipeFoto - componenti: caricamento in background, carte con swipe, sfondo, avvisi."""
from __future__ import annotations

from collections import OrderedDict

from PySide6.QtCore import (QEasingCurve, QObject, QPointF, QRectF, QRunnable, QSize, Qt, QThreadPool,
                            QTimer, QVariantAnimation, Signal)
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QLabel, QSizePolicy, QWidget

import engine
import icons
import theme
from common import log
from engine import DELETE, KEEP
from theme import P


class _Bridge(QObject):
    loaded = Signal(str, object, str)  # chiave, Loaded | None, errore


class _Job(QRunnable):
    def __init__(self, bridge, key, path, max_px):
        super().__init__()
        self.bridge, self.key, self.path, self.max_px = bridge, key, path, max_px

    def run(self):
        try:
            result, error = engine.load_image(self.path, self.max_px), ""
        except FileNotFoundError:
            result, error = None, "Il file non esiste più."
        except PermissionError:
            result, error = None, "Windows non permette di leggere questo file."
        except MemoryError:
            result, error = None, "Immagine troppo grande per la memoria disponibile."
        except Exception as e:  # file rovinati: qualsiasi errore dei decoder
            log.warning("Immagine non apribile: %s: %s", self.path, e)
            result, error = None, "Il file è rovinato o in un formato non riconosciuto."
        try:
            self.bridge.loaded.emit(self.key, result, error)
        except RuntimeError:  # finestra già chiusa
            pass


class Loader(QObject):
    """Decodifica fuori dal thread dell'interfaccia, con una piccola memoria."""
    ready = Signal(str)

    def __init__(self, max_px: int | None, capacity: int, threads: int = 2, parent=None):
        super().__init__(parent)
        self.max_px, self.capacity = max_px, capacity
        self.cache: OrderedDict[str, tuple] = OrderedDict()
        self.pending: set[str] = set()
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(threads)
        self.bridge = _Bridge()
        self.bridge.loaded.connect(self._done)

    def get(self, photo: engine.Photo):
        """(Loaded | None, errore) se pronta, altrimenti None e la richiede."""
        key = f"{photo.key}|{photo.mtime_ns}"
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key]
        if key not in self.pending:
            self.pending.add(key)
            self.pool.start(_Job(self.bridge, key, photo.path, self.max_px))
        return None

    def _done(self, key, result, error):
        self.pending.discard(key)
        self.cache[key] = (result, error)
        while len(self.cache) > self.capacity:
            self.cache.popitem(last=False)
        self.ready.emit(key)

    def clear(self):
        self.pool.clear()
        self.cache.clear()
        self.pending.clear()

    def shutdown(self):
        self.pool.clear()
        self.pool.waitForDone(3000)


def ambient_of(pix: QPixmap) -> QPixmap:
    """Rimpicciolire a pochi pixel e ringrandire: sfocatura economica per gli sfondi."""
    smooth = Qt.TransformationMode.SmoothTransformation
    ignore = Qt.AspectRatioMode.IgnoreAspectRatio
    return pix.scaled(12, 12, ignore, smooth).scaled(96, 96, ignore, smooth)


def draw_cover(p: QPainter, pix: QPixmap, rect: QRectF):
    """Riempie il riquadro ritagliando, senza deformare."""
    scale = max(rect.width() / pix.width(), rect.height() / pix.height())
    w, h = rect.width() / scale, rect.height() / scale
    p.drawPixmap(rect, pix, QRectF((pix.width() - w) / 2, (pix.height() - h) / 2, w, h))


def illustration(dpr: float = 2.0) -> QPixmap:
    """Due carte inclinate: dice "swipe" senza bisogno di parole."""
    pm = QPixmap(int(200 * dpr), int(130 * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    p.setPen(Qt.PenStyle.NoPen)
    for x, angle, color, name in ((68, -12, P.delete_btn, "trash"), (132, 12, P.keep_btn, "heart")):
        p.save()
        p.translate(x, 66)
        p.rotate(angle)
        p.setBrush(QColor(color))
        p.drawRoundedRect(QRectF(-38, -52, 76, 104), 16, 16)
        p.drawPixmap(-16, -16, icons.pixmap(name, "#ffffff", 32))
        p.restore()
    p.end()
    return pm


class AmbientPage(QWidget):
    """Sfondo con i colori della foto, velato col colore del tema per tenere il contrasto."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._key = None
        self._ambient: QPixmap | None = None

    def set_photo(self, pix: QPixmap | None):
        key = None if pix is None else pix.cacheKey()
        if key != self._key:
            self._key = key
            self._ambient = None if pix is None else ambient_of(pix)
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if self._ambient is not None:
            draw_cover(p, self._ambient, QRectF(self.rect()))
        veil = QColor(P.bg)
        veil.setAlphaF(0.82 if self._ambient is not None else 1.0)
        p.fillRect(self.rect(), veil)


class SwipeDeck(QWidget):
    """La foto corrente come carta trascinabile: a destra salva, a sinistra elimina."""
    swiped = Signal(str)       # KEEP | DELETE
    zoomRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(320, 240)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.animate = not theme.reduced_motion()
        self.pix: QPixmap | None = None
        self.next_pix: QPixmap | None = None
        self.message = ""
        self.error = False
        self.offset = QPointF()
        self.ghost = None  # (pixmap, offset partenza, offset arrivo, avanzamento)
        self._ambients: dict[int, QPixmap] = {}
        self._press: QPointF | None = None
        self._wheel = 0
        self._wheel_locked = False

        self._back = QVariantAnimation(self, duration=theme.DUR_BASE)
        self._back.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._back.valueChanged.connect(self._set_offset)
        self._fly = QVariantAnimation(self, duration=theme.DUR_BASE)
        self._fly.setStartValue(0.0)
        self._fly.setEndValue(1.0)
        self._fly.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fly.valueChanged.connect(self._fly_step)
        self._fly.finished.connect(self._fly_end)
        self._wheel_idle = QTimer(self, singleShot=True, interval=220)
        self._wheel_idle.timeout.connect(self._wheel_end)

    # ---- contenuto -----------------------------------------------------
    def set_content(self, pix: QPixmap | None, message: str = "", error: bool = False,
                    next_pix: QPixmap | None = None):
        self.pix, self.message, self.error, self.next_pix = pix, message, error, next_pix
        self.update()

    @property
    def threshold(self) -> float:
        return max(110.0, self.width() * 0.18)

    # ---- azioni --------------------------------------------------------
    def fling(self, action: str):
        """Anima l'uscita della carta attuale e avvisa subito: l'input non aspetta l'animazione."""
        if self.animate:
            side = 1 if action == KEEP else -1
            self._fly.stop()
            self.ghost = [self.pix, QPointF(self.offset), QPointF(side * self.width(), self.offset.y()), 0.0]
            self._fly.start()
        self._back.stop()
        self.offset = QPointF()
        self.swiped.emit(action)
        self.update()

    def come_back(self, action: str):
        """Annulla: la carta rientra dal lato da cui era uscita."""
        if not self.animate:
            return
        start = QPointF(self.width() * (0.7 if action == KEEP else -0.7), 0)
        self._fly.stop()
        self.ghost = None
        self._animate_back(start)

    def _animate_back(self, start: QPointF):
        self._back.stop()
        if not self.animate:
            self._set_offset(QPointF())
            return
        self._back.setStartValue(start)
        self._back.setEndValue(QPointF())
        self._back.start()

    def _set_offset(self, value):
        self.offset = QPointF(value)
        self.update()

    def _fly_step(self, t):
        if self.ghost:
            self.ghost[3] = float(t)
            self.update()

    def _fly_end(self):
        self.ghost = None
        self.update()

    def _release(self):
        dx = self.offset.x()
        if dx > self.threshold:
            self.fling(KEEP)
        elif dx < -self.threshold:
            self.fling(DELETE)
        else:
            self._animate_back(self.offset)

    # ---- mouse, touch (come mouse) e touchpad --------------------------
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and (self.pix or self.error):
            self._back.stop()
            self._press = e.position() - self.offset
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, e):
        if self._press is not None:
            self._set_offset(e.position() - self._press)

    def mouseReleaseEvent(self, e):
        if self._press is not None and e.button() == Qt.MouseButton.LeftButton:
            self._press = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            self._release()

    def mouseDoubleClickEvent(self, e):
        self._press = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.offset = QPointF()
        if self.pix:
            self.zoomRequested.emit()

    def wheelEvent(self, e):
        dx = e.angleDelta().x()
        if abs(dx) <= abs(e.angleDelta().y()) or not (self.pix or self.error):
            e.ignore()
            return
        e.accept()
        self._wheel_idle.start()
        if self._wheel_locked:  # inerzia dello stesso gesto: una sola decisione
            return
        self._wheel += dx
        self._set_offset(QPointF(self._wheel * 0.5, 0))
        if abs(self.offset.x()) > self.threshold:
            self._wheel_locked = True
            self._wheel = 0
            self._release()

    def _wheel_end(self):
        if not self._wheel_locked and self._wheel:
            self._animate_back(self.offset)
        self._wheel, self._wheel_locked = 0, False

    # ---- disegno -------------------------------------------------------
    def _card_rect(self) -> QRectF:
        area = QRectF(self.rect()).adjusted(theme.SP_6, theme.SP_3, -theme.SP_6, -theme.SP_5)
        width = min(area.width(), area.height() * 1.5)
        rect = QRectF(0, 0, width, area.height())
        rect.moveCenter(area.center())
        return rect

    def _ambient(self, pix: QPixmap) -> QPixmap:
        key = pix.cacheKey()
        if key not in self._ambients:
            if len(self._ambients) >= 6:
                self._ambients.pop(next(iter(self._ambients)))
            self._ambients[key] = ambient_of(pix)
        return self._ambients[key]

    def _draw_card(self, p: QPainter, pix, offset: QPointF, opacity=1.0, scale=1.0,
                   message: str = "", error: bool = False):
        rect = self._card_rect()
        p.save()
        p.setOpacity(opacity)
        p.translate(rect.center() + QPointF(offset.x(), offset.y() * 0.4))
        if self.width():
            p.rotate(max(-12.0, min(12.0, offset.x() / self.width() * 18)))
        p.scale(scale, scale)
        r = QRectF(-rect.width() / 2, -rect.height() / 2, rect.width(), rect.height())
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(1, 9):  # ombra morbida
            p.setBrush(QColor(0, 0, 0, P.shadow // (i * 5)))
            p.drawRoundedRect(r.adjusted(-i, -i + 6, i, i + 6), theme.R_LG + i, theme.R_LG + i)
        path = QPainterPath()
        path.addRoundedRect(r, theme.R_LG, theme.R_LG)
        p.fillPath(path, QColor(P.card))
        p.setClipPath(path)
        if pix is not None:
            # la foto si vede intera; i bordi vuoti prendono i suoi colori
            draw_cover(p, self._ambient(pix), r)
            p.fillRect(r, QColor(0, 0, 0, 90))
            size = pix.deviceIndependentSize()
            fit = min(r.width() / size.width(), r.height() / size.height(), 2.0)
            target = QRectF(0, 0, size.width() * fit, size.height() * fit)
            target.moveCenter(r.center())
            p.drawPixmap(target, pix, QRectF(pix.rect()))
        elif message:
            box = r.adjusted(theme.SP_8, theme.SP_8, -theme.SP_8, -theme.SP_8)
            if error:
                p.drawPixmap(int(box.center().x()) - 24, int(box.top()) + theme.SP_4,
                             icons.pixmap("alert", P.warn, 48))
                box.setTop(box.top() + 72)
            p.setPen(QColor(P.text2))
            p.drawText(box, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, message)
        self._draw_tilt(p, r, offset.x())
        p.restore()

    def _draw_tilt(self, p: QPainter, r: QRectF, dx: float):
        """Mentre si trascina la carta si colora e compare il timbro."""
        strength = min(1.0, abs(dx) / self.threshold)
        if strength < 0.08:
            return
        keep = dx > 0
        color = QColor(P.keep_btn if keep else P.delete_btn)
        tint = QColor(color)
        tint.setAlphaF(0.28 * strength)
        p.fillRect(r, tint)
        base = p.opacity()
        p.setOpacity(base * strength)
        p.setPen(QPen(color, 8))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r, theme.R_LG, theme.R_LG)
        text, name = ("SALVA", "heart") if keep else ("ELIMINA", "trash")
        font = QFont(self.font())
        font.setPointSize(20)
        font.setWeight(QFont.Weight.Black)
        p.setFont(font)
        width = p.fontMetrics().horizontalAdvance(text) + 88
        p.save()
        p.translate(r.left() + 40 + width / 2 if keep else r.right() - 40 - width / 2, r.top() + 70)
        p.rotate(-12 if keep else 12)
        badge = QRectF(-width / 2, -30, width, 60)
        p.setPen(QPen(QColor("#ffffff"), 3))
        p.setBrush(color)
        p.drawRoundedRect(badge, theme.R_SM, theme.R_SM)
        p.drawPixmap(int(badge.left()) + 18, -14, icons.pixmap(name, "#ffffff", 28))
        p.drawText(badge.adjusted(54, 0, -12, 0), Qt.AlignmentFlag.AlignCenter, text)
        p.restore()
        p.setOpacity(base)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        pull = min(1.0, abs(self.offset.x()) / self.threshold)
        if self.next_pix is not None and pull > 0:
            self._draw_card(p, self.next_pix, QPointF(), 0.55 + 0.45 * pull, 0.92 + 0.08 * pull)
        if self.pix is not None or self.message:
            self._draw_card(p, self.pix, self.offset, message=self.message, error=self.error)
        if self.ghost:
            pix, start, end, t = self.ghost
            self._draw_card(p, pix, start + (end - start) * t, 1.0 - t)
        if self.hasFocus() and self.offset.isNull() and not self.ghost:
            p.setPen(QPen(QColor(P.focus), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(self._card_rect().adjusted(-5, -5, 5, 5), theme.R_LG + 5, theme.R_LG + 5)


class ZoomView(QWidget):
    """Foto a grandezza reale: si trascina per spostarsi, clic destro / Esc / Z per chiudere."""
    closed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        self.setAccessibleName("Foto ingrandita")
        self.pix: QPixmap | None = None
        self.message = ""
        self.pos_ = QPointF()
        self._last: QPointF | None = None

    def set_image(self, image: QImage | None, message: str = ""):
        self.pix = QPixmap.fromImage(image) if image is not None else None
        if self.pix:
            self.pix.setDevicePixelRatio(self.devicePixelRatioF())
        self.message, self.pos_ = message, QPointF()
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.RightButton:
            self.closed.emit()
        else:
            self._last = e.position()

    def mouseMoveEvent(self, e):
        if self._last is not None and self.pix:
            self.pos_ += e.position() - self._last
            self._last = e.position()
            size = self.pix.deviceIndependentSize()
            mx = max(0.0, (size.width() - self.width()) / 2)
            my = max(0.0, (size.height() - self.height()) / 2)
            self.pos_ = QPointF(max(-mx, min(mx, self.pos_.x())), max(-my, min(my, self.pos_.y())))
            self.update()

    def mouseReleaseEvent(self, _):
        self._last = None

    def mouseDoubleClickEvent(self, _):
        self.closed.emit()

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(P.bg))
        if self.pix:
            size = self.pix.deviceIndependentSize()
            p.drawPixmap(QPointF((self.width() - size.width()) / 2,
                                 (self.height() - size.height()) / 2) + self.pos_, self.pix)
        else:
            p.setPen(QColor(P.text2))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.message)


class Toast(QLabel):
    """Avviso non invasivo in basso; non ruba il focus."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(self.hide)
        self.hide()

    def show_message(self, text: str, ms: int = 3500):
        self.setStyleSheet(f"background:{P.surf2}; color:{P.text}; border:1px solid {P.border_hi}; "
                           f"border-radius:{theme.R_MD}px; padding:{theme.SP_3}px {theme.SP_4}px;")
        self.setText(text)
        self.setAccessibleName(text)
        self.place()
        self.show()
        self.raise_()
        self.timer.start(ms)

    def place(self):
        parent = self.parentWidget()
        width = min(480, parent.width() - 2 * theme.SP_6)
        self.setFixedWidth(width)
        self.adjustSize()
        self.move((parent.width() - width) // 2, parent.height() - self.height() - 100)
