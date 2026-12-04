import sys
from unittest.mock import Mock

import pytest

from scripts import upload_stamp_catalog


def test_stamp_catalog_uses_separate_public_bucket(monkeypatch, tmp_path):
    stamp = tmp_path / "01-example.svg"
    stamp.write_bytes(b"<svg/>")
    client = Mock()
    monkeypatch.setattr(upload_stamp_catalog, "s3_client", lambda: client)
    monkeypatch.setattr(sys, "argv", ["upload_stamp_catalog", str(tmp_path)])
    monkeypatch.setenv("S3_BUCKET", "private-photos")
    monkeypatch.setenv("S3_ENDPOINT_URL", "https://account.r2.cloudflarestorage.com")
    monkeypatch.setenv("STAMP_IMAGE_BUCKET", "private-photos")

    with pytest.raises(SystemExit):
        upload_stamp_catalog.main()
    client.upload_fileobj.assert_not_called()

    monkeypatch.setenv("STAMP_IMAGE_BUCKET", "public-stamps")
    upload_stamp_catalog.main()

    client.upload_fileobj.assert_called_once()
    _, bucket, key = client.upload_fileobj.call_args.args
    assert (bucket, key) == ("public-stamps", "stamps/01-example.svg")
