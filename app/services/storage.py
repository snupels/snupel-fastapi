import os
import re
from collections.abc import AsyncIterable
from functools import cached_property
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryFile
from typing import BinaryIO
from urllib.parse import urlencode, urlsplit
from uuid import uuid4

import boto3
import oci
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from itsdangerous import BadData, URLSafeTimedSerializer
from starlette.concurrency import run_in_threadpool

from app.config import production_secret
from app.exceptions import ApiError
from app.services.image_metadata import strip_image_metadata

CONTENT_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
UPLOAD_EXPIRES_IN = 600
MEDIA_TYPES = {extension: content_type for content_type, extension in CONTENT_TYPES.items()}
OBJECT_KEY = re.compile(r"(?:profiles/[0-9]+|proofs/[0-9]+/[0-9]+)/[a-f0-9]{32}\.(jpg|png|webp)")


class SignedProofStorage:
    def __init__(self, signing_salt: str) -> None:
        self.base_url = os.getenv("LOCAL_STORAGE_BASE_URL", "https://api.sportspassport.kr").rstrip("/")
        url = urlsplit(self.base_url)
        allowed_schemes = ("https",) if os.getenv("ENVIRONMENT") == "production" else ("http", "https")
        if (
            url.scheme not in allowed_schemes or not url.hostname
            or url.username or url.path or url.query or url.fragment
        ):
            raise RuntimeError("LOCAL_STORAGE_BASE_URL must be an HTTP(S) origin, using HTTPS in production.")
        secret = production_secret("JWT_SECRET", os.getenv("JWT_SECRET"))
        if not secret:
            raise RuntimeError("JWT_SECRET is required for signed image storage.")
        self.signer = URLSafeTimedSerializer(
            secret, salt=signing_salt, signer_kwargs={"digest_method": sha256}
        )

    def url(self, method: str, key: str, content_type: str | None = None, size: int | None = None) -> str:
        token = self.signer.dumps([method, key, content_type, size])
        path = "upload" if method == "PUT" else "image"
        return f"{self.base_url}/api/storage/{path}?{urlencode({'token': token})}"

    def authorize(self, token: str, method: str) -> tuple[str, str | None, int | None]:
        try:
            signed_method, key, content_type, size = self.signer.loads(
                token, max_age=UPLOAD_EXPIRES_IN
            )
        except BadData:
            raise ApiError(403, "forbidden", "Invalid or expired image URL.") from None
        if signed_method != method or not isinstance(key, str) or not OBJECT_KEY.fullmatch(key):
            raise ApiError(403, "forbidden", "Invalid or expired image URL.")
        return key, content_type, size


async def stage_image(file: BinaryIO, stream: AsyncIterable[bytes], content_type: str, size: int) -> int:
    """Stage an upload with location and other metadata removed; return the stored size."""
    count = 0
    async for chunk in stream:
        count += len(chunk)
        if count > size:
            raise ApiError(400, "bad_request", "Image size does not match the upload URL.")
        file.write(chunk)
    if count != size:
        raise ApiError(400, "bad_request", "Image size does not match the upload URL.")
    file.seek(0)
    prefix = file.read(12)
    valid_type = {
        "image/jpeg": prefix.startswith(b"\xff\xd8\xff"),
        "image/png": prefix.startswith(b"\x89PNG\r\n\x1a\n"),
        "image/webp": prefix.startswith(b"RIFF") and prefix[8:12] == b"WEBP",
    }[content_type]
    if not valid_type:
        raise ApiError(400, "bad_request", "Image contents do not match its type.")
    file.seek(0)
    cleaned = await run_in_threadpool(strip_image_metadata, file.read(), content_type)
    file.seek(0)
    file.truncate()
    file.write(cleaned)
    file.flush()
    file.seek(0)
    return len(cleaned)


class LocalProofStorage(SignedProofStorage):
    def __init__(self, directory: str) -> None:
        super().__init__("snupel-local-storage-v1")
        self.directory = Path(directory).resolve()

    def path(self, key: str) -> Path:
        if not OBJECT_KEY.fullmatch(key):
            raise ApiError(400, "bad_request", "Invalid image object key.")
        path = self.directory / key
        if not path.resolve().is_relative_to(self.directory):
            raise ApiError(400, "bad_request", "Invalid image object key.")
        return path

    async def store(self, key: str, stream: AsyncIterable[bytes], content_type: str, size: int) -> None:
        path = self.path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with NamedTemporaryFile("w+b", dir=path.parent, delete=False) as file:
                temporary = Path(file.name)
                await stage_image(file, stream, content_type, size)
            # A hard link publishes the complete file atomically and refuses replacements.
            os.link(temporary, path)
        except FileExistsError:
            raise ApiError(409, "conflict", "Image has already been uploaded.") from None
        finally:
            if temporary:
                temporary.unlink(missing_ok=True)


