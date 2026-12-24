import struct
from base64 import b64decode

import pytest
from fastapi.testclient import TestClient

from app.exceptions import ApiError
from app.main import app
from app.services.image_metadata import strip_image_metadata
from app.services.storage import ProofStorage

GPS_MARK = b"GPS-37.5665-126.9780"


def segment(marker: int, payload: bytes) -> bytes:
    return bytes((0xFF, marker)) + struct.pack(">H", len(payload) + 2) + payload


def exif_with_gps(orientation: int) -> bytes:
    # Little-endian TIFF: IFD0 with Orientation and a GPS IFD pointer.
    entries = struct.pack("<HHIHH", 0x0112, 3, 1, orientation, 0)
    entries += struct.pack("<HHII", 0x8825, 4, 1, 38)
    tiff = b"II*\x00" + struct.pack("<I", 8) + struct.pack("<H", 2) + entries + struct.pack("<I", 0)
    return b"Exif\x00\x00" + tiff + GPS_MARK


SCAN = b"\x12\x34\xff\x00\x56\xff\xd0\x78"
JPEG = (
    b"\xff\xd8"
    + segment(0xE0, b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00")
    + segment(0xE1, exif_with_gps(6))
    + segment(0xE1, b"http://ns.adobe.com/xap/1.0/\x00<x:xmpmeta>" + GPS_MARK)
    + segment(0xE2, b"ICC_PROFILE\x00\x01\x01profile")
    + segment(0xE2, b"MPF\x00" + GPS_MARK)
    + segment(0xED, b"Photoshop 3.0\x00" + GPS_MARK)
    + segment(0xFE, GPS_MARK)
    + segment(0xDB, b"\x00" + bytes(64))
    + segment(0xC0, b"\x08\x00\x01\x00\x01\x01\x01\x11\x00")
    + segment(0xDA, b"\x01\x01\x00\x00\x3f\x00")
    + SCAN
    + b"\xff\xd9"
    + b"\xff\xd8" + segment(0xE1, exif_with_gps(1)) + b"\xff\xd9"  # embedded preview
)

PNG = b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jN1kAAAAASUVORK5CYII="
)


def png_chunk(kind: bytes, payload: bytes) -> bytes:
    return struct.pack(">I", len(payload)) + kind + payload + b"\x00\x00\x00\x00"


def riff_chunk(kind: bytes, payload: bytes) -> bytes:
    return kind + struct.pack("<I", len(payload)) + payload + (b"\x00" if len(payload) & 1 else b"")


def test_jpeg_keeps_pixels_and_orientation_but_drops_location():
    cleaned = strip_image_metadata(JPEG, "image/jpeg")
    assert GPS_MARK not in cleaned
    assert b"xmpmeta" not in cleaned and b"MPF\x00" not in cleaned
    assert cleaned.startswith(b"\xff\xd8\xff\xe0")  # JFIF stays first
    assert b"ICC_PROFILE" in cleaned
    assert SCAN + b"\xff\xd9" in cleaned and cleaned.endswith(b"\xff\xd9")
    assert cleaned.count(b"\xff\xd8") == 1  # trailing preview image removed
    exif = cleaned[cleaned.index(b"Exif\x00\x00") + 6:]
    assert exif.startswith(b"MM\x00*")
    assert struct.unpack_from(">HHIH", exif, 10) == (0x0112, 3, 1, 6)


def test_jpeg_without_orientation_gets_no_exif():
    image = JPEG.replace(segment(0xE1, exif_with_gps(6)), b"")
    assert b"Exif" not in strip_image_metadata(image, "image/jpeg")


def test_png_drops_text_and_exif_chunks():
    iend = PNG.index(b"IEND") - 4
    image = PNG[:iend] + png_chunk(b"eXIf", GPS_MARK) + png_chunk(b"iTXt", GPS_MARK) + PNG[iend:]
    cleaned = strip_image_metadata(image, "image/png")
    assert cleaned == PNG


def test_webp_drops_exif_and_xmp_and_clears_flags():
    vp8x = bytes((_flags := 0x08 | 0x04 | 0x20,)) + bytes(9)
    body = riff_chunk(b"VP8X", vp8x) + riff_chunk(b"ICCP", b"icc") + riff_chunk(b"VP8L", b"pixels")
    body += riff_chunk(b"EXIF", GPS_MARK) + riff_chunk(b"XMP ", GPS_MARK)
    image = b"RIFF" + struct.pack("<I", len(body) + 4) + b"WEBP" + body
    cleaned = strip_image_metadata(image, "image/webp")
    assert GPS_MARK not in cleaned
    assert struct.unpack_from("<I", cleaned, 4)[0] == len(cleaned) - 8
    assert cleaned[20] == 0x20  # ICC flag kept, EXIF/XMP flags cleared
    assert b"VP8Lpixels" in cleaned.replace(struct.pack("<I", 6), b"")


@pytest.mark.parametrize("content_type, data", [
    ("image/jpeg", b"\xff\xd8\xff\xe1\x00"),
    ("image/png", PNG[:20]),
    ("image/webp", b"RIFF\x00\x00\x00\x00WEBPVP8L\xff\x00\x00\x00"),
])
def test_truncated_images_are_rejected(content_type, data):
    with pytest.raises(ApiError, match="could not be read"):
        strip_image_metadata(data, content_type)


def test_uploaded_proof_photo_is_stored_without_location(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCAL_STORAGE_DIR", str(tmp_path / "private"))
    monkeypatch.setenv("LOCAL_STORAGE_BASE_URL", "https://api.example.test")
    monkeypatch.setenv("JWT_SECRET", "test-credential-used-just-for-local-storage")
    storage = ProofStorage()
    upload = storage.upload(10, 20, "image/jpeg", len(JPEG))
    with TestClient(app, base_url="https://api.example.test") as client:
        assert client.put(upload["upload_url"], headers=upload["headers"], content=JPEG).status_code == 204
        stored = client.get(storage.proof_url(upload["object_key"])).content
    assert GPS_MARK not in stored
    assert stored == strip_image_metadata(JPEG, "image/jpeg")
