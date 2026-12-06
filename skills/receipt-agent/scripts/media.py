"""Decode receipts locally into temporary, metadata-free pages for vision.

The returned paths are private working files, never replacements for the source.
Pass a local scratch directory outside Drive and remove the result after review.
"""

import argparse
import json
import math
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageOps

SUPPORTED = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".pdf"}


def _write(image, dest, box=None):
    image = ImageOps.exif_transpose(image)
    if box is not None:
        left, top, right, bottom = box
        if not (0 <= left < right <= image.width and 0 <= top < bottom <= image.height):
            raise ValueError(f"Crop outside page {image.size}")
        image = image.crop(box)
    if "A" in image.getbands() or "transparency" in image.info:
        rgba = image.convert("RGBA")
        clean = Image.new("RGB", image.size, "white")
        clean.paste(rgba, mask=rgba.getchannel("A"))
    else:
        clean = image.convert("RGB")
    clean.info.clear()
    if dest.suffix == ".jpg":
        clean.save(dest, quality=95, subsampling=0)
    else:
        clean.save(dest, compress_level=2)
    return str(dest)


def _heic(path, dest):
    # Prefer the built-in macOS converter. Use a fresh directory for intermediates.
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        converted = Path(tmp) / "photo.png"
        if Path("/usr/bin/sips").is_file():
            command = ["/usr/bin/sips", "-s", "format", "png", str(path), "--out", str(converted)]
        elif shutil.which("heif-convert"):
            command = ["heif-convert", str(path), str(converted)]
        else:
            try:
                import pillow_heif
            except ImportError as exc:
                raise ValueError("HEIC needs macOS sips, heif-convert or pillow-heif") from exc
            pillow_heif.register_heif_opener()
            with Image.open(path, formats=["HEIF"]) as image:
                return _write(image, dest)
        result = subprocess.run(command, capture_output=True, timeout=180)
        if result.returncode or not converted.is_file():
            raise ValueError("Cannot decode this HEIC as one photo. Export it to JPEG and retry.")
        with Image.open(converted) as image:
            return _write(image, dest)


def _pdf(path, folder):
    import pypdfium2 as pdf

    pages = []
    document = pdf.PdfDocument(str(path))
    try:
        if not len(document):
            raise ValueError("PDF has no pages")
        document.init_forms()
        for index in range(len(document)):
            page = document[index]
            try:
                w, h = page.get_size()
                if not all(math.isfinite(n) and n > 0 for n in (w, h)):
                    raise ValueError(f"Invalid dimensions on page {index + 1}")
                # Keep ordinary A4 pages at 216 dpi. Bound oversized pages without cropping.
                scale = min(3, math.sqrt(32_000_000 / (w * h)), 14000 / max(w, h))
                bitmap = page.render(scale=scale, draw_annots=True)
                try:
                    with bitmap.to_pil() as image:
                        pages.append(_write(image, folder / f"page-{index + 1:04d}.png"))
                finally:
                    bitmap.close()
            finally:
                page.close()
    finally:
        document.close()
    return pages


def render(path, output_dir, *, crop=None) -> list[str]:
    """Render one receipt file in page order. Crop only an already rasterized page."""
    source = Path(path).expanduser().resolve(strict=True)
    ext = source.suffix.lower()
    if not source.is_file() or ext not in SUPPORTED:
        raise ValueError("Expected a HEIC, JPEG, PNG or PDF file")
    if crop is not None and ext not in (".jpg", ".jpeg", ".png"):
        raise ValueError("Render first, then crop the desired JPEG or PNG page")
    root = Path(output_dir).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    folder = Path(tempfile.mkdtemp(prefix="receipt-pages-", dir=root))
    try:
        if ext == ".pdf":
            return _pdf(source, folder)
        if ext in (".heic", ".heif"):
            return [_heic(source, folder / "page-0001.jpg")]
        dest = folder / ("page-0001.png" if ext == ".png" or crop is not None else "page-0001.jpg")
        with Image.open(source, formats=["JPEG", "PNG"]) as image:
            if getattr(image, "n_frames", 1) > 1:
                raise ValueError("Export each frame as a separate image")
            return [_write(image, dest, crop)]
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input")
    parser.add_argument("output_dir")
    parser.add_argument("--crop", nargs=4, type=int, metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"))
    args = parser.parse_args()
    try:
        print(json.dumps(render(args.input, args.output_dir, crop=args.crop), ensure_ascii=False))
    except Exception as error:
        parser.exit(1, f"Could not render receipt: {error}\n")
