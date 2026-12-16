"""Token vault (ADR-0005): the only place Salesforce tokens are decrypted. AAD binds each envelope to its record."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass

from agentforge.core.crypto import CryptoError, get_cipher


@dataclass(frozen=True)
class TokenBundle:
    access_token: str
    refresh_token: str | None
    instance_url: str

    def __repr__(self) -> str:  # never leak through logs/tracebacks
        return "TokenBundle(<redacted>)"


def _aad(connection_id: uuid.UUID) -> bytes:
    return f"sf_connection:{connection_id}".encode()


def seal(connection_id: uuid.UUID, bundle: TokenBundle) -> bytes:
    payload = json.dumps(
        {"a": bundle.access_token, "r": bundle.refresh_token, "u": bundle.instance_url}, separators=(",", ":")
    ).encode()
    return get_cipher().encrypt(payload, aad=_aad(connection_id))


def open_(connection_id: uuid.UUID, envelope: bytes) -> TokenBundle:
    try:
        doc = json.loads(get_cipher().decrypt(envelope, aad=_aad(connection_id)))
    except (CryptoError, ValueError) as exc:
        raise CryptoError("stored credentials could not be read") from exc
    return TokenBundle(access_token=doc["a"], refresh_token=doc.get("r"), instance_url=doc["u"])


def seal_verifier(state_id: uuid.UUID, verifier: str) -> bytes:
    return get_cipher().encrypt(verifier.encode(), aad=f"oauth_state:{state_id}".encode())


def open_verifier(state_id: uuid.UUID, envelope: bytes) -> str:
    return get_cipher().decrypt(envelope, aad=f"oauth_state:{state_id}".encode()).decode()
