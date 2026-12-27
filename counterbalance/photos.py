"""Photo intake for Company mode. Every upload is decoded, auto-rotated, stripped of metadata (camera GPS and
timestamps), shrunk to at most 1920 px and re-saved as JPEG, plus a 420 px thumbnail. Nothing from the uploaded
file's name or bytes is used as a path or served back as-is."""
import os
import uuid
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_EDGE = 1920
THUMB_EDGE = 420
MAX_UPLOAD_BYTES = 30 * 1024 * 1024
MAX_PIXELS = 80_000_000          # refuse decompression bombs before decoding fully
MAX_PHOTOS = 300
ALLOWED = {"JPEG", "PNG", "WEBP", "GIF", "MPO", "BMP"}


class PhotoError(ValueError):
    pass


def _save_jpeg(im, path, quality):
    tmp = str(path) + ".tmp"
    im.save(tmp, "JPEG", quality=quality, optimize=True, progressive=True)
    os.replace(tmp, path)


def process(stream, photo_dir, original_name=""):
    """Read an image from a binary stream; return the dict of columns to insert. Raises PhotoError."""
    photo_dir = Path(photo_dir)
    (photo_dir / "thumbs").mkdir(parents=True, exist_ok=True)
    try:
        im = Image.open(stream)
        if im.format not in ALLOWED:
            raise PhotoError("That file type is not supported. Use a JPEG, PNG or WebP photo.")
        if im.width * im.height > MAX_PIXELS:
            raise PhotoError("That photo is too large to process.")
        if im.format == "JPEG":
            im.draft("RGB", (MAX_EDGE * 2, MAX_EDGE * 2))          # decode at reduced size: far less memory on the Pi
        im.load()
    except PhotoError:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError, ValueError):
        raise PhotoError("That file is not a photo the box can read.")
    im = ImageOps.exif_transpose(im)
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.getchannel("A"))
        im = bg
    elif im.mode != "RGB":
        im = im.convert("RGB")
    im.thumbnail((MAX_EDGE, MAX_EDGE), Image.LANCZOS)
    name = uuid.uuid4().hex + ".jpg"
    _save_jpeg(im, photo_dir / name, 85)
    th = im.copy()
    th.thumbnail((THUMB_EDGE, THUMB_EDGE), Image.LANCZOS)
    _save_jpeg(th, photo_dir / "thumbs" / name, 78)
    return dict(filename=name, original_name=os.path.basename(original_name or "")[:120], width=im.width, height=im.height,
                bytes=(photo_dir / name).stat().st_size, added_at=datetime.now().isoformat(timespec="seconds"))


def remove_files(photo_dir, filename):
    for p in (Path(photo_dir) / filename, Path(photo_dir) / "thumbs" / filename):
        try:
            p.unlink()
        except FileNotFoundError:
            pass
