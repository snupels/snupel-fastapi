"""Remove location and other embedded metadata from uploaded images.

Uploaded photos can be shown publicly in the community feed, so GPS coordinates,
camera details, XMP packets, and embedded preview images must not be stored.
Only pixel data, colour profiles, and the JPEG orientation flag are kept, without
re-encoding the image.
"""

import struct

from app.exceptions import ApiError

_JPEG_DROPPED_MARKERS = {0xE1, 0xED, 0xFE}  # APP1 (Exif/XMP), APP13 (IPTC), comments
_PNG_DROPPED_CHUNKS = {b"eXIf", b"tEXt", b"zTXt", b"iTXt", b"tIME"}
_WEBP_DROPPED_CHUNKS = {b"EXIF", b"XMP "}
_WEBP_EXIF_FLAG = 0x08
_WEBP_XMP_FLAG = 0x04


def _unreadable() -> ApiError:
    return ApiError(400, "bad_request", "Image contents could not be read.")


def _jpeg_orientation(segment: bytes) -> int | None:
    """Return the IFD0 orientation from an APP1 Exif payload, if present."""
    if not segment.startswith(b"Exif\x00\x00"):
        return None
    tiff = segment[6:]
    if tiff[:4] == b"II*\x00":
        order = "<"
    elif tiff[:4] == b"MM\x00*":
        order = ">"
    else:
        return None
    try:
        (ifd,) = struct.unpack_from(order + "I", tiff, 4)
        (count,) = struct.unpack_from(order + "H", tiff, ifd)
        for index in range(count):
            tag, kind, _, value = struct.unpack_from(order + "HHI4s", tiff, ifd + 2 + index * 12)
            if tag == 0x0112 and kind == 3:
                (orientation,) = struct.unpack_from(order + "H", value)
                return orientation if 1 <= orientation <= 8 else None
    except struct.error:
        return None
    return None


def _orientation_segment(orientation: int) -> bytes:
    tiff = b"MM\x00*" + struct.pack(">I", 8) + struct.pack(">H", 1)
    tiff += struct.pack(">HHIHH", 0x0112, 3, 1, orientation, 0) + struct.pack(">I", 0)
    payload = b"Exif\x00\x00" + tiff
    return b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload


def _strip_jpeg(data: bytes) -> bytes:
    if not data.startswith(b"\xff\xd8"):
        raise _unreadable()
    output = bytearray(b"\xff\xd8")
    position = 2
    orientation = None
    while position < len(data):
        if data[position] != 0xFF:
            raise _unreadable()
        while position < len(data) and data[position] == 0xFF:
            position += 1
        if position >= len(data):
            raise _unreadable()
        marker = data[position]
        position += 1
        if marker == 0xD9:  # End of image; drop trailing data such as MPF preview images.
            output += b"\xff\xd9"
            if orientation:
                insert_at = 2
                if output[2:4] == b"\xff\xe0":  # Keep JFIF APP0 as the first segment.
                    (app0_length,) = struct.unpack_from(">H", output, 4)
                    insert_at = 4 + app0_length
                output[insert_at:insert_at] = _orientation_segment(orientation)
            return bytes(output)
        if marker == 0x01 or 0xD0 <= marker <= 0xD7:
            output += bytes((0xFF, marker))
            continue
        if position + 2 > len(data):
            raise _unreadable()
        (length,) = struct.unpack_from(">H", data, position)
        end = position + length
        if length < 2 or end > len(data):
            raise _unreadable()
        payload = data[position + 2:end]
        if marker == 0xE1 and orientation is None:
            orientation = _jpeg_orientation(payload)
        keep = marker not in _JPEG_DROPPED_MARKERS and not (
            marker == 0xE2 and payload.startswith(b"MPF\x00")
        )
        if keep:
            output += bytes((0xFF, marker)) + data[position:end]
        position = end
        if marker == 0xDA:  # Copy entropy-coded scan data up to the next real marker.
            scan_start = position
            while position + 1 < len(data):
                if data[position] == 0xFF and data[position + 1] not in (0x00, *range(0xD0, 0xD8)):
                    break
                position += 1
            else:
                raise _unreadable()
            output += data[scan_start:position]
    raise _unreadable()


def _strip_png(data: bytes) -> bytes:
    signature = b"\x89PNG\r\n\x1a\n"
    if not data.startswith(signature):
        raise _unreadable()
    output = bytearray(signature)
    position = len(signature)
    while position + 12 <= len(data):
        (length,) = struct.unpack_from(">I", data, position)
        kind = data[position + 4:position + 8]
        end = position + 12 + length
        if end > len(data):
            raise _unreadable()
        if kind not in _PNG_DROPPED_CHUNKS:
            output += data[position:end]
        position = end
        if kind == b"IEND":
            return bytes(output)
    raise _unreadable()


def _strip_webp(data: bytes) -> bytes:
    if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        raise _unreadable()
    chunks = bytearray()
    position = 12
    while position + 8 <= len(data):
        kind = data[position:position + 4]
        (length,) = struct.unpack_from("<I", data, position + 4)
        end = position + 8 + length + (length & 1)
        if position + 8 + length > len(data):
            raise _unreadable()
        chunk = bytearray(data[position:min(end, len(data))])
        if kind == b"VP8X" and length >= 1:
            chunk[8] &= ~(_WEBP_EXIF_FLAG | _WEBP_XMP_FLAG) & 0xFF
        if kind not in _WEBP_DROPPED_CHUNKS:
            chunks += chunk
        position = end
    if position < len(data) or not chunks:
        raise _unreadable()
    return b"RIFF" + struct.pack("<I", len(chunks) + 4) + b"WEBP" + bytes(chunks)


def strip_image_metadata(data: bytes, content_type: str) -> bytes:
    """Return the image without location or other embedded metadata."""
    strip = {"image/jpeg": _strip_jpeg, "image/png": _strip_png, "image/webp": _strip_webp}[content_type]
    return strip(data)
