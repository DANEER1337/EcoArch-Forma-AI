"""Validate JPEG content shared by analysis and persisted survey photos."""

from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_IMAGE_PIXELS = 60_000_000
MAX_JPEG_BYTES = 3_150_000
# Original bytes of public/example-bench-study.jpg, before any image processing.
BENCH_STUDY_SHA256 = "bdf321278f8b4bf33bfe2afa3ecaa49edda9c35b88556abbcde8ec2ae4573c9c"


def is_bench_study_jpeg(data: bytes) -> bool:
    return sha256(data).hexdigest() == BENCH_STUDY_SHA256


class UnclearSitePhoto(ValueError):
    """No visible scene detail is available for the architectural analysis."""


@contextmanager
def _jpeg_image(data: bytes):
    if (
        not data or len(data) > MAX_JPEG_BYTES
        or not data.startswith(b"\xff\xd8\xff") or not data.endswith(b"\xff\xd9")
    ):
        raise ValueError("Expected a complete JPEG within the size limit")
    try:
        with Image.open(BytesIO(data)) as image:
            if image.format != "JPEG":
                raise ValueError("Expected a JPEG")
            width, height = image.size
            if min(width, height) < 1 or width * height > MAX_IMAGE_PIXELS:
                raise ValueError("Image dimensions exceed the limit")
            image.load()
            yield image
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError) as error:
        raise ValueError("JPEG cannot be decoded") from error


def validate_jpeg_bytes(data: bytes) -> None:
    """Check actual pixels, preserving the caller's original bytes and metadata."""
    with _jpeg_image(data):
        pass


def prepare_analysis_jpeg(data: bytes, *, check_visibility: bool = False) -> bytes:
    """Send a bounded, correctly oriented JPEG without photo metadata to AI."""
    with _jpeg_image(data) as image:
        picture = ImageOps.exif_transpose(image)
        try:
            picture.thumbnail((1600, 1600))
            rgb = picture.convert("RGB")
            try:
                if check_visibility and (max(rgb.size) < 32 or all(low == high for low, high in rgb.getextrema())):
                    raise UnclearSitePhoto()
                with BytesIO() as output:
                    rgb.save(output, format="JPEG", quality=86)
                    return output.getvalue()
            finally:
                rgb.close()
        finally:
            picture.close()
