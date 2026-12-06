"""Synthetic documents only. No fixture needs external files or accounts."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from media import render
from PIL import Image


class MediaTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.out = self.dir / "private"

    def test_jpeg_orientation_and_isolation(self):
        src = self.dir / "票 据.JPEG"
        metadata = Image.Exif()
        metadata[274] = 6
        metadata[315] = "private"
        Image.new("RGB", (120, 60)).save(src, exif=metadata)
        before = src.read_bytes()
        (first,) = render(src, self.out)
        (second,) = render(src, self.out)
        self.assertNotEqual(first, second)
        self.assertTrue(Path(first).is_absolute())
        self.assertEqual(src.read_bytes(), before)
        with Image.open(first) as pic:
            self.assertEqual(pic.size, (60, 120))
            self.assertFalse(pic.getexif())

    def test_png_white_and_crop(self):
        src = self.dir / "test.png"
        page = Image.new("RGBA", (200, 300))
        page.putpixel((45, 45), (0, 0, 0, 255))
        page.save(src)
        (file,) = render(src, self.out, crop=(30, 40, 100, 120))
        with Image.open(file) as pic:
            self.assertEqual(pic.size, (70, 80))
            self.assertEqual(pic.getpixel((0, 0)), (255, 255, 255))
            self.assertEqual(pic.getpixel((15, 5)), (0, 0, 0))
        with self.assertRaises(ValueError):
            render(src, self.out, crop=(0, 0, 210, 320))

    def test_pdf_reads_every_page_in_order(self):
        src = self.dir / "two pages.PDF"
        pages = [Image.new("RGB", (100, 140), color) for color in ("red", "blue")]
        pages[0].save(src, save_all=True, append_images=pages[1:], resolution=72)
        files = render(src, self.out)
        self.assertEqual(len(files), 2)
        for channel, file in zip((0, 2), files):
            with Image.open(file) as pic:
                self.assertEqual(pic.size, (300, 420))
                self.assertGreater(pic.getpixel((130, 200))[channel], 240)

    def test_corrupt_pdf_retains_source_and_cleans_work_files(self):
        src = self.dir / "broken.pdf"
        src.write_bytes(b"bad data")
        with self.assertRaises(Exception):
            render(src, self.out)
        self.assertEqual(src.read_bytes(), b"bad data")
        self.assertFalse(list(self.out.iterdir()))


if __name__ == "__main__":
    unittest.main()
