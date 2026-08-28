"""Validate and re-encode images that users upload.

Every upload — profile photo, feedback screenshot — is decoded by Pillow and
written back out from pixels. The round trip is the point: it drops EXIF (GPS
included), collapses a huge camera JPEG to something sane to serve, and means a
file that merely *claims* to be a PNG never reaches the disk.
"""

import uuid
from io import BytesIO

from django.core.files.base import ContentFile
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
# Guards against a small file that decodes to a huge bitmap. Pillow has its own
# decompression-bomb ceiling, but it sits far above anything we want to resize.
MAX_PIXELS = 40_000_000
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP", "GIF", "BMP"}

JPEG_QUALITY = 85


class ImageUploadError(ValueError):
    """Rejected upload. The message is written to be shown to the user."""


def _mb(size: int) -> str:
    return f"{size / (1024 * 1024):.1f}".rstrip("0").rstrip(".")


def clean_image(upload, *, max_side: int = 1600, square: bool = False,
                max_bytes: int = MAX_UPLOAD_BYTES) -> ContentFile:
    """Return a re-encoded copy of ``upload``, ready to assign to an ImageField.

    ``square`` centre-crops first — right for avatars, wrong for screenshots,
    where the edges are usually the point. The returned file carries a random
    name, so the user's own filename never becomes part of a URL.

    Raises ImageUploadError with a user-facing message if the file is too big,
    too large to decode, or not an image we handle.
    """
    if upload.size > max_bytes:
        raise ImageUploadError(
            f"That file is {_mb(upload.size)} MB — please keep it under {_mb(max_bytes)} MB."
        )

    try:
        upload.seek(0)
        probe = Image.open(upload)
        probe.verify()  # structural check only, and it consumes `probe`
        image_format = probe.format

        upload.seek(0)
        image = Image.open(upload)
        image.load()
    except Image.DecompressionBombError as exc:
        raise ImageUploadError("That image is too large to process.") from exc
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise ImageUploadError(
            "That file isn't an image we can read. Try a PNG, JPEG or WebP."
        ) from exc

    if image_format not in ALLOWED_FORMATS:
        raise ImageUploadError(
            f"{image_format or 'That format'} isn't supported. Try a PNG, JPEG or WebP."
        )
    if image.width * image.height > MAX_PIXELS:
        raise ImageUploadError("That image has too many pixels — please scale it down first.")

    image = ImageOps.exif_transpose(image)

    if square:
        # Never upscale: a 200px photo stays 200px rather than turning mushy.
        side = min(image.width, image.height, max_side)
        image = ImageOps.fit(image, (side, side), method=Image.LANCZOS)
    elif max(image.width, image.height) > max_side:
        image.thumbnail((max_side, max_side), Image.LANCZOS)

    transparent = image.mode in ("RGBA", "LA") or (
        image.mode == "P" and "transparency" in image.info
    )
    buffer = BytesIO()
    if transparent:
        image.convert("RGBA").save(buffer, format="PNG", optimize=True)
        extension = "png"
    else:
        image.convert("RGB").save(
            buffer, format="JPEG", quality=JPEG_QUALITY, optimize=True, progressive=True
        )
        extension = "jpg"

    return ContentFile(buffer.getvalue(), name=f"{uuid.uuid4().hex}.{extension}")