class OCIProofStorage(SignedProofStorage):
    def __init__(self, config_file: str, namespace: str, bucket: str) -> None:
        super().__init__("snupel-oci-storage-v1")
        self.config_file = config_file
        self.namespace = namespace
        self.bucket = bucket

    @cached_property
    def client(self) -> oci.object_storage.ObjectStorageClient:
        config = oci.config.from_file(file_location=self.config_file)
        return oci.object_storage.ObjectStorageClient(config, timeout=(5, 30))

    async def store(self, key: str, stream: AsyncIterable[bytes], content_type: str, size: int) -> None:
        with TemporaryFile("w+b") as file:
            stored_size = await stage_image(file, stream, content_type, size)
            try:
                await run_in_threadpool(
                    self.client.put_object, self.namespace, self.bucket, key, file,
                    content_type=content_type, content_length=stored_size, if_none_match="*",
                )
            except oci.exceptions.ServiceError as error:
                if error.status == 412:
                    raise ApiError(409, "conflict", "Image has already been uploaded.") from None
                raise ApiError(503, "storage_unavailable", "Proof storage is unavailable.") from None
            except oci.exceptions.BaseRequestException:
                raise ApiError(503, "storage_unavailable", "Proof storage is unavailable.") from None

    def read(self, key: str):
        return self._read_object(self.client.get_object, key, 404, "not_found", "Image not found.").data

    def validate(self, key: str) -> None:
        if not OBJECT_KEY.fullmatch(key):
            raise ApiError(400, "bad_request", "Invalid image object key.")
        metadata = self._read_object(
            self.client.head_object, key, 400, "bad_request", "Proof image was not uploaded."
        ).headers
        if (
            metadata.get("content-type") not in CONTENT_TYPES
            or not 1 <= int(metadata.get("content-length") or "0") <= MAX_UPLOAD_BYTES
        ):
            raise ApiError(400, "bad_request", "Invalid proof image.")

    def _read_object(self, operation, key: str, status: int, code: str, message: str):
        try:
            return operation(self.namespace, self.bucket, key)
        except oci.exceptions.ServiceError as error:
            if error.status == 404:
                raise ApiError(status, code, message) from None
            raise ApiError(503, "storage_unavailable", "Proof storage is unavailable.") from None
        except oci.exceptions.BaseRequestException:
            raise ApiError(503, "storage_unavailable", "Proof storage is unavailable.") from None


def get_signed_storage() -> LocalProofStorage | OCIProofStorage | None:
    config_file = os.getenv("OCI_OBJECT_STORAGE_CONFIG")
    namespace = os.getenv("OCI_OBJECT_STORAGE_NAMESPACE")
    bucket = os.getenv("OCI_OBJECT_STORAGE_BUCKET")
    directory = os.getenv("LOCAL_STORAGE_DIR")
    if config_file or namespace or bucket:
        if not (config_file and namespace and bucket):
            raise RuntimeError("OCI Object Storage config, namespace, and bucket are required together.")
        return OCIProofStorage(config_file, namespace, bucket)
    return LocalProofStorage(directory) if directory else None


def s3_client():
    """Build a client for AWS S3 or an S3-compatible store such as OCI Object Storage."""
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
        self.signed = get_signed_storage()
        self.local = self.signed if isinstance(self.signed, LocalProofStorage) else None
        self.use_put = bool(self.signed or os.getenv("S3_ENDPOINT_URL"))
        self.client = s3_client() if self.bucket and not self.signed else None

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

        if self.signed:
            url = self.signed.url("PUT", key, content_type, content_length)
        else:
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
        if not self.bucket and not self.signed:
            raise ApiError(503, "storage_unavailable", "Proof storage is not configured.")
        key = f"proofs/{passport_id}/{stamp_id}/{uuid4().hex}.{extension}"
        return self._upload_url(key, content_type, content_length)

    def profile_upload(self, user_id: int, content_type: str, content_length: int | None = None) -> dict:
        extension = CONTENT_TYPES.get(content_type)
        if not extension:
            raise ApiError(400, "bad_request", "Only JPEG, PNG, and WebP images are allowed.")
        if not self.bucket and not self.signed:
            raise ApiError(503, "storage_unavailable", "Profile image storage is not configured.")
        key = f"profiles/{user_id}/{uuid4().hex}.{extension}"
        return self._upload_url(key, content_type, content_length)

    def proof_url(self, object_key: str) -> str | None:
        if self.signed:
            return self.signed.url("GET", object_key) if object_key and OBJECT_KEY.fullmatch(object_key) else None
        if not self.client:
            return None
        return self.client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": object_key},
            ExpiresIn=UPLOAD_EXPIRES_IN,
        )

    def validate(self, object_key: str) -> None:
        if isinstance(self.signed, OCIProofStorage):
            self.signed.validate(object_key)
            return
        if self.local:
            path = self.local.path(object_key)
            if not path.is_file():
                raise ApiError(400, "bad_request", "Proof image was not uploaded.")
            if not 1 <= path.stat().st_size <= MAX_UPLOAD_BYTES:
                raise ApiError(400, "bad_request", "Invalid proof image.")
            return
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
