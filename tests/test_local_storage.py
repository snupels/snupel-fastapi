from base64 import b64decode
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient
from itsdangerous.timed import TimestampSigner

from app.exceptions import ApiError
from app.main import app
from app.services.storage import MAX_UPLOAD_BYTES, ProofStorage


PNG = b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jN1kAAAAASUVORK5CYII="
)


@pytest.fixture
def storage(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCAL_STORAGE_DIR", str(tmp_path / "private"))
    monkeypatch.setenv("LOCAL_STORAGE_BASE_URL", "https://api.example.test")
    monkeypatch.setenv("JWT_SECRET", "test-credential-used-just-for-local-storage")
    return ProofStorage()


def test_private_images_use_signed_put_and_immutable_signed_get(storage):
    upload = storage.profile_upload(7, "image/png", len(PNG))
    assert upload["method"] == "PUT"
    assert upload["fields"] == {}
    assert upload["headers"] == {"Content-Type": "image/png"}
    assert upload["object_key"].startswith("profiles/7/")
    signed_get = storage.proof_url(upload["object_key"])
    with TestClient(app, base_url="https://api.example.test") as client:
        assert client.get(signed_get).status_code == 404
        assert client.get("/api/storage/image?token=invalid").status_code == 403
        result = client.put(upload["upload_url"], headers=upload["headers"], content=PNG)
        assert result.status_code == 204
        assert result.headers["Cache-Control"] == "private, no-store"
        storage.validate(upload["object_key"])
        assert client.put(upload["upload_url"], headers=upload["headers"], content=PNG).status_code == 409
        result = client.get(signed_get)
        assert result.status_code == 200 and result.content == PNG
        assert result.headers["Content-Type"] == "image/png"
        assert result.headers["Cache-Control"] == "private, no-store"
        assert client.get(f"/api/storage/image?{urlsplit(upload['upload_url']).query}").status_code == 403
        assert client.get("/stamps/01-chuncheon-mountain.svg").status_code == 200
        assert client.get(f"/stamps/{upload['object_key']}").status_code == 404


def test_private_upload_rejects_invalid_grants_and_streamed_content(storage, monkeypatch):
    upload = storage.upload(10, 20, "image/png", len(PNG))
    with TestClient(app, base_url="https://api.example.test") as client:
        assert client.put(upload["upload_url"], headers={"Content-Type": "image/jpeg"}, content=PNG).status_code == 400
        assert client.put(upload["upload_url"], headers=upload["headers"], content=iter([PNG, b"extra"])).status_code == 400
        assert client.put(upload["upload_url"], headers=upload["headers"], content=bytes(len(PNG))).status_code == 400
        with pytest.raises(ApiError, match="not uploaded"):
            storage.validate(upload["object_key"])
        assert not [path for path in storage.local.directory.rglob("*") if path.is_file()]
        timestamp = TimestampSigner.get_timestamp
        monkeypatch.setattr(TimestampSigner, "get_timestamp", lambda self: timestamp(self) + 601)
        assert client.put(upload["upload_url"], headers=upload["headers"], content=PNG).status_code == 403
    with pytest.raises(ApiError, match="Image size"):
        storage.profile_upload(7, "image/png", MAX_UPLOAD_BYTES + 1)
    with pytest.raises(ApiError, match="Invalid image object key"):
        storage.validate("profiles/7/../../private")
