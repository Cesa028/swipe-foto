"""SwipeFoto - logica senza interfaccia: scansione, scelte, immagini, Cestino e copia."""
from __future__ import annotations

import os
import re
import shutil
import stat
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import pi_heif
from PIL import Image, ImageCms, ImageOps
from PySide6.QtCore import QFile
from PySide6.QtGui import QImage

from common import DATA_DIR, IMAGE_EXT, log, read_json, write_json

pi_heif.register_heif_opener()
Image.MAX_IMAGE_PIXELS = 250_000_000  # panorami grandi si aprono, file "bomba" no

KEEP, DELETE = "keep", "delete"
ORDERS = {"name": "Per nome", "oldest": "Prima le più vecchie", "newest": "Prima le più recenti",
          "largest": "Prima le più pesanti"}


@dataclass(frozen=True)
class Photo:
    path: str
    size: int
    mtime_ns: int

    @property
    def name(self) -> str:
        return os.path.basename(self.path)

    @property
    def key(self) -> str:
        return os.path.normcase(self.path)


def is_image(path: str) -> bool:
    return os.path.splitext(path)[1].lower() in IMAGE_EXT


def _natural(text: str):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", text.casefold())]


def sort_photos(photos: list[Photo], order: str) -> list[Photo]:
    if order == "oldest":
        return sorted(photos, key=lambda p: (p.mtime_ns, p.key))
    if order == "newest":
        return sorted(photos, key=lambda p: (-p.mtime_ns, p.key))
    if order == "largest":
        return sorted(photos, key=lambda p: (-p.size, p.key))
    return sorted(photos, key=lambda p: (_natural(os.path.dirname(p.path)), _natural(p.name)))


def _skip_dir(entry: os.DirEntry) -> bool:
    """Cartelle nascoste/di sistema (Cestino compreso) e collegamenti: non si esplorano."""
    if entry.name.startswith((".", "$")):
        return True
    try:
        st = entry.stat(follow_symlinks=False)
    except OSError:
        return True
    attrs = getattr(st, "st_file_attributes", 0)
    return bool(attrs & (stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM
                         | stat.FILE_ATTRIBUTE_REPARSE_POINT))


def scan(sources: list[str], recursive: bool, order: str = "name", cancelled=lambda: False,
         progress=lambda n: None) -> tuple[list[Photo], int]:
    """Foto contenute in cartelle e/o file indicati. Ritorna (foto, cartelle non leggibili)."""
    found: dict[str, Photo] = {}
    errors = 0

    def add(path: str, st: os.stat_result):
        photo = Photo(path, st.st_size, st.st_mtime_ns)
        if photo.key not in found:
            found[photo.key] = photo
            if len(found) % 100 == 0:
                progress(len(found))

    for src in sources:
        src = os.path.abspath(src)
        if os.path.isfile(src):
            if is_image(src):
                try:
                    add(src, os.stat(src))
                except OSError:
                    errors += 1
            continue
        stack = [src]
        while stack and not cancelled():
            folder = stack.pop()
            try:
                with os.scandir(folder) as entries:
                    for e in entries:
                        if cancelled():
                            break
                        try:
                            if e.is_dir(follow_symlinks=False):
                                if recursive and not _skip_dir(e):
                                    stack.append(e.path)
                            elif e.is_file(follow_symlinks=False) and is_image(e.name):
                                add(e.path, e.stat())
                        except OSError:
                            errors += 1
            except OSError:
                log.warning("Cartella non leggibile: %s", folder)
                errors += 1
    progress(len(found))
    return sort_photos(list(found.values()), order), errors


