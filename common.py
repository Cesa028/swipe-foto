"""SwipeFoto - costanti, percorsi, impostazioni, log e piccole utilità."""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

APP_NAME = "SwipeFoto"
APP_VERSION = "1.1.0"
APP_AUTHOR = "Cesa028"
FROZEN = bool(getattr(sys, "frozen", False))
APP_DIR = Path(sys.executable).parent if FROZEN else Path(__file__).resolve().parent
# SWIPEFOTO_DATA permette ai test di non toccare i dati veri
DATA_DIR = Path(os.environ.get("SWIPEFOTO_DATA")
                or Path(os.environ.get("APPDATA", str(Path.home()))) / APP_NAME)

IMAGE_EXT = frozenset({".jpg", ".jpeg", ".jfif", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff",
                       ".heic", ".heif", ".avif"})

log = logging.getLogger(APP_NAME)


def setup_logging():
    if log.handlers:
        return
    log.setLevel(logging.INFO)
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        h = RotatingFileHandler(DATA_DIR / "log.txt", maxBytes=300_000, backupCount=1, encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s  %(levelname)s  %(message)s"))
        log.addHandler(h)
    except OSError:
        log.addHandler(logging.NullHandler())


def read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        log.exception("File non leggibile: %s", path)
        # si conserva una copia: il prossimo salvataggio lo sovrascriverebbe
        try:
            os.replace(path, path.with_suffix(path.suffix + ".rovinato"))
        except OSError:
            pass
        return {}


def write_json(path: Path, data: dict) -> bool:
    """Scrittura atomica: o tutto il file nuovo, o resta quello vecchio."""
    tmp = path.with_suffix(path.suffix + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
        return True
    except OSError:
        log.exception("Salvataggio fallito: %s", path)
        return False


class Settings:
    DEFAULTS = {"theme": "system", "recursive": True, "order": "name", "geometry": "",
                "maximized": False, "copy_dir": ""}

    def __init__(self):
        self.path = DATA_DIR / "settings.json"
        stored = read_json(self.path)
        self.data = {k: stored[k] if isinstance(stored.get(k), type(v)) else v
                     for k, v in self.DEFAULTS.items()}

    def __getitem__(self, key):
        return self.data[key]

    def __setitem__(self, key, value):
        if self.data.get(key) != value:
            self.data[key] = value
            write_json(self.path, self.data)


def fmt_size(n: int) -> str:
    value = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            digits = 0 if unit in ("B", "KB") else 1
            return f"{value:.{digits}f} {unit}".replace(".", ",")
        value /= 1024
    return str(n)


def plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def reveal(path: str):
    """Mostra il file in Esplora risorse (o apre la sua cartella)."""
    p = os.path.normpath(path)
    if os.path.isfile(p):
        subprocess.Popen(f'explorer /select,"{p}"')
    else:
        open_path(os.path.dirname(p))


def open_path(path):
    if path and os.path.exists(path):
        os.startfile(os.path.abspath(path))


def open_recycle_bin():
    subprocess.Popen(["explorer", "shell:RecycleBinFolder"])
