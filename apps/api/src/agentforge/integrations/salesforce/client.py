"""Read-only Salesforce REST/Tooling client used for verification and discovery. No writes, ever."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

import httpx

from agentforge.integrations.salesforce import http
from agentforge.integrations.salesforce.errors import SalesforceAuthError, SalesforceError
from agentforge.integrations.salesforce.hosts import validate_instance_url

_SOBJECT = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,60}(__c|__mdt|__e|__x)?$")
_VERSION = re.compile(r"^\d{2}\.0$")


class SalesforceClient:
    """Wraps one org + one access token. ``on_unauthorized`` may return a fresh token to retry once."""

    def __init__(
        self,
        instance_url: str,
        access_token: str,
        api_version: str,
        *,
        on_unauthorized: Callable[[], str | None] | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        if not _VERSION.match(api_version):
            raise ValueError("api_version must look like '68.0'")
        self.instance_url = validate_instance_url(instance_url)
        self._token = access_token
        self.api_version = api_version
        self._on_unauthorized = on_unauthorized
        self._http = client or http.new_client()

    @property
    def access_token(self) -> str:
        return self._token

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> SalesforceClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ── low level ──
    def _get(self, path: str, params: dict[str, str] | None = None) -> Any:
        url = f"{self.instance_url}{path}"
        for attempt in (0, 1):
            resp = http.request_with_retry(
                self._http,
                "GET",
                url,
                params=params,
                headers={"Authorization": f"Bearer {self._token}", "Accept": "application/json"},
            )
            if resp.status_code == 401 and attempt == 0 and self._on_unauthorized:
                fresh = self._on_unauthorized()
                if fresh:
                    self._token = fresh
                    continue
            http.raise_for_status(resp)
            return resp.json()
        raise SalesforceAuthError("Salesforce rejected the session.", status=401)  # pragma: no cover

    def _data(self, suffix: str) -> str:
        return f"/services/data/v{self.api_version}{suffix}"

    # ── identity / environment ──
    def userinfo(self) -> dict[str, Any]:
        return dict(self._get("/services/oauth2/userinfo"))

    def organization(self) -> dict[str, Any]:
        data = self._get(
            self._data("/query"),
            {"q": "SELECT Id, Name, IsSandbox, OrganizationType FROM Organization LIMIT 1"},
        )
        records = data.get("records") or []
        if not records:
            raise SalesforceError("Organization record not returned.")
        return dict(records[0])

    def supported_versions(self) -> list[str]:
        data = self._get("/services/data/")
        return sorted((v["version"] for v in data if _VERSION.match(str(v.get("version", "")))), key=float)

    # ── discovery primitives (metadata only) ──
    def describe(self, sobject: str) -> dict[str, Any]:
        if not _SOBJECT.match(sobject):
            raise ValueError(f"invalid sobject name: {sobject!r}")
        return dict(self._get(self._data(f"/sobjects/{sobject}/describe")))

    def query(self, soql: str) -> list[dict[str, Any]]:
        data = self._get(self._data("/query"), {"q": soql})
        return list(data.get("records") or [])

    def tooling_sobjects(self) -> list[str]:
        data = self._get(self._data("/tooling/sobjects"))
        return [s["name"] for s in data.get("sobjects", [])]

    def invocable_actions(self, kind: str) -> list[dict[str, Any]]:
        if kind not in {"apex", "flow"}:
            raise ValueError("kind must be 'apex' or 'flow'")
        data = self._get(self._data(f"/actions/custom/{kind}"))
        return list(data.get("actions") or [])
