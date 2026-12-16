"""Local package store: round trip, safety, and the Windows MAX_PATH regression (a deep storage root crashed generation)."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest

from agentforge.integrations.storage.local import LocalPackageStore, StorageError

FILES = {
    "sfdx-project.json": b"{}",
    "force-app/main/default/aiAuthoringBundles/Sales_Assistant_Agent/Sales_Assistant_Agent.bundle-meta.xml": b"<x/>",
}


def _prefix() -> str:
    return LocalPackageStore.prefix(uuid.uuid4(), uuid.uuid4())


def test_round_trip(tmp_path: Path) -> None:
    store, prefix = LocalPackageStore(tmp_path), _prefix()
    store.put_package(prefix, FILES)
    assert store.read_package(prefix) == FILES
    assert store.read_file(prefix, "sfdx-project.json") == b"{}"


def test_packages_are_never_overwritten(tmp_path: Path) -> None:
    store, prefix = LocalPackageStore(tmp_path), _prefix()
    store.put_package(prefix, FILES)
    with pytest.raises(FileExistsError):
        store.put_package(prefix, FILES)


@pytest.mark.parametrize("rel", ["../escape.txt", "a/../../escape.txt"])
def test_traversal_is_refused(tmp_path: Path, rel: str) -> None:
    store = LocalPackageStore(tmp_path)
    with pytest.raises(StorageError):
        store.put_package(_prefix(), {rel: b"x"})
    with pytest.raises(StorageError):
        store.read_file(_prefix(), rel)


def test_missing_package_and_file(tmp_path: Path) -> None:
    store = LocalPackageStore(tmp_path)
    with pytest.raises(StorageError):
        store.read_package(_prefix())
    prefix = _prefix()
    store.put_package(prefix, FILES)
    with pytest.raises(StorageError):
        store.read_file(prefix, "nope.txt")


def test_a_storage_root_beyond_max_path_still_works(tmp_path: Path) -> None:
    """On Windows a ~300 character root used to fail with WinError 206; it must now work everywhere."""
    root = tmp_path
    while len(str(root)) < 300:
        root = root / ("deep-" + "d" * 40)
    store, prefix = LocalPackageStore(root), _prefix()
    store.put_package(prefix, FILES)
    assert store.read_package(prefix) == FILES
    for rel, data in FILES.items():
        assert store.read_file(prefix, rel) == data
