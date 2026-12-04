from base64 import b64decode
from types import SimpleNamespace
from urllib.parse import urlsplit

import oci
import pytest
from fastapi.testclient import TestClient

from app.exceptions import ApiError
from app.main import app
from app.services.storage import OCIProofStorage, ProofStorage


PNG = b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jN1kAAAAASUVORK5CYII="
)


class FakeObjectStorage:
    def __init__(self):
        self.objects = {}
        self.closed = 0
        self.interrupt_download = False

    def put_object(self, namespace, bucket, key, body, *, content_type, content_length, if_none_match):
        assert (namespace, bucket, if_none_match) == ("test-namespace", "private-uploads", "*")
        if key in self.objects:
            raise oci.exceptions.ServiceError(412, "PreconditionFailed", {}, "Already uploaded")
        payload = body.read()
        assert len(payload) == content_length
        self.objects[key] = (content_type, payload)

    def head_object(self, namespace, bucket, key):
        assert (namespace, bucket) == ("test-namespace", "private-uploads")
        if key not in self.objects:
            raise oci.exceptions.ServiceError(404, "ObjectNotFound", {}, "Missing image")
        content_type, payload = self.objects[key]
        return SimpleNamespace(headers={"content-type": content_type, "content-length": str(len(payload))})

    def get_object(self, namespace, bucket, key):
        self.head_object(namespace, bucket, key)
        _, payload = self.objects[key]

        def close():
            self.closed += 1

        def stream(*args, **kwargs):
            yield payload
            if self.interrupt_download:
                raise RuntimeError("Test interrupted download")

        return SimpleNamespace(data=SimpleNamespace(raw=SimpleNamespace(stream=stream), close=close))


@pytest.fixture
def storage(monkeypatch):
    monkeypatch.setenv("OCI_OBJECT_STORAGE_CONFIG", "/test/oci/sdk-config")
    monkeypatch.setenv("OCI_OBJECT_STORAGE_NAMESPACE", "test-namespace")
    monkeypatch.setenv("OCI_OBJECT_STORAGE_BUCKET", "private-uploads")
    monkeypatch.setenv("LOCAL_STORAGE_BASE_URL", "https://api.example.test")
    monkeypatch.setenv("JWT_SECRET", "test-credential-used-just-for-oci-storage")
    client = FakeObjectStorage()
    monkeypatch.setattr(OCIProofStorage, "client", property(lambda self: client))
    return ProofStorage(), client


def test_oci_upload_and_stream_download_use_existing_browser_contract(storage):
    proof, oci_client = storage
    upload = proof.profile_upload(7, "image/png", len(PNG))
    key = upload["object_key"]
    image_url = proof.proof_url(key)
    assert upload["method"] == "PUT"
    assert upload["fields"] == {}
    assert upload["headers"] == {"Content-Type": "image/png"}
    assert not proof.local and not proof.client

    with TestClient(app, base_url="https://api.example.test") as client:
        assert client.get(image_url).status_code == 404
        with pytest.raises(ApiError, match="not uploaded"):
            proof.validate(key)
        response = client.put(upload["upload_url"], headers=upload["headers"], content=PNG)
        assert response.status_code == 204
        assert response.headers["Cache-Control"] == "private, no-store"
        proof.validate(key)
        assert client.put(upload["upload_url"], headers=upload["headers"], content=PNG).status_code == 409
        assert client.get(f"/api/storage/image?{urlsplit(upload['upload_url']).query}").status_code == 403
        response = client.get(image_url)
        assert response.status_code == 200 and response.content == PNG
        assert response.headers["Content-Type"] == "image/png"
        assert response.headers["Cache-Control"] == "private, no-store"
        assert oci_client.closed == 1

        oci_client.interrupt_download = True
        with pytest.raises(RuntimeError, match="Test interrupted download"):
            client.get(image_url)
        assert oci_client.closed == 2


def test_oci_rejects_bad_uploads_before_creating_an_object(storage):
    proof, oci_client = storage
    upload = proof.upload(7, 42, "image/png", len(PNG))
    with TestClient(app, base_url="https://api.example.test") as client:
        assert client.put(upload["upload_url"], headers=upload["headers"], content=bytes(len(PNG))).status_code == 400
        assert client.put(upload["upload_url"], headers=upload["headers"], content=iter([PNG, b"x"])).status_code == 400
        assert client.put(upload["upload_url"], headers={"Content-Type": "image/webp"}, content=PNG).status_code == 400
        assert not oci_client.objects