class Session:
    """Scelte dell'utente. Salvate su disco a ogni passo: chiudendo non si perde nulla.

    Una scelta vale solo se il file è rimasto identico (stessa dimensione e data).
    """

    def __init__(self, store: Path | None = None):
        self.store = store or DATA_DIR / "state.json"
        data = read_json(self.store)
        self.sources: list[str] = [s for s in data.get("sources", []) if isinstance(s, str)]
        self.saved: dict[str, list] = {k: v for k, v in data.get("decisions", {}).items()
                                       if isinstance(v, list) and len(v) == 3}
        self.photos: list[Photo] = []
        self.queue: list[Photo] = []       # ancora da decidere; la prima è quella a schermo
        self.history: list[tuple[str, Photo]] = []

    def load(self, photos: list[Photo], sources: list[str]):
        self.photos = list(photos)
        self.sources = list(sources)
        self.queue = [p for p in self.photos if self.decision(p) is None]
        self.history = []
        self.save()

    def save(self) -> bool:
        return write_json(self.store, {"sources": self.sources, "decisions": self.saved})

    def decision(self, photo: Photo) -> str | None:
        rec = self.saved.get(photo.key)
        if rec and rec[1] == photo.size and rec[2] == photo.mtime_ns and rec[0] in (KEEP, DELETE):
            return rec[0]
        return None

    def _set(self, photo: Photo, decision: str | None):
        if decision is None:
            self.saved.pop(photo.key, None)
        else:
            self.saved[photo.key] = [decision, photo.size, photo.mtime_ns]

    @property
    def current(self) -> Photo | None:
        return self.queue[0] if self.queue else None

    def upcoming(self, n: int) -> list[Photo]:
        return self.queue[:n]

    def decide(self, decision: str) -> Photo | None:
        if not self.queue:
            return None
        photo = self.queue.pop(0)
        self._set(photo, decision)
        self.history.append((decision, photo))
        self.save()
        return photo

    def undo(self) -> tuple[str, Photo] | None:
        if not self.history:
            return None
        decision, photo = self.history.pop()
        self._set(photo, None)
        self.save()
        self.queue.insert(0, photo)
        return decision, photo

    def change(self, photos: list[Photo], decision: str):
        """Cambia idea dalla schermata di riepilogo."""
        for p in photos:
            self._set(p, decision)
        self.history = []
        self.save()

    def remove(self, photos: list[Photo]):
        """Toglie dalla sessione foto ormai spostate nel Cestino."""
        gone = {p.key for p in photos}
        for key in gone:
            self.saved.pop(key, None)
        self.photos = [p for p in self.photos if p.key not in gone]
        self.queue = [p for p in self.queue if p.key not in gone]
        self.history = [h for h in self.history if h[1].key not in gone]
        self.save()

    def reset(self):
        """Dimentica le scelte sulle foto caricate."""
        for p in self.photos:
            self.saved.pop(p.key, None)
        self.queue = list(self.photos)
        self.history = []
        self.save()

    def of(self, decision: str) -> list[Photo]:
        return [p for p in self.photos if self.decision(p) == decision]

    @property
    def done(self) -> int:
        return len(self.photos) - len(self.queue)


@dataclass
class Loaded:
    image: QImage
    width: int
    height: int
    taken: datetime | None


def _taken(im: Image.Image) -> datetime | None:
    try:
        exif = im.getexif()
        raw = exif.get_ifd(0x8769).get(0x9003) or exif.get(0x0132)
        return datetime.strptime(str(raw)[:19], "%Y:%m:%d %H:%M:%S") if raw else None
    except Exception:  # EXIF malformati sono comuni e non devono impedire di vedere la foto
        return None


