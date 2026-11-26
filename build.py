"""
Build di SwipeFoto:  python build.py  ->  dist/SwipeFoto-Setup-<versione>.exe

Richiede: pip install -r requirements.txt pyinstaller  e Inno Setup 6.
"""
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QByteArray  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402

import common  # noqa: E402
import icons  # noqa: E402

BUILD, DIST = HERE / "build", HERE / "dist"
EXCLUDES = ("tkinter", "unittest", "pydoc", "numpy", "pillow_heif", "PySide6.QtNetwork", "PySide6.QtQml",
            "PySide6.QtQuick", "PySide6.QtPdf", "PySide6.QtOpenGL", "PySide6.QtWebEngineCore")
DROP = ("opengl32sw", "qt6pdf", "qt6quick", "qt6qml", "qt6virtualkeyboard", "qt6network", "qt6opengl",
        "d3dcompiler", "libscipy_openblas", "platforminputcontexts")


def make_icon(path: Path):
    app = QGuiApplication.instance() or QGuiApplication([])  # noqa: F841
    pngs = []
    for s in (256, 128, 64, 48, 32, 24, 16):
        data = QByteArray()
        buf = QBuffer(data)
        buf.open(QBuffer.OpenModeFlag.WriteOnly)
        icons.render(icons.APP_SVG, s).save(buf, "PNG")
        pngs.append((s, bytes(data)))
    offset = 6 + 16 * len(pngs)
    entries, blob = b"", b""
    for s, png in pngs:
        entries += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(png), offset + len(blob))
        blob += png
    path.write_bytes(struct.pack("<HHH", 0, 1, len(pngs)) + entries + blob)


def make_version_file(path: Path):
    v = tuple(([int(x) for x in common.APP_VERSION.split(".")] + [0, 0, 0])[:4])
    fields = {"CompanyName": common.APP_AUTHOR,
              "FileDescription": "SwipeFoto - smista le foto con uno swipe",
              "FileVersion": common.APP_VERSION, "InternalName": "SwipeFoto",
              "LegalCopyright": "© 2026 Cesa028 — MIT License", "OriginalFilename": "SwipeFoto.exe",
              "ProductName": "SwipeFoto", "ProductVersion": common.APP_VERSION}
    strings = ", ".join(f"StringStruct({k!r}, {val!r})" for k, val in fields.items())
    path.write_text(f"VSVersionInfo(ffi=FixedFileInfo(filevers={v}, prodvers={v}), kids=["
                    f"StringFileInfo([StringTable('041004B0', [{strings}])]), "
                    "VarFileInfo([VarStruct('Translation', [0x0410, 1200])])])\n", encoding="utf-8")


def pyinstaller(ico: Path, ver: Path):
    makespec = [sys.executable, "-m", "PyInstaller.utils.cliutils.makespec", "--windowed", "--onedir",
                "--name", "SwipeFoto", "--icon", str(ico), "--version-file", str(ver),
                "--collect-all", "pi_heif", "--hidden-import", "_pi_heif", "--specpath", str(BUILD)]
    for m in EXCLUDES:
        makespec += ["--exclude-module", m]
    subprocess.run(makespec + [str(HERE / "swipefoto.py")], check=True)
    spec = BUILD / "SwipeFoto.spec"
    text = spec.read_text(encoding="utf-8")
    # via i file Qt inutili; delle traduzioni resta solo quella italiana di base
    flt = (f"a.binaries = [b for b in a.binaries if not any(x in b[0].lower() for x in {DROP!r})]\n"
           "a.datas = [d for d in a.datas if 'translations' not in d[0].lower() "
           "or d[0].lower().endswith('qtbase_it.qm')]\n")
    if "pyz = PYZ(" not in text:
        sys.exit("SwipeFoto.spec inatteso: filtro dei file inutili non applicabile")
    spec.write_text(text.replace("pyz = PYZ(", flt + "pyz = PYZ(", 1), encoding="utf-8")
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
                    "--distpath", str(DIST), "--workpath", str(BUILD / "work"), str(spec)], check=True)


def find_iscc() -> str | None:
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"),
                 os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")):
        if base and (p := Path(base) / "Inno Setup 6" / "ISCC.exe").is_file():
            return str(p)
    return shutil.which("ISCC")


def main():
    iscc = find_iscc()
    if not iscc:
        sys.exit("Inno Setup 6 non trovato: winget install JRSoftware.InnoSetup")
    BUILD.mkdir(exist_ok=True)
    ico, ver = BUILD / "icon.ico", BUILD / "version.txt"
    make_icon(ico)
    make_version_file(ver)
    pyinstaller(ico, ver)
    pkg = BUILD / "package"
    shutil.rmtree(pkg, ignore_errors=True)
    shutil.copytree(DIST / "SwipeFoto", pkg)
    shutil.copy2(HERE / "LICENSE.txt", pkg)
    shutil.copytree(HERE / "licenses", pkg / "licenses")
    # sorgente dell'app: permette di ricompilarla con un'altra versione di Qt (LGPL v3, sez. 4)
    src = pkg / "source"
    src.mkdir()
    for f in [*HERE.glob("*.py"), HERE / "LICENSE.txt", HERE / "README.md", HERE / "requirements.txt"]:
        shutil.copy2(f, src)
    for folder in ("installer", "licenses", "tests", "tools"):
        shutil.copytree(HERE / folder, src / folder, ignore=shutil.ignore_patterns("__pycache__"))
    subprocess.run([iscc, f"/DAppVersion={common.APP_VERSION}", f"/DSrcDir={pkg}", "/Qp",
                    str(HERE / "installer" / "SwipeFoto.iss")], check=True)
    setup = DIST / f"SwipeFoto-Setup-{common.APP_VERSION}.exe"
    print(f"\nFatto: {setup}  ({setup.stat().st_size / 1_048_576:.0f} MB)")


if __name__ == "__main__":
    main()
