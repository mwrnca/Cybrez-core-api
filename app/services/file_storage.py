import re
import uuid
from pathlib import Path
from typing import Protocol


class FileStorage(Protocol):
    def save(self, data: bytes, extension: str) -> str: ...

    def read(self, storage_key: str) -> bytes: ...

    def resolve(self, storage_key: str) -> Path: ...

    def delete(self, storage_key: str) -> None: ...


class LocalFileStorage:
    def __init__(self, root: Path):
        self.root = root.resolve()

    def save(self, data: bytes, extension: str) -> str:
        storage_key = f"{uuid.uuid4().hex}{extension}"
        self.root.mkdir(parents=True, exist_ok=True)
        path = self.resolve(storage_key)
        with path.open("xb") as stored_file:
            stored_file.write(data)
        return storage_key

    def resolve(self, storage_key: str) -> Path:
        if re.fullmatch(r"[a-f0-9]{32}\.[a-z0-9]{1,10}", storage_key) is None:
            raise ValueError("Invalid storage key.")
        path = (self.root / storage_key).resolve()
        if path.parent != self.root:
            raise ValueError("Invalid storage key.")
        return path

    def read(self, storage_key: str) -> bytes:
        return self.resolve(storage_key).read_bytes()

    def delete(self, storage_key: str) -> None:
        path = self.resolve(storage_key)
        if path.exists():
            path.unlink()
