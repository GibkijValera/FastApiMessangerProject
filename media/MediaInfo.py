from io import BytesIO

from PIL import Image, ImageOps
from fastapi import UploadFile
from tempfile import NamedTemporaryFile
import puremagic
import os
ALLOWED_PICTURE_TYPE = {
    ".jpeg",
    ".jpg",
    ".png",
    ".webp",
    ".jfif"
}

FORBIDDEN_CONTENT_TYPE = {
    ".exe"
}

FORBIDDEN_MAGIC_TYPES = {
    ".exe",
    ".dll",
    ".sys",
    ".msi",
    ".bat",
    ".cmd",
    ".sh",
    ".com",
    ".scr",
    ".ps1",
}


def get_ext(content_type):
    return content_type.split("/")[-1]


MAX_TOTAL_SIZE = 20 * 1024 * 1024
MAX_FILE_SIZE = 5 * 1024 * 1024

def create_photo_preview(image_bytes: bytes, size=(100, 100)) -> bytes:
    img = Image.open(BytesIO(image_bytes))
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "P"):
        img = img.convert("RGB")
    img = ImageOps.fit(img, size, method=Image.Resampling.LANCZOS)
    output_buffer = BytesIO()
    img.save(output_buffer, format='JPEG', quality=80, optimize=True)
    return output_buffer.getvalue()

async def validate_file_type(file: UploadFile) -> str:
    with NamedTemporaryFile(delete=False) as temp_file:
        content = await file.read(3000)
        temp_file.write(content)
        temp_file.flush()
        temp_file.close()
        detected_extension = puremagic.from_file(temp_file.name)
        os.unlink(temp_file.name)
        return detected_extension

MEDIA_ROOT = "media"

MEDIA_CONTENT_TYPE_PREFIX = "image/"


def is_media(content_type: str | None) -> bool:
    return bool(content_type and content_type.startswith(MEDIA_CONTENT_TYPE_PREFIX))


def create_media_thumbnail(image_bytes: bytes, size=(300, 300)) -> bytes:
    return create_photo_preview(image_bytes, size)