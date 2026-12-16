"""Local-filesystem package store (dev/CI). The S3/KMS adapter implements the same port for cloud (ADR-0005).

Layout: ``<root>/<org_id>/<package_id>/<relative path>``. Writes are exclusive-create: a package is never overwritten.
"""

from __future__ import annotations

import uuid
from pathlib import Path

from agentforge.core.config import get_settings


class StorageError(Exception):
    pass


class LocalPackageStore:
    def __init__(self, root: Path | None = None) -> None:
        self.root = (root or Path(get_settings().storage_local_root)).resolve()

    def _dir(self, prefix: str) -> Path:
        d = (self.root / prefix).resolve()
        if self.root not in d.parents:
            raise StorageError("invalid storage prefix")
        return d

    @staticmethod
    def prefix(org_id: uuid.UUID, package_id: uuid.UUID) -> str:
        return f"{org_id}/{package_id}"

    def put_package(self, prefix: str, files: dict[str, bytes]) -> None:
        base = self._dir(prefix)
        for rel, data in files.items():
            target = (base / rel).resolve()
            if base not in target.parents:
                raise StorageError(f"unsafe path: {rel}")
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as fh:  # exclusive: never overwrite
                fh.write(data)

    def read_package(self, prefix: str) -> dict[str, bytes]:
        base = self._dir(prefix)
        if not base.is_dir():
            raise StorageError("package not found in storage")
        return {
            p.relative_to(base).as_posix(): p.read_bytes() for p in sorted(base.rglob("*")) if p.is_file()
        }

    def read_file(self, prefix: str, rel: str) -> bytes:
        base = self._dir(prefix)
        target = (base / rel).resolve()
        if base not in target.parents or not target.is_file():
            raise StorageError("file not found")
        return target.read_bytes()


def get_store() -> LocalPackageStore:
    return LocalPackageStore()
