"""API-level test harness: a stub token verifier + a tiny client wrapper."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

from fastapi.testclient import TestClient

from agentforge.core.errors import Unauthorized
from agentforge.core.security import Claims


class StubVerifier:
    """Tokens look like ``test|<subject>|<email>``; anything else is rejected (mirrors real verification failures)."""

    def verify(self, token: str) -> Claims:
        parts = token.split("|")
        if len(parts) != 3 or parts[0] != "test":
            raise Unauthorized("Invalid or expired token.", code="TOKEN_INVALID")
        return Claims(subject=parts[1], email=parts[2], name=parts[2].split("@")[0])


@dataclass
class Actor:
    email: str
    subject: str = field(default_factory=lambda: f"sub-{uuid.uuid4().hex}")

    @property
    def token(self) -> str:
        return f"test|{self.subject}|{self.email}"


class Api:
    def __init__(self, client: TestClient) -> None:
        self.client = client
        self.base = "/api/v1"

    def request(self, method: str, path: str, actor: Actor | None, org: str | uuid.UUID | None = None,
                json: Any = None, headers: dict[str, str] | None = None, **kw: Any):
        h = dict(headers or {})
        if actor:
            h["Authorization"] = f"Bearer {actor.token}"
        if org:
            h["X-Organization-Id"] = str(org)
        return self.client.request(method, f"{self.base}{path}", json=json, headers=h, **kw)

    def get(self, path: str, actor: Actor | None, org: Any = None, **kw: Any):
        return self.request("GET", path, actor, org, **kw)

    def post(self, path: str, actor: Actor | None, org: Any = None, json: Any = None, **kw: Any):
        return self.request("POST", path, actor, org, json=json, **kw)

    def patch(self, path: str, actor: Actor | None, org: Any = None, json: Any = None, **kw: Any):
        return self.request("PATCH", path, actor, org, json=json, **kw)

    def delete(self, path: str, actor: Actor | None, org: Any = None, **kw: Any):
        return self.request("DELETE", path, actor, org, **kw)

    # conveniences ---------------------------------------------------------------------------------
    def create_org(self, actor: Actor, name: str = "Acme Partners") -> str:
        r = self.post("/organizations", actor, json={"name": name})
        assert r.status_code == 201, r.text
        return str(r.json()["id"])

    def add_member(self, owner: Actor, org: str, member: Actor, role: str) -> None:
        r = self.post(f"/organizations/{org}/members", owner, org, json={"email": member.email, "role": role})
        assert r.status_code == 201, r.text
        assert self.get("/auth/me", member).status_code == 200  # accepts the pending invitation
