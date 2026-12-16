"""Local-filesystem package store (dev/CI). The S3/KMS adapter implements the same port for cloud (ADR-0005).

Layout: ``<root>/<org_id>/<package_id>/<relative path>``. Writes are exclusive-create: a package is never overwritten.
All file-system access goes through :func:`io_path`, so a deep storage root cannot hit the Windows MAX_PATH limit.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

from agentforge.core.config import get_settings


class StorageError(Exception):
    pass


def io_path(path: Path) -> Path:
    """Return ``path`` in a form that is safe to open regardless of its length.

    Windows rejects paths over MAX_PATH (260) unless they use the extended-length ``\\\\?\\`` prefix (or the machine
    enables long paths, which we cannot assume). Containment checks use the normal form; only the actual file-system
    calls go through this. A no-op everywhere else.
    """
    if os.name != "nt":
        return path
    text = str(path.absolute())
    if text.startswith("\\\\?\\"):
        return Path(text)
    if text.startswith("\\\\"):  # UNC share
        return Path("\\\\?\\UNC\\" + text[2:])
    return Path("\\\\?\\" + text)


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
            io_path(target.parent).mkdir(parents=True, exist_ok=True)
            with io_path(target).open("xb") as fh:  # exclusive: never overwrite
                fh.write(data)

    def read_package(self, prefix: str) -> dict[str, bytes]:
        base = self._dir(prefix)
        io_base = io_path(base)
        if not io_base.is_dir():
            raise StorageError("package not found in storage")
        return {
            p.relative_to(io_base).as_posix(): p.read_bytes()
            for p in sorted(io_base.rglob("*"))
            if p.is_file()
        }

    def read_file(self, prefix: str, rel: str) -> bytes:
        base = self._dir(prefix)
        target = (base / rel).resolve()
        if base not in target.parents or not io_path(target).is_file():
            raise StorageError("file not found")
        return io_path(target).read_bytes()


def get_store() -> LocalPackageStore:
    return LocalPackageStore()
