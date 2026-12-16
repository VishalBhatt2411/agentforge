"""Salesforce integration errors. Messages never contain tokens or raw response bodies."""

from __future__ import annotations


class SalesforceError(Exception):
    def __init__(self, message: str, *, status: int | None = None, error_code: str | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.error_code = error_code


class SalesforceAuthError(SalesforceError):
    """Token invalid/expired/revoked (HTTP 401/403 on session, or invalid_grant on refresh)."""


class SalesforceRateLimited(SalesforceError):
    pass


class SalesforceUnavailable(SalesforceError):
    """Transient 5xx / network failure after retries."""


class UnsafeInstanceUrl(SalesforceError):
    """The instance URL returned by an OAuth response is not a Salesforce host (SSRF / token-exfiltration guard)."""
