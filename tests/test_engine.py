"""Test della logica. Eseguire: python -m unittest discover -s tests -v"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image  # noqa: E402

import engine  # noqa: E402
from engine import DELETE, KEEP  # noqa: E402


def make(path: Path, color="red", size=(40, 20), **save):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path, **save)


class EngineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.photos = self.dir / "foto"
        for name in ("img10.jpg", "img2.jpg", "sub/img3.png", ".nascosta/no.jpg", "$RECYCLE.BIN/no.jpg"):
            make(self.photos / name)
        (self.photos / "note.txt").write_text("x")
        self.store = self.dir / "state.json"

    def tearDown(self):
        self.tmp.cleanup()

    def scan(self, recursive=True):
        return engine.scan([str(self.photos)], recursive)[0]

    def session(self):
        s = engine.Session(self.store)
        s.load(self.scan(), [str(self.photos)])
        return s

    def test_scan_natural_order_skips_hidden_and_non_images(self):
        self.assertEqual([p.name for p in self.scan()], ["img2.jpg", "img10.jpg", "img3.png"])
        self.assertEqual([p.name for p in self.scan(False)], ["img2.jpg", "img10.jpg"])

    def test_scan_files_deduplicated(self):
        f = str(self.photos / "img2.jpg")
        self.assertEqual(len(engine.scan([f, f, str(self.photos)], False)[0]), 2)

    def test_scan_missing_folder_counts_error(self):
        self.assertEqual(engine.scan([str(self.dir / "boh")], True), ([], 1))

    def test_decide_undo_and_persistence(self):
        s = self.session()
        first = s.current
        s.decide(DELETE)
        s.undo()
        self.assertEqual(s.current, first)
        self.assertIsNone(s.decision(first))
        s.decide(DELETE)
        s.decide(KEEP)
        again = self.session()
        self.assertEqual((len(again.of(DELETE)), len(again.of(KEEP)), len(again.queue)), (1, 1, 1))

    def test_modified_file_loses_decision(self):
        s = self.session()
        photo = s.decide(DELETE)
        make(Path(photo.path), "blue", (99, 99))
        self.assertEqual(self.session().of(DELETE), [])

    def test_corrupt_state_is_kept_aside(self):
        self.store.write_text("{rotto")
        self.assertEqual(engine.Session(self.store).saved, {})
        self.assertTrue(self.store.with_suffix(".json.rovinato").exists())

    def test_trash_refuses_changed_missing_and_failed(self):
        a, b, c = self.scan()
        make(Path(a.path), "blue", (99, 99))
        os.remove(b.path)
        res = engine.trash([a, b, c], mover=lambda _: False)
        self.assertEqual((len(res.done), len(res.failed)), (0, 3))
        self.assertTrue(os.path.exists(a.path) and os.path.exists(c.path))

    def test_trash_cancel(self):
        res = engine.trash(self.scan(), cancelled=lambda: True, mover=self.fail)
        self.assertTrue(res.cancelled)

    def test_copy_never_overwrites(self):
        dest = self.dir / "salvate"
        make(dest / "img2.jpg", "green", (300, 300))
        original = (dest / "img2.jpg").read_bytes()
        res = engine.copy_photos(self.scan()[:1], str(dest))
        self.assertEqual(len(res.done), 1)
        self.assertEqual((dest / "img2.jpg").read_bytes(), original)
        self.assertTrue((dest / "img2 (2).jpg").exists())

    def test_load_rotates_by_exif_and_reads_formats(self):
        exif = Image.Exif()
        exif[0x0112] = 6
        make(self.dir / "r.jpg", exif=exif)
        loaded = engine.load_image(str(self.dir / "r.jpg"))
        self.assertEqual((loaded.width, loaded.height), (20, 40))
        self.assertEqual((loaded.image.width(), loaded.image.height()), (20, 40))
        for ext in ("png", "webp", "gif", "bmp", "tiff", "avif"):
            make(self.dir / f"a.{ext}")
            self.assertEqual(engine.load_image(str(self.dir / f"a.{ext}")).width, 40, ext)

    def test_load_corrupt_raises(self):
        (self.dir / "x.jpg").write_bytes(b"non sono una foto")
        with self.assertRaises(Exception):
            engine.load_image(str(self.dir / "x.jpg"))


if __name__ == "__main__":
    unittest.main()
