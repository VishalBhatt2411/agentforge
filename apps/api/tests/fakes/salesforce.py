"""A faithful-enough fake of the Salesforce endpoints AgentForge uses, served through httpx.MockTransport.

It records every request so tests can assert *where* tokens were (not) sent.
"""

from __future__ import annotations

import base64
import hashlib
import json
import uuid
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx

INSTANCE = "https://acme.my.salesforce.com"


@dataclass
class FakeSalesforce:
    org_id: str = "00D5g000000FAKEAAA"
    org_name: str = "Acme Corp"
    is_sandbox: bool = True
    org_type: str = "Enterprise Edition"
    scopes: str = "api refresh_token"
    instance_url: str = INSTANCE
    code: str = "valid-auth-code"
    api_versions: tuple[str, ...] = ("66.0", "67.0", "68.0")
    access_token: str = "at-initial-0123456789"
    refresh_token: str = "rt-secret-0123456789"
    fail_describe: set[str] = field(default_factory=set)
    agentforce_signals: tuple[str, ...] = ("AiAuthoringBundle", "AiAgentDefinition")
    challenge: str | None = None
    requests: list[httpx.Request] = field(default_factory=list)
    revoked: list[str] = field(default_factory=list)
    refreshes: int = 0
    _generation: int = 0

    # ── helpers ──
    def expire_access_token(self) -> None:
        self._generation += 1
        self.access_token = f"at-expired-{self._generation}"
        self._valid = False

    _valid: bool = True

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._handle)

    def hosts_called(self) -> set[str]:
        return {r.url.host for r in self.requests}

    def bearer_hosts(self) -> set[str]:
        return {r.url.host for r in self.requests if r.headers.get("authorization", "").startswith("Bearer ")}

    def capture_challenge(self, authorize_url: str) -> str:
        q = parse_qs(urlsplit(authorize_url).query)
        self.challenge = q["code_challenge"][0]
        return q["state"][0]

    # ── dispatcher ──
    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if path == "/services/oauth2/token":
            return self._token(request)
        if path == "/services/oauth2/revoke":
            self.revoked.append(parse_qs(request.content.decode())["token"][0])
            return httpx.Response(200)
        auth = request.headers.get("authorization", "")
        if auth != f"Bearer {self.access_token}" or not self._valid:
            return httpx.Response(
                401, json=[{"errorCode": "INVALID_SESSION_ID", "message": "Session expired"}]
            )
        if path == "/services/oauth2/userinfo":
            return httpx.Response(
                200,
                json={"organization_id": self.org_id, "preferred_username": "dev@acme.example", "sub": "x"},
            )
        if path == "/services/data/":
            return httpx.Response(
                200,
                json=[{"version": v, "label": v, "url": f"/services/data/v{v}"} for v in self.api_versions],
            )
        if path.endswith("/query"):
            return self._query(parse_qs(request.url.query.decode())["q"][0])
        if "/sobjects/" in path and path.endswith("/describe"):
            name = path.split("/sobjects/")[1].split("/")[0]
            if name in self.fail_describe:
                return httpx.Response(403, json=[{"errorCode": "INSUFFICIENT_ACCESS", "message": "no"}])
            return httpx.Response(200, json=self._describe(name))
        if path.endswith("/tooling/sobjects"):
            return httpx.Response(
                200,
                json={"sobjects": [{"name": n} for n in self.agentforce_signals] + [{"name": "ApexClass"}]},
            )
        if path.endswith("/actions/custom/apex"):
            return httpx.Response(
                200, json={"actions": [{"label": "Get Deal", "name": "GetDeal", "type": "apex"}]}
            )
        if path.endswith("/actions/custom/flow"):
            return httpx.Response(
                200, json={"actions": [{"label": "Create Task", "name": "Create_Task_Flow", "type": "flow"}]}
            )
        return httpx.Response(404, json=[{"errorCode": "NOT_FOUND", "message": path}])

    def _token(self, request: httpx.Request) -> httpx.Response:
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        if form["grant_type"] == "authorization_code":
            if form["code"] != self.code:
                return httpx.Response(400, json={"error": "invalid_grant", "error_description": "bad code"})
            if self.challenge is not None:
                digest = (
                    base64.urlsafe_b64encode(hashlib.sha256(form["code_verifier"].encode()).digest())
                    .decode()
                    .rstrip("=")
                )
                if digest != self.challenge:
                    return httpx.Response(400, json={"error": "invalid_grant", "error_description": "pkce"})
            self._valid = True
            return httpx.Response(
                200,
                json={
                    "access_token": self.access_token,
                    "refresh_token": self.refresh_token,
                    "instance_url": self.instance_url,
                    "scope": self.scopes,
                    "issued_at": "1",
                    "id": f"https://login.salesforce.com/id/{self.org_id}/005",
                },
            )
        if form["grant_type"] == "refresh_token":
            if form["refresh_token"] != self.refresh_token:
                return httpx.Response(400, json={"error": "invalid_grant"})
            self.refreshes += 1
            self.access_token = f"at-refreshed-{self.refreshes}"
            self._valid = True
            return httpx.Response(
                200,
                json={
                    "access_token": self.access_token,
                    "instance_url": self.instance_url,
                    "scope": self.scopes,
                },
            )
        return httpx.Response(400, json={"error": "unsupported_grant_type"})

    def _query(self, soql: str) -> httpx.Response:
        if "FROM Organization" in soql:
            return httpx.Response(
                200,
                json={
                    "records": [
                        {
                            "Id": self.org_id,
                            "Name": self.org_name,
                            "IsSandbox": self.is_sandbox,
                            "OrganizationType": self.org_type,
                        }
                    ]
                },
            )
        if "FROM PermissionSet" in soql:
            return httpx.Response(
                200,
                json={
                    "records": [
                        {
                            "Name": "Sales_Cloud_User",
                            "Label": "Sales Cloud User",
                            "IsCustom": False,
                            "NamespacePrefix": None,
                        }
                    ]
                },
            )
        return httpx.Response(400, json=[{"errorCode": "MALFORMED_QUERY", "message": soql}])

    @staticmethod
    def _describe(name: str) -> dict[str, Any]:
        return {
            "name": name,
            "label": name,
            "custom": False,
            "queryable": True,
            "createable": True,
            "updateable": True,
            "deletable": True,
            "fields": [
                {
                    "name": "Id",
                    "label": "ID",
                    "type": "id",
                    "nillable": False,
                    "createable": False,
                    "updateable": False,
                },
                {
                    "name": "Name",
                    "label": "Name",
                    "type": "string",
                    "nillable": False,
                    "createable": True,
                    "updateable": True,
                    "length": 120,
                },
            ],
            "recordTypeInfos": [{"master": True, "name": "Master", "developerName": "Master"}],
        }


def new_id() -> str:
    return uuid.uuid4().hex


_ = json
