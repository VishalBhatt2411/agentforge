"""HTTP client factory with a test seam and bounded retry/backoff for transient failures."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

import httpx

from agentforge.core.config import get_settings
from agentforge.integrations.salesforce.errors import (
    SalesforceAuthError,
    SalesforceError,
    SalesforceRateLimited,
    SalesforceUnavailable,
)

log = logging.getLogger(__name__)
_transport_override: httpx.BaseTransport | None = None
_sleep: Callable[[float], None] = time.sleep


def set_transport(
    transport: httpx.BaseTransport | None, *, sleep: Callable[[float], None] | None = None
) -> None:
    """Test hook: route all Salesforce calls through ``transport`` (and skip real sleeping)."""
    global _transport_override, _sleep  # noqa: PLW0603
    _transport_override = transport
    _sleep = sleep or time.sleep


def new_client() -> httpx.Client:
    s = get_settings()
    return httpx.Client(
        timeout=httpx.Timeout(s.salesforce_http_timeout_seconds),
        transport=_transport_override,
        follow_redirects=False,
        headers={"User-Agent": "AgentForge/0.1"},
    )


def request_with_retry(
    client: httpx.Client, method: str, url: str, *, retries: int = 3, **kw: Any
) -> httpx.Response:
    """Retry network errors, 429 and 5xx with exponential backoff. 4xx (other than 429) is returned to the caller."""
    delay = 0.5
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            resp = client.request(method, url, **kw)
        except httpx.TransportError as exc:
            last = exc
        else:
            if resp.status_code == 429 or resp.status_code >= 500:
                last = (
                    SalesforceRateLimited("rate limited", status=429)
                    if resp.status_code == 429
                    else SalesforceUnavailable(
                        f"Salesforce returned {resp.status_code}", status=resp.status_code
                    )
                )
                retry_after = resp.headers.get("Retry-After")
                if retry_after and retry_after.isdigit():
                    delay = min(float(retry_after), 30.0)
            else:
                return resp
        if attempt < retries:
            log.info("salesforce request retry %d/%d", attempt + 1, retries)
            _sleep(delay)
            delay = min(delay * 2, 10.0)
    if isinstance(last, SalesforceError):
        raise last
    raise SalesforceUnavailable("Salesforce is unreachable.") from last


def raise_for_status(resp: httpx.Response) -> None:
    if resp.status_code < 400:
        return
    code = None
    try:
        body = resp.json()
        if isinstance(body, list) and body:
            code = body[0].get("errorCode")
        elif isinstance(body, dict):
            code = body.get("error") or body.get("errorCode")
    except ValueError:
        pass
    if resp.status_code in (401,) or code in {"invalid_grant", "INVALID_SESSION_ID"}:
        raise SalesforceAuthError(
            "Salesforce rejected the session.", status=resp.status_code, error_code=code
        )
    raise SalesforceError(
        f"Salesforce request failed ({resp.status_code}).", status=resp.status_code, error_code=code
    )
