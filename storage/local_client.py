import os
import shutil
from typing import Optional


class LocalStorageClient:
    def __init__(self, base_path: str):
        self.base_path = base_path
        os.makedirs(self.base_path, exist_ok=True)

    def _full_path(self, key: str) -> str:
        safe_key = key.lstrip("/").replace("..", "")
        return os.path.join(self.base_path, safe_key)

    def upload_file(self, file_bytes: bytes, key: str, content_type: Optional[str] = None) -> str:
        full_path = self._full_path(key)
        os.makedirs(os.path.dirname(full_path), exist_ok=True)
        with open(full_path, "wb") as f:
            f.write(file_bytes)
        return key

    def upload_fileobj(self, fileobj, key: str, content_type: Optional[str] = None) -> str:
        full_path = self._full_path(key)
        os.makedirs(os.path.dirname(full_path), exist_ok=True)
        with open(full_path, "wb") as f:
            shutil.copyfileobj(fileobj, f)
        return key

    def download_file(self, key: str) -> bytes:
        full_path = self._full_path(key)
        with open(full_path, "rb") as f:
            return f.read()

    def download_file_to_path(self, key: str, local_path: str) -> None:
        full_path = self._full_path(key)
        os.makedirs(os.path.dirname(local_path), exist_ok=True)
        shutil.copyfile(full_path, local_path)

    def file_exists(self, key: str) -> bool:
        full_path = self._full_path(key)
        return os.path.exists(full_path)

    def delete_file(self, key: str) -> bool:
        full_path = self._full_path(key)
        if not os.path.exists(full_path):
            return False
        os.remove(full_path)
        return True

    def generate_presigned_url(self, key: str, expires_in: int = 600) -> Optional[str]:
        return None

    def resolve_path(self, key: str) -> str:
        return self._full_path(key)

    def stage_to_local(self, key: str, local_path: str) -> bool:
        full_path = self._full_path(key)
        if os.path.exists(local_path):
            return True
        os.makedirs(os.path.dirname(local_path), exist_ok=True)
        shutil.copyfile(full_path, local_path)
        return False
