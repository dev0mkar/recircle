"""
Upload validation for item photos.

File ka naam ya extension kabhi trust nahi karte. Pillow file ke actual bytes
padh kar format batata hai; wahi format allowed list mein hona chahiye.
"""

import uuid

from django.core.exceptions import ValidationError
from django.utils import timezone
from PIL import Image, UnidentifiedImageError

MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_IMAGE_PIXELS = 40_000_000  # ~ 8000 x 5000; bahut badi "decompression bomb" files rokne ke liye

# Pillow format name -> file extension we save with
ALLOWED_IMAGE_FORMATS = {
    "JPEG": "jpg",
    "PNG": "png",
    "WEBP": "webp",
}


def _detect_format(upload):
    """File ke bytes se image format nikalta hai. Image na ho to ValidationError."""
    position = upload.tell() if hasattr(upload, "tell") else 0
    try:
        upload.seek(0)
        with Image.open(upload) as image:
            fmt = image.format
            width, height = image.size
            image.verify()  # corrupt / truncated file pakadta hai
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise ValidationError("Upload a valid JPG, PNG or WEBP image.", code="invalid_image")
    finally:
        upload.seek(position)

    if width * height > MAX_IMAGE_PIXELS:
        raise ValidationError("This image's dimensions are too large.", code="image_too_large")
    return fmt


def validate_item_image(upload):
    """ImageField ke saath extra checks: size limit aur allowed real format."""
    if upload is None:
        return
    if upload.size > MAX_IMAGE_BYTES:
        raise ValidationError("Image must be 5 MB or smaller.", code="file_too_large")
    if _detect_format(upload) not in ALLOWED_IMAGE_FORMATS:
        raise ValidationError("Only JPG, PNG and WEBP images are allowed.", code="invalid_format")


def item_image_upload_to(instance, filename):
    """
    Safe unique filename: user ka diya naam ignore karke random UUID use hota hai.
    Extension bhi actual image format se aata hai, filename se nahi.
    Example: items/2026/12/3f2c...e9.jpg
    """
    extension = "jpg"
    upload = getattr(instance.image, "file", None)
    if upload is not None:
        try:
            extension = ALLOWED_IMAGE_FORMATS.get(_detect_format(upload), "jpg")
        except ValidationError:
            pass  # form validation pehle hi reject kar chuka hoga
    now = timezone.now()
    return f"items/{now:%Y}/{now:%m}/{uuid.uuid4().hex}.{extension}"
