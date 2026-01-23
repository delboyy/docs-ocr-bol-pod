import os

from storage.local_client import LocalStorageClient
from storage.s3_client import S3Client, get_s3_client, storage_context


def get_storage_client():
    backend = os.environ.get("STORAGE_BACKEND", "s3").lower()
    if backend == "s3":
        return get_s3_client()
    base_path = os.environ.get("STORAGE_LOCAL_PATH", "/app/storage")
    return LocalStorageClient(base_path=base_path)


__all__ = ["LocalStorageClient", "S3Client", "get_storage_client", "storage_context"]
