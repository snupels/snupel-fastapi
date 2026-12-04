import os
from uuid import uuid4

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.exceptions import ApiError

CONTENT_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
UPLOAD_EXPIRES_IN = 600


def s3_client():
    """Build a client for AWS S3 or an S3-compatible store such as Cloudflare R2."""
    endpoint_url = os.getenv("S3_ENDPOINT_URL") or None
    return boto3.client(
        "s3",
        region_name=os.getenv("S3_REGION", "auto" if endpoint_url else "ap-northeast-2"),
        endpoint_url=endpoint_url,
        aws_access_key_id=os.getenv("S3_ACCESS_KEY_ID") or None,
        aws_secret_access_key=os.getenv("S3_SECRET_ACCESS_KEY") or None,
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path" if endpoint_url else "auto"},
            # S3-compatible stores reject checksum headers they do not implement.
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        ),
    )


class ProofStorage:
    def __init__(self) -> None:
        self.bucket = os.getenv("S3_BUCKET", "")
        self.use_put = bool(os.getenv("S3_ENDPOINT_URL"))
        self.client = s3_client() if self.bucket else None

    def _upload_url(self, key: str, content_type: str, content_length: int | None) -> dict:
        if not self.use_put:
            post = self.client.generate_presigned_post(
                self.bucket,
                key,
                Fields={"Content-Type": content_type},
                Conditions=[{"Content-Type": content_type}, ["content-length-range", 1, MAX_UPLOAD_BYTES]],
                ExpiresIn=UPLOAD_EXPIRES_IN,
            )
            return {
                "upload_url": post["url"],
                "fields": post["fields"],
                "object_key": key,
                "expires_in": UPLOAD_EXPIRES_IN,
            }

        if content_length is None or not 1 <= content_length <= MAX_UPLOAD_BYTES:
            raise ApiError(400, "bad_request", "Image size must be between 1 byte and 10 MiB.")

        # The browser supplies Content-Length automatically when it sends a File.
        url = self.client.generate_presigned_url(
            "put_object",
            Params={
                "Bucket": self.bucket,
                "Key": key,
                "ContentType": content_type,
                "ContentLength": content_length,
            },
            ExpiresIn=UPLOAD_EXPIRES_IN,
        )
        return {
            "upload_url": url,
            "method": "PUT",
            "fields": {},
            "headers": {"Content-Type": content_type},
            "object_key": key,
            "expires_in": UPLOAD_EXPIRES_IN,
        }

    def upload(self, passport_id: int, stamp_id: int, content_type: str, content_length: int | None = None) -> dict:
        extension = CONTENT_TYPES.get(content_type)
        if not extension:
            raise ApiError(400, "bad_request", "Only JPEG, PNG, and WebP images are allowed.")
        if not self.bucket:
            raise ApiError(503, "storage_unavailable", "Proof storage is not configured.")
        key = f"proofs/{passport_id}/{stamp_id}/{uuid4().hex}.{extension}"
        return self._upload_url(key, content_type, content_length)

    def profile_upload(self, user_id: int, content_type: str, content_length: int | None = None) -> dict:
        extension = CONTENT_TYPES.get(content_type)
        if not extension:
            raise ApiError(400, "bad_request", "Only JPEG, PNG, and WebP images are allowed.")
        if not self.bucket:
            raise ApiError(503, "storage_unavailable", "Profile image storage is not configured.")
        key = f"profiles/{user_id}/{uuid4().hex}.{extension}"
        return self._upload_url(key, content_type, content_length)

    def proof_url(self, object_key: str) -> str | None:
        if not self.client:
            return None
        return self.client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": object_key},
            ExpiresIn=UPLOAD_EXPIRES_IN,
        )

    def validate(self, object_key: str) -> None:
        if not self.client:
            raise ApiError(503, "storage_unavailable", "Proof storage is not configured.")
        try:
            metadata = self.client.head_object(Bucket=self.bucket, Key=object_key)
        except ClientError as error:
            code = str(error.response.get("Error", {}).get("Code", ""))
            if code in {"404", "NoSuchKey", "NotFound"}:
                raise ApiError(400, "bad_request", "Proof image was not uploaded.") from error
            raise ApiError(503, "storage_unavailable", "Proof storage is unavailable.") from error
        except BotoCoreError as error:
            raise ApiError(503, "storage_unavailable", "Proof storage is unavailable.") from error

        if (
            metadata.get("ContentType") not in CONTENT_TYPES
            or not 1 <= metadata.get("ContentLength", 0) <= MAX_UPLOAD_BYTES
        ):
            raise ApiError(400, "bad_request", "Invalid proof image.")


def get_proof_storage() -> ProofStorage:
    return ProofStorage()
