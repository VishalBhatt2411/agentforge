"""Envelope encryption (ADR-0005).

A per-record 256-bit data key encrypts the payload with AES-GCM (AAD binds it to its owner id). The data key
is wrapped by a :class:`KeyProvider` (local master key in dev/test; KMS in cloud). Rotation = re-wrap the
data key; the plaintext is never needed.
"""

from __future__ import annotations

import base64
import json
import os
from dataclasses import dataclass
from typing import Protocol

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from agentforge.core.config import Settings, get_settings

ENVELOPE_VERSION = 1


class CryptoError(Exception):
    """Decryption failed (wrong key, tampered ciphertext or wrong AAD). Never includes secret material."""


@dataclass(frozen=True)
class WrappedKey:
    key_id: str
    wrapped: bytes


class KeyProvider(Protocol):
    @property
    def key_id(self) -> str: ...

    @property
    def is_production_grade(self) -> bool: ...

    def wrap(self, data_key: bytes) -> WrappedKey: ...

    def unwrap(self, wrapped: WrappedKey) -> bytes: ...


class LocalKeyProvider:
    """AES-256-GCM key wrapping with a master key from the environment. Dev/test only."""

    is_production_grade = False

    def __init__(self, master_key: bytes, key_id: str = "local-1") -> None:
        if len(master_key) != 32:
            raise ValueError("master key must be 32 bytes")
        self._aes = AESGCM(master_key)
        self._key_id = key_id

    @property
    def key_id(self) -> str:
        return self._key_id

    def wrap(self, data_key: bytes) -> WrappedKey:
        nonce = os.urandom(12)
        return WrappedKey(self._key_id, nonce + self._aes.encrypt(nonce, data_key, self._key_id.encode()))

    def unwrap(self, wrapped: WrappedKey) -> bytes:
        nonce, ct = wrapped.wrapped[:12], wrapped.wrapped[12:]
        try:
            return self._aes.decrypt(nonce, ct, wrapped.key_id.encode())
        except InvalidTag as exc:
            raise CryptoError("data key could not be unwrapped") from exc


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode("ascii")


class EnvelopeCipher:
    def __init__(self, provider: KeyProvider) -> None:
        self._provider = provider

    @property
    def provider(self) -> KeyProvider:
        return self._provider

    def encrypt(self, plaintext: bytes, *, aad: bytes) -> bytes:
        data_key = AESGCM.generate_key(bit_length=256)
        nonce = os.urandom(12)
        ct = AESGCM(data_key).encrypt(nonce, plaintext, aad)
        wk = self._provider.wrap(data_key)
        return json.dumps(
            {
                "v": ENVELOPE_VERSION,
                "kid": wk.key_id,
                "wk": _b64(wk.wrapped),
                "n": _b64(nonce),
                "ct": _b64(ct),
            },
            separators=(",", ":"),
        ).encode("ascii")

    def decrypt(self, envelope: bytes, *, aad: bytes) -> bytes:
        try:
            doc = json.loads(envelope)
            if doc["v"] != ENVELOPE_VERSION:
                raise CryptoError("unsupported envelope version")
            data_key = self._provider.unwrap(WrappedKey(doc["kid"], base64.b64decode(doc["wk"])))
            return AESGCM(data_key).decrypt(base64.b64decode(doc["n"]), base64.b64decode(doc["ct"]), aad)
        except (InvalidTag, KeyError, ValueError) as exc:
            raise CryptoError("envelope could not be decrypted") from exc

    def rewrap(self, envelope: bytes, *, aad: bytes, new_provider: KeyProvider) -> bytes:
        """Re-wrap the data key under another provider/key without touching the payload ciphertext."""
        doc = json.loads(envelope)
        data_key = self._provider.unwrap(WrappedKey(doc["kid"], base64.b64decode(doc["wk"])))
        AESGCM(data_key).decrypt(
            base64.b64decode(doc["n"]), base64.b64decode(doc["ct"]), aad
        )  # integrity check
        wk = new_provider.wrap(data_key)
        doc.update({"kid": wk.key_id, "wk": _b64(wk.wrapped)})
        return json.dumps(doc, separators=(",", ":")).encode("ascii")


def build_key_provider(settings: Settings) -> KeyProvider:
    if settings.key_provider == "local":
        if settings.master_key is None:
            raise RuntimeError("MASTER_KEY is required for the local key provider")
        return LocalKeyProvider(base64.b64decode(settings.master_key.get_secret_value()))
    raise RuntimeError(f"unknown key provider {settings.key_provider}")  # pragma: no cover


_cipher: EnvelopeCipher | None = None


def get_cipher() -> EnvelopeCipher:
    global _cipher  # noqa: PLW0603
    if _cipher is None:
        _cipher = EnvelopeCipher(build_key_provider(get_settings()))
    return _cipher


def reset_cipher() -> None:
    global _cipher  # noqa: PLW0603
    _cipher = None
