from __future__ import annotations

import pytest

from .api_helpers import Api, Team
from .fakes.cli import FakeCli
from .fakes.salesforce import FakeSalesforce
from .test_deployments_api import Sandbox, post

pytestmark = pytest.mark.db


def test_dashboard_rolls_up_only_the_callers_tenant_and_respects_roles(
    api: Api, sf: FakeSalesforce, cli: FakeCli
) -> None:
    a, b = Team(api), Team(api)
    s = Sandbox(api, a, sf)
    d = s.create().json()
    post(api, a, "DEVELOPER", f"/deployments/{d['id']}/submit")

    admin = api.get("/dashboard", a["ADMIN"], a.org).json()
    assert admin["clients"] == 1 and admin["connections"] == 1
    assert admin["deployments_by_status"] == {"pending_approval": 1}
    assert [c["id"] for c in admin["awaiting_my_approval"]] == [d["id"]]
    assert admin["recent_activity"], "admins may read the audit trail"
    assert admin["production_deployments_enabled"] is False and sum(admin["projects_by_status"].values()) == 1

    dev = api.get("/dashboard", a["DEVELOPER"], a.org).json()
    assert (
        dev["awaiting_my_approval"] == [] and dev["recent_activity"] == []
    )  # not their duty / not their data
    assert [c["id"] for c in dev["recent_deployments"]] == [d["id"]]

    other = api.get("/dashboard", b.owner, b.org).json()
    assert (
        other["clients"] == 0 and other["deployments_by_status"] == {} and other["recent_deployments"] == []
    )
    assert api.client.get("/api/v1/dashboard").status_code == 401
