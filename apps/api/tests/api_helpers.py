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

    def request(
        self,
        method: str,
        path: str,
        actor: Actor | None,
        org: str | uuid.UUID | None = None,
        json: Any = None,
        headers: dict[str, str] | None = None,
        **kw: Any,
    ):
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

    def put(self, path: str, actor: Actor | None, org: Any = None, json: Any = None, **kw: Any):
        return self.request("PUT", path, actor, org, json=json, **kw)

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


class Team:
    """An org with one actor per role, for permission-sensitive tests."""

    ROLES = ("ADMIN", "ARCHITECT", "DEVELOPER", "QA", "VIEWER")

    def __init__(self, api: Api) -> None:
        self.api = api
        self.owner = Actor(f"owner-{uuid.uuid4().hex[:6]}@example.com")
        self.org = api.create_org(self.owner)
        self.by_role: dict[str, Actor] = {"OWNER": self.owner}
        for role in self.ROLES:
            a = Actor(f"{role.lower()}-{uuid.uuid4().hex[:6]}@example.com")
            api.add_member(self.owner, self.org, a, role)
            self.by_role[role] = a

    def __getitem__(self, role: str) -> Actor:
        return self.by_role[role]

    def client(self, name: str = "Globex") -> str:
        r = self.api.post("/clients", self["ARCHITECT"], self.org, json={"name": name})
        assert r.status_code == 201, r.text
        return str(r.json()["id"])

    def connect(self, sf, client_id: str, env: str = "sandbox", label: str = "Org") -> dict[str, Any]:
        """Run the full OAuth dance against the fake and return the ConnectionOut."""
        r = self.api.post(
            f"/clients/{client_id}/salesforce/connect",
            self["ARCHITECT"],
            self.org,
            json={"environment": env, "label": label},
        )
        assert r.status_code == 200, r.text
        state = sf.capture_challenge(r.json()["authorize_url"])
        cb = self.api.post(
            "/salesforce/oauth/callback", self["ARCHITECT"], self.org, json={"code": sf.code, "state": state}
        )
        assert cb.status_code == 201, cb.text
        return cb.json()

    def project(self, sf, name: str = "Sales Copilot") -> dict[str, Any]:
        """Client + connected sandbox + project, returned as ProjectOut (plus the connection id)."""
        client_id = self.client(f"Client-{uuid.uuid4().hex[:6]}")
        conn = self.connect(sf, client_id)
        r = self.api.post(
            "/projects",
            self["ARCHITECT"],
            self.org,
            json={"client_id": client_id, "connection_id": conn["id"], "name": name},
        )
        assert r.status_code == 201, r.text
        return {**r.json(), "connection": conn}
