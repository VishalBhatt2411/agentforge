"""OAuth 2.0 authorization-code flow with PKCE (S256) for Salesforce (ADR-0012)."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import secrets
from dataclasses import dataclass
from urllib.parse import urlencode

from pydantic import BaseModel

from agentforge.core.config import Settings
from agentforge.domain.enums import OrgType
from agentforge.domain.environment import login_host_for
from agentforge.integrations.salesforce import http
from agentforge.integrations.salesforce.errors import SalesforceAuthError, SalesforceError
from agentforge.integrations.salesforce.hosts import validate_instance_url


@dataclass(frozen=True)
class Pkce:
    verifier: str
    challenge: str


def new_pkce() -> Pkce:
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).decode().rstrip("=")
    )
    return Pkce(verifier, challenge)


def new_state() -> str:
    return secrets.token_urlsafe(32)


def hash_state(state: str) -> str:
    return hashlib.sha256(state.encode()).hexdigest()


def authorize_url(
    settings: Settings, *, declared: OrgType, state: str, challenge: str, redirect_uri: str
) -> str:
    if not settings.salesforce_client_id:
        raise SalesforceError("SALESFORCE_CLIENT_ID is not configured.")
    query = urlencode(
        {
            "response_type": "code",
            "client_id": settings.salesforce_client_id,
            "redirect_uri": redirect_uri,
            "scope": settings.salesforce_scopes,
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "prompt": "login consent",
        }
    )
    return f"{login_host_for(declared)}/services/oauth2/authorize?{query}"


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str | None = None
    instance_url: str
    scope: str = ""
    issued_at: str | None = None
    id: str | None = None

    def scopes(self) -> list[str]:
        return sorted(set(self.scope.split()))


def _post_token(settings: Settings, host: str, data: dict[str, str]) -> TokenResponse:
    with http.new_client() as client:
        resp = http.request_with_retry(client, "POST", f"{host}/services/oauth2/token", data=data, retries=2)
    if resp.status_code >= 400:
        code = None
        with contextlib.suppress(ValueError):
            code = resp.json().get("error")
        raise SalesforceAuthError(
            "Salesforce rejected the OAuth request.", status=resp.status_code, error_code=code
        )
    token = TokenResponse.model_validate(resp.json())
    token.instance_url = validate_instance_url(token.instance_url)  # tokens only ever go to Salesforce hosts
    return token


def exchange_code(
    settings: Settings, *, declared: OrgType, code: str, verifier: str, redirect_uri: str
) -> TokenResponse:
    secret = settings.salesforce_client_secret.get_secret_value() if settings.salesforce_client_secret else ""
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "client_id": settings.salesforce_client_id or "",
        "redirect_uri": redirect_uri,
        "code_verifier": verifier,
    }
    if secret:
        data["client_secret"] = secret
    return _post_token(settings, login_host_for(declared), data)


def refresh_access_token(settings: Settings, *, instance_url: str, refresh_token: str) -> TokenResponse:
    secret = settings.salesforce_client_secret.get_secret_value() if settings.salesforce_client_secret else ""
    data = {
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "client_id": settings.salesforce_client_id or "",
    }
    if secret:
        data["client_secret"] = secret
    host = validate_instance_url(instance_url)
    tok = _post_token(settings, host, data)
    return tok


def revoke(settings: Settings, *, instance_url: str, token: str) -> None:
    """Best-effort revocation of a refresh/access token. Never raises to the caller."""
    try:
        host = validate_instance_url(instance_url)
        with http.new_client() as client:
            http.request_with_retry(
                client, "POST", f"{host}/services/oauth2/revoke", data={"token": token}, retries=1
            )
    except Exception:  # noqa: S110 - revocation is best effort; the local token is destroyed regardless
        pass
