"""Deterministic hashing. The package checksum is the identity an approval binds to (ADR-0008)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Any

CHECKSUM_VERSION = 1


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_json(value: Any) -> bytes:
    """Stable JSON: sorted keys, no whitespace, UTF-8, no NaN."""
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def normalize_text(data: bytes) -> bytes:
    """LF line endings, no BOM — so identical content hashes identically across platforms."""
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    return data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")


def package_checksum(*, files: Mapping[str, str], api_version: str, template_set: Mapping[str, str]) -> str:
    """Checksum over (path → file sha256), the target API version and the pinned template versions.

    ``files`` maps POSIX relative path → sha256 hex of the (normalised) file bytes.
    """
    payload = {
        "v": CHECKSUM_VERSION,
        "api_version": api_version,
        "templates": dict(sorted(template_set.items())),
        "files": dict(sorted(files.items())),
    }
    return sha256_hex(canonical_json(payload))