def load_image(path: str, max_px: int | None = 2200) -> Loaded:
    """Apre, raddrizza secondo l'EXIF e ridimensiona. max_px=None: risoluzione piena."""
    with Image.open(path) as im:
        width, height = im.size
        taken = _taken(im)
        if im.getexif().get(0x0112) in (5, 6, 7, 8):
            width, height = height, width
        icc = im.info.get("icc_profile")
        if max_px:
            im.draft("RGB", (max_px, max_px))  # JPEG: decodifica già ridotta, molto più veloce
        im = ImageOps.exif_transpose(im)
        if max_px:
            im.thumbnail((max_px, max_px), Image.Resampling.LANCZOS)
        if icc and im.mode in ("RGB", "RGBA"):
            try:  # profili ampi (es. iPhone) -> sRGB, altrimenti colori slavati
                import io
                im = ImageCms.profileToProfile(im, ImageCms.ImageCmsProfile(io.BytesIO(icc)),
                                               ImageCms.createProfile("sRGB"), outputMode=im.mode)
            except (ImageCms.PyCMSError, OSError, ValueError):
                pass
        rgba = im.convert("RGBA")
        qimg = QImage(rgba.tobytes(), rgba.width, rgba.height, rgba.width * 4,
                      QImage.Format.Format_RGBA8888).copy()
    return Loaded(qimg, width, height, taken)


def unchanged(photo: Photo) -> str | None:
    """None se il file è ancora quello visto dall'utente, altrimenti il motivo."""
    try:
        st = os.stat(photo.path)
    except FileNotFoundError:
        return "il file non esiste più"
    except OSError:
        return "il file non è accessibile"
    if st.st_size != photo.size or st.st_mtime_ns != photo.mtime_ns:
        return "il file è stato modificato dopo la scelta"
    return None


def _move_to_trash(path: str) -> bool:
    # Qt rifiuta di cancellare in modo definitivo: dove il Cestino non c'è, ritorna False
    result = QFile.moveToTrash(path)
    return bool(result[0] if isinstance(result, tuple) else result)


@dataclass
class Result:
    done: list[Photo]
    failed: list[tuple[Photo, str]]
    bytes: int = 0
    cancelled: bool = False


def trash(photos: list[Photo], progress=lambda i, n: None, cancelled=lambda: False,
          mover=_move_to_trash) -> Result:
    res = Result([], [])
    for i, p in enumerate(photos):
        if cancelled():
            res.cancelled = True
            break
        reason = unchanged(p)
        if reason is None and not mover(p.path):
            reason = "Windows non l'ha spostato nel Cestino (file in uso, protetto o unità senza Cestino)"
        if reason is None:
            res.done.append(p)
            res.bytes += p.size
        else:
            log.warning("Cestino: %s: %s", p.path, reason)
            res.failed.append((p, reason))
        progress(i + 1, len(photos))
    return res


def free_name(folder: str, name: str) -> str:
    stem, ext = os.path.splitext(name)
    candidate, n = os.path.join(folder, name), 2
    while os.path.exists(candidate):
        candidate = os.path.join(folder, f"{stem} ({n}){ext}")
        n += 1
    return candidate


def _already_there(photo: Photo, folder: str) -> bool:
    target = os.path.join(folder, photo.name)
    try:
        st = os.stat(target)
    except OSError:
        return False
    return st.st_size == photo.size and abs(st.st_mtime_ns - photo.mtime_ns) < 2_000_000_000


def copy_photos(photos: list[Photo], folder: str, progress=lambda i, n: None,
                cancelled=lambda: False) -> Result:
    """Copia senza mai sovrascrivere: a nomi uguali aggiunge (2), (3)..."""
    res = Result([], [])
    os.makedirs(folder, exist_ok=True)
    for i, p in enumerate(photos):
        if cancelled():
            res.cancelled = True
            break
        target = None
        try:
            if not _already_there(p, folder):
                target = free_name(folder, p.name)
                shutil.copy2(p.path, target)
            res.done.append(p)
            res.bytes += p.size
        except OSError as e:
            log.warning("Copia: %s: %s", p.path, e)
            if target and os.path.exists(target):
                try:  # copia a metà: è un file nostro appena creato
                    os.remove(target)
                except OSError:
                    pass
            res.failed.append((p, e.strerror or "copia non riuscita"))
        progress(i + 1, len(photos))
    return res
