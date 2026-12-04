"""Upload the passport stamp SVGs to the configured S3-compatible bucket.

Pass a directory (for example app/static/stamps) or a zip of SVG files.
"""

import argparse
import mimetypes
import os
from pathlib import Path
from zipfile import ZipFile

from app.services.storage import s3_client


def stamp_files(path: Path):
    if path.is_dir():
        for file in sorted(path.glob("*.svg")):
            yield file.name, file.open("rb")
        return
    with ZipFile(path) as archive:
        for name in archive.namelist():
            if name.endswith(".svg"):
                yield Path(name).name, archive.open(name)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path, help="directory or zip of stamp SVG files")
    args = parser.parse_args()
    bucket = os.getenv("STAMP_IMAGE_BUCKET")
    if not bucket:
        if os.getenv("S3_ENDPOINT_URL"):
            parser.error("STAMP_IMAGE_BUCKET must name a separate bucket for public images.")
        bucket = os.environ["S3_BUCKET"]
    if os.getenv("S3_ENDPOINT_URL") and bucket == os.getenv("S3_BUCKET"):
        parser.error("STAMP_IMAGE_BUCKET must differ from the private S3_BUCKET.")
    client = s3_client()
    for name, body in stamp_files(args.source):
        with body:
            client.upload_fileobj(
                body,
                bucket,
                f"stamps/{name}",
                ExtraArgs={"ContentType": mimetypes.guess_type(name)[0] or "image/svg+xml"},
            )


if __name__ == "__main__":
    main()
