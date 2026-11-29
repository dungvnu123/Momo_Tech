import base64
import binascii
import re

MAX_IMAGE_BYTES = 2 * 1024 * 1024


def decode_image(value):
    match = re.fullmatch(r"data:(image/(?:png|jpeg|webp));base64,([A-Za-z0-9+/=]+)", value)
    if not match:
        raise ValueError("Chỉ hỗ trợ ảnh PNG, JPEG hoặc WebP")
    try:
        data = base64.b64decode(match[2], validate=True)
    except binascii.Error:
        raise ValueError("Dữ liệu ảnh không hợp lệ") from None
    mime = match[1]
    valid = {
        "image/png": data.startswith(b"\x89PNG\r\n\x1a\n"),
        "image/jpeg": data.startswith(b"\xff\xd8\xff"),
        "image/webp": data.startswith(b"RIFF") and data[8:12] == b"WEBP",
    }
    if not valid[mime] or not 1 <= len(data) <= MAX_IMAGE_BYTES:
        raise ValueError("Ảnh không hợp lệ hoặc vượt quá 2 MB")
    return mime, data
