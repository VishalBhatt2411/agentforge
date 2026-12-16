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

    def analyzed_requirement(self, sf, project: dict[str, Any], content: str | None = None) -> dict[str, Any]:
        """Add a requirement and run the analysis job to completion."""
        from agentforge.worker import runner

        text = content or (
            "Sales reps need an agent that can summarize an opportunity, draft follow-up emails and update the next step on "
            "the Opportunity after confirming with the rep. Reps must only see their own accounts."
        )
        req = self.api.post(
            f"/projects/{project['id']}/requirements", self["DEVELOPER"], self.org, json={"content": text}
        ).json()
        assert (
            self.api.post(f"/requirements/{req['id']}/analyze", self["DEVELOPER"], self.org).status_code
            == 202
        )
        assert runner.run_once("t")
        return self.api.get(f"/requirements/{req['id']}", self["VIEWER"], self.org).json()

    def spec(self, sf, project: dict[str, Any], discover: bool = True) -> dict[str, Any]:
        """Analysed requirement (+ optional discovery) -> generated draft spec."""
        from agentforge.worker import runner

        if discover:
            self.api.post(
                f"/salesforce/connections/{project['connection']['id']}/discover", self["ARCHITECT"], self.org
            )
            assert runner.run_once("t")
        req = self.analyzed_requirement(sf, project)
        r = self.api.post(
            f"/projects/{project['id']}/specs/generate",
            self["ARCHITECT"],
            self.org,
            json={"requirement_id": req["id"]},
        )
        assert r.status_code == 202, r.text
        assert runner.run_once("t")
        specs = self.api.get(f"/projects/{project['id']}/specs", self["VIEWER"], self.org).json()
        return self.api.get(f"/specs/{specs[0]['id']}", self["VIEWER"], self.org).json()

    def approved_spec(self, sf, project: dict[str, Any]) -> dict[str, Any]:
        spec = self.spec(sf, project)
        r = self.api.post(f"/specs/{spec['id']}/approve", self["ARCHITECT"], self.org)
        assert r.status_code == 200, r.text
        return r.json()

    def package(self, sf, project: dict[str, Any], spec: dict[str, Any] | None = None) -> dict[str, Any]:
        """Approved spec -> generated package (runs the generation job)."""
        from agentforge.worker import runner

        spec = spec or self.approved_spec(sf, project)
        r = self.api.post(
            f"/projects/{project['id']}/generate", self["DEVELOPER"], self.org, json={"spec_id": spec["id"]}
        )
        assert r.status_code == 202, r.text
        assert runner.run_once("t")
        pkgs = self.api.get(f"/projects/{project['id']}/packages", self["VIEWER"], self.org).json()
        return next(p for p in pkgs if p["spec_id"] == spec["id"])
