import contextvars
import json
import logging
import os
import time
from contextlib import contextmanager
from typing import Optional, Dict, Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

logger = logging.getLogger("storage.s3")

_doc_id_ctx = contextvars.ContextVar("storage_doc_id", default=None)
_company_id_ctx = contextvars.ContextVar("storage_company_id", default=None)
_counters_ctx = contextvars.ContextVar("storage_counters", default=None)


@contextmanager
def storage_context(doc_id: str | None = None, company_id: str | None = None, counters: dict | None = None):
    doc_token = _doc_id_ctx.set(doc_id)
    company_token = _company_id_ctx.set(company_id)
    counters_token = _counters_ctx.set(counters)
    try:
        yield
    finally:
        _doc_id_ctx.reset(doc_token)
        _company_id_ctx.reset(company_token)
        _counters_ctx.reset(counters_token)


def _increment_counter(counter_name: str) -> None:
    counters = _counters_ctx.get()
    if isinstance(counters, dict):
        counters[counter_name] = counters.get(counter_name, 0) + 1


def _log_event(
    event: str,
    key: str,
    etag: Optional[str] = None,
    bytes_count: Optional[int] = None,
    duration_ms: Optional[float] = None,
    cache_hit: Optional[bool] = None,
    **extra: Dict[str, Any],
) -> None:
    payload = {
        "event": event,
        "doc_id": _doc_id_ctx.get(),
        "company_id": _company_id_ctx.get(),
        "key": key,
        "etag": etag,
        "bytes": bytes_count,
        "duration_ms": duration_ms,
        "cache_hit": cache_hit,
    }
    payload.update(extra)
    logger.info("S3_EVENT %s", json.dumps(payload, ensure_ascii=True))


class S3Client:
    def __init__(
        self,
        endpoint_url: str,
        access_key_id: str,
        secret_access_key: str,
        bucket_name: str,
        region_name: str = "us-east-1",
        force_path_style: bool = False,
    ):
        self.bucket_name = bucket_name
        config = Config(s3={"addressing_style": "path"}) if force_path_style else None
        self.client = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            aws_access_key_id=access_key_id,
            aws_secret_access_key=secret_access_key,
            region_name=region_name,
            config=config,
        )

    def upload_file(self, file_bytes: bytes, key: str, content_type: Optional[str] = None) -> str:
        extra_args = {}
        if content_type:
            extra_args["ContentType"] = content_type

        start = time.monotonic()
        response = self.client.put_object(
            Bucket=self.bucket_name,
            Key=key,
            Body=file_bytes,
            **extra_args,
        )
        duration_ms = (time.monotonic() - start) * 1000
        etag = response.get("ETag")
        _increment_counter("r2_put_count")
        _log_event("PUT_OBJECT", key, etag=etag, bytes_count=len(file_bytes), duration_ms=round(duration_ms, 2))
        return key

    def upload_fileobj(self, fileobj, key: str, content_type: Optional[str] = None) -> str:
        extra_args = {}
        if content_type:
            extra_args["ContentType"] = content_type

        start = time.monotonic()
        if extra_args:
            self.client.upload_fileobj(
                Fileobj=fileobj,
                Bucket=self.bucket_name,
                Key=key,
                ExtraArgs=extra_args,
            )
        else:
            self.client.upload_fileobj(
                Fileobj=fileobj,
                Bucket=self.bucket_name,
                Key=key,
            )
        duration_ms = (time.monotonic() - start) * 1000
        _increment_counter("r2_put_count")
        _log_event("PUT_OBJECT", key, etag=None, bytes_count=None, duration_ms=round(duration_ms, 2))
        return key

    def download_file(self, key: str) -> bytes:
        start = time.monotonic()
        response = self.client.get_object(Bucket=self.bucket_name, Key=key)
        data = response["Body"].read()
        duration_ms = (time.monotonic() - start) * 1000
        etag = response.get("ETag")
        _increment_counter("r2_get_count")
        _log_event("GET_OBJECT", key, etag=etag, bytes_count=len(data), duration_ms=round(duration_ms, 2))
        return data

    def download_file_to_path(self, key: str, local_path: str) -> None:
        start = time.monotonic()
        self.client.download_file(self.bucket_name, key, local_path)
        duration_ms = (time.monotonic() - start) * 1000
        bytes_count = None
        try:
            bytes_count = os.path.getsize(local_path)
        except OSError:
            bytes_count = None
        _increment_counter("r2_get_count")
        _log_event("GET_OBJECT", key, etag=None, bytes_count=bytes_count, duration_ms=round(duration_ms, 2))

    def delete_file(self, key: str) -> bool:
        try:
            self.client.delete_object(Bucket=self.bucket_name, Key=key)
            return True
        except ClientError:
            return False

    def file_exists(self, key: str) -> bool:
        try:
            start = time.monotonic()
            response = self.client.head_object(Bucket=self.bucket_name, Key=key)
            duration_ms = (time.monotonic() - start) * 1000
            _increment_counter("r2_head_count")
            _log_event("HEAD_OBJECT", key, etag=response.get("ETag"), bytes_count=response.get("ContentLength"), duration_ms=round(duration_ms, 2))
            return True
        except ClientError:
            return False

    def generate_presigned_url(self, key: str, expires_in: int = 600) -> Optional[str]:
        try:
            url = self.client.generate_presigned_url(
                "get_object",
                Params={"Bucket": self.bucket_name, "Key": key},
                ExpiresIn=expires_in,
            )
            return url
        except ClientError:
            return None

    def stage_to_local(self, key: str, local_path: str) -> bool:
        if os.path.exists(local_path) and os.path.getsize(local_path) > 0:
            _increment_counter("stage_cache_hit")
            _log_event("STAGE_CACHE_HIT", key, etag=None, bytes_count=os.path.getsize(local_path), duration_ms=0.0, cache_hit=True, local_path=local_path)
            return True

        _increment_counter("stage_cache_miss")
        _log_event("STAGE_CACHE_MISS", key, etag=None, bytes_count=None, duration_ms=0.0, cache_hit=False, local_path=local_path)
        self.download_file_to_path(key, local_path)
        return False


def get_s3_client() -> S3Client:
    endpoint_url = os.environ.get("S3_ENDPOINT_URL") or os.environ.get("STORAGE_ENDPOINT", "")
    access_key_id = os.environ.get("S3_ACCESS_KEY_ID") or os.environ.get("STORAGE_ACCESS_KEY_ID", "")
    secret_access_key = os.environ.get("S3_SECRET_ACCESS_KEY") or os.environ.get("STORAGE_SECRET_ACCESS_KEY", "")
    bucket_name = os.environ.get("S3_BUCKET") or os.environ.get("STORAGE_BUCKET_NAME", "")
    region_name = os.environ.get("S3_REGION") or os.environ.get("STORAGE_REGION", "us-east-1")
    force_path_style = os.environ.get("S3_FORCE_PATH_STYLE", "").lower() in ("1", "true", "yes")
    return S3Client(
        endpoint_url=endpoint_url,
        access_key_id=access_key_id,
        secret_access_key=secret_access_key,
        bucket_name=bucket_name,
        region_name=region_name,
        force_path_style=force_path_style,
    )
