"""Remove location metadata from images already stored in OCI Object Storage.

Dry run by default: it only reports which objects still carry metadata.
Pass --apply to overwrite those objects with the cleaned bytes.

    uv run --env-file .env python -m scripts.strip_existing_image_metadata
    uv run --env-file .env python -m scripts.strip_existing_image_metadata --apply
"""

import argparse

from app.exceptions import ApiError
from app.services.image_metadata import strip_image_metadata
from app.services.storage import MEDIA_TYPES, OBJECT_KEY, OCIProofStorage, get_signed_storage


def object_names(storage: OCIProofStorage):
    for prefix in ("proofs/", "profiles/"):
        start = None
        while True:
            page = storage.client.list_objects(
                storage.namespace, storage.bucket, prefix=prefix, start=start, limit=1000
            ).data
            for item in page.objects:
                yield item.name
            start = page.next_start_with
            if not start:
                break


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="overwrite objects that still carry metadata")
    args = parser.parse_args()

    storage = get_signed_storage()
    if not isinstance(storage, OCIProofStorage):
        raise SystemExit("OCI Object Storage is not configured.")

    checked = changed = failed = 0
    for key in object_names(storage):
        if not OBJECT_KEY.fullmatch(key):
            continue
        checked += 1
        content_type = MEDIA_TYPES[key.rsplit(".", 1)[1]]
        data = storage.read(key).content
        try:
            cleaned = strip_image_metadata(data, content_type)
        except ApiError:
            failed += 1
            print(f"unreadable: {key}")
            continue
        if cleaned == data:
            continue
        changed += 1
        print(f"{'cleaned' if args.apply else 'would clean'}: {key} ({len(data)} -> {len(cleaned)} bytes)")
        if args.apply:
            storage.client.put_object(
                storage.namespace, storage.bucket, key, cleaned,
                content_type=content_type, content_length=len(cleaned),
            )
    print(f"checked={checked} {'cleaned' if args.apply else 'needs_cleaning'}={changed} unreadable={failed}")


if __name__ == "__main__":
    main()
