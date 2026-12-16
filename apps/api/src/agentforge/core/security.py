"""Bearer-token verification (ADR-0004). Produces verified :class:`Claims`; user/tenant resolution happens elsewhere."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any, Protocol

import jwt
from jwt import PyJWKClient

from agentforge.core.config import Settings, get_settings
from agentforge.core.errors import Unauthorized

log = logging.getLogger(__name__)

_ALLOWED_ALGS = ["RS256", "RS384", "RS512", "ES256", "ES384", "PS256"]


@dataclass(frozen=True)
class Claims:
    subject: str
    email: str
    name: str | None
    email_verified: bool = True  # always True: unverified tokens are rejected in _claims_from


class TokenVerifier(Protocol):
    def verify(self, token: str) -> Claims: ...


def _claims_from(payload: dict[str, Any]) -> Claims:
    sub = payload.get("sub")
    email = payload.get("email")
    if not sub or not email:
        raise Unauthorized("Token is missing required claims (sub, email).", code="TOKEN_CLAIMS_MISSING")
    # Invitations are matched on this address, so it must be one the IdP has verified (absent claim = not verified).
    if payload.get("email_verified") is not True:
        raise Unauthorized("The token's email address is not verified.", code="EMAIL_NOT_VERIFIED")
    return Claims(
        subject=str(sub),
        email=str(email).lower(),
        name=payload.get("name"),
        email_verified=True,
    )


class OidcVerifier:
    """RS/ES-signed JWTs validated against the issuer's JWKS (cached by PyJWKClient; rotation-aware)."""

    def __init__(self, settings: Settings, jwks_client: PyJWKClient | None = None) -> None:
        if not settings.oidc_issuer or not settings.oidc_audience:
            raise RuntimeError("OIDC_ISSUER and OIDC_AUDIENCE must be configured")
        self._issuer = settings.oidc_issuer
        self._audience = settings.oidc_audience
        jwks_url = settings.oidc_jwks_url or settings.oidc_issuer.rstrip("/") + "/.well-known/jwks.json"
        self._jwks = jwks_client or PyJWKClient(jwks_url, cache_keys=True, lifespan=3600)

    def verify(self, token: str) -> Claims:
        try:
            key = self._jwks.get_signing_key_from_jwt(token).key
            payload = jwt.decode(
                token,
                key,
                algorithms=_ALLOWED_ALGS,
                audience=self._audience,
                issuer=self._issuer,
                options={"require": ["exp", "iat", "sub"]},
                leeway=30,
            )
        except jwt.PyJWTError as exc:
            log.info("token rejected: %s", type(exc).__name__)
            raise Unauthorized("Invalid or expired token.", code="TOKEN_INVALID") from exc
        return _claims_from(payload)


class DevVerifier:
    """HS256 tokens for local development only. Refuses to exist outside ENVIRONMENT=local."""

    def __init__(self, settings: Settings) -> None:
        if settings.environment != "local" or not settings.dev_auth_enabled:
            raise RuntimeError("Dev auth is only available when ENVIRONMENT=local and DEV_AUTH_ENABLED=true")
        self._secret = settings.dev_auth_secret.get_secret_value()
        self._issuer = settings.dev_auth_issuer

    def verify(self, token: str) -> Claims:
        try:
            payload = jwt.decode(
                token,
                self._secret,
                algorithms=["HS256"],
                issuer=self._issuer,
                options={"require": ["exp", "sub"]},
                leeway=30,
            )
        except jwt.PyJWTError as exc:
            raise Unauthorized("Invalid or expired dev token.", code="TOKEN_INVALID") from exc
        return _claims_from(payload)


def mint_dev_token(
    settings: Settings, *, subject: str, email: str, name: str | None = None, ttl_seconds: int = 3600
) -> str:
    """Used by scripts/dev_token.py and tests. Guarded the same way as :class:`DevVerifier`."""
    if settings.environment not in {"local", "test"}:
        raise RuntimeError("dev tokens can only be minted in local/test environments")
    now = int(time.time())
    return jwt.encode(
        {
            "sub": subject,
            "email": email,
            "email_verified": True,
            "name": name,
            "iss": settings.dev_auth_issuer,
            "iat": now,
            "exp": now + ttl_seconds,
        },
        settings.dev_auth_secret.get_secret_value(),
        algorithm="HS256",
    )


_verifier: TokenVerifier | None = None


def get_verifier() -> TokenVerifier:
    global _verifier  # noqa: PLW0603
    if _verifier is None:
        s = get_settings()
        _verifier = DevVerifier(s) if s.dev_auth_enabled else OidcVerifier(s)
    return _verifier


def set_verifier(verifier: TokenVerifier | None) -> None:
    """Test hook."""
    global _verifier  # noqa: PLW0603
    _verifier = verifier
