"""The one kind of picture Gifted keeps: a small JPEG.

The browser shrinks a photo before it is sent (``photo.js``), which also drops
anything hidden in the file, such as where it was taken. The server only
checks the result, so it needs no image library.
"""

import base64
import binascii
import hashlib

MAX_BYTES = 200_000
MAX_SIDE = 640

_PREFIX = "data:image/jpeg;base64,"
# As sent in a form: base64 is a third larger than the picture.
MAX_FORM_LENGTH = len(_PREFIX) + MAX_BYTES * 4 // 3 + 4

# JPEG segments that give the picture's size. C4, C8 and CC look alike but don't.
_SIZE_MARKERS = frozenset(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}


def read_photo(value: str) -> bytes | None:
    """The JPEG in a form's ``data:`` address, or ``None`` if it isn't one we keep."""

    if not value.startswith(_PREFIX) or len(value) > MAX_FORM_LENGTH:
        return None
    try:
        data = base64.b64decode(value[len(_PREFIX) :], validate=True)
    except (ValueError, binascii.Error):
        return None
    size = jpeg_size(data)
    if size is None or len(data) > MAX_BYTES:
        return None
    if not 0 < min(size) or max(size) > MAX_SIDE:
        return None
    return data


def photo_key(data: bytes) -> str:
    """Short name for a picture. A different picture has a different key."""

    return hashlib.sha256(data).hexdigest()[:16]


def jpeg_size(data: bytes) -> tuple[int, int] | None:
    """``(width, height)`` from a JPEG's own header, or ``None``."""

    if not data.startswith(b"\xff\xd8\xff") or not data.endswith(b"\xff\xd9"):
        return None
    at = 2
    while at + 9 <= len(data) and data[at] == 0xFF:
        marker = data[at + 1]
        if marker in _SIZE_MARKERS:
            height = int.from_bytes(data[at + 5 : at + 7])
            width = int.from_bytes(data[at + 7 : at + 9])
            return width, height
        length = int.from_bytes(data[at + 2 : at + 4])
        if length < 2 or marker == 0xDA:
            return None
        at += 2 + length
    return None
