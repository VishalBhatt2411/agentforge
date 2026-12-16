from __future__ import annotations

import copy

from agentforge.domain.rules import InventoryFacts, Severity, blocking, evaluate
from agentforge.domain.spec import AgentSpec

BASE = {
    "schema_version": "1.0",
    "agent": {
        "developer_name": "Sales_Copilot",
        "label": "Sales Copilot",
        "purpose": "Help reps",
        "target_api_version": "68.0",
    },
    "components": [
        {
            "key": "opps",
            "label": "Opps",
            "purpose": "p",
            "instructions": ["do it"],
            "data_requirements": [
                {
                    "object": "Opportunity",
                    "fields": ["Name", "StageName"],
                    "access": "read",
                    "provenance": "verified",
                }
            ],
            "actions": ["summarize"],
        }
    ],
    "actions": [{"key": "summarize", "label": "Summarize", "description": "d", "implementation": "standard"}],
    "guardrails": ["Be safe"],
    "assumptions": [],
    "unresolved_questions": [],
}
INV = InventoryFacts(
    available=True,
    objects={"Opportunity": frozenset({"Name", "StageName", "Id"})},
    flows=frozenset({"Update_Opp"}),
    apex_actions=frozenset({"GetDeal"}),
    readiness="ready",
)


def spec(**patch: object) -> AgentSpec:
    d = copy.deepcopy(BASE)
    for k, v in patch.items():
        d[k] = v
    return AgentSpec.model_validate(d)


def codes(findings: list, sev: Severity | None = None) -> set[str]:
    return {f.code for f in findings if sev is None or f.severity is sev}


def test_clean_spec_has_no_blockers() -> None:
    assert not blocking(evaluate(spec(), INV))


def test_unverified_inventory_is_a_warning_not_silence() -> None:
    f = evaluate(spec(), InventoryFacts())
    assert "INVENTORY_UNAVAILABLE" in codes(f, Severity.WARNING) and not blocking(f)


def test_failed_or_running_snapshots_are_treated_as_unknown() -> None:
    for status in ("failed", "running", None):
        assert not InventoryFacts.from_snapshot(
            {"status": status, "objects": [{"name": "Opportunity", "fields": []}]}
        ).available
    assert not InventoryFacts.from_snapshot(None).available


def test_claiming_verified_for_a_missing_object_or_field_blocks_approval() -> None:
    s = spec()
    s.components[0].data_requirements[0].object = "Ghost__c"
    assert "OBJECT_NOT_FOUND" in codes(evaluate(s, INV), Severity.ERROR)
    s2 = spec()
    s2.components[0].data_requirements[0].fields = ["Name", "Nope__c"]
    f = evaluate(s2, INV)
    assert "FIELD_NOT_FOUND" in codes(f, Severity.ERROR)


def test_assumed_missing_metadata_only_warns() -> None:
    s = spec()
    d = s.components[0].data_requirements[0]
    d.object, d.provenance = "Ghost__c", "assumed"
    f = evaluate(s, INV)
    assert "OBJECT_NOT_FOUND" in codes(f, Severity.WARNING) and not blocking(f)


def test_reuse_of_a_nonexistent_flow_blocks() -> None:
    s = spec()
    s.actions[0].reuse_existing = "Made_Up_Flow"
    assert "REUSE_TARGET_MISSING" in codes(evaluate(s, INV), Severity.ERROR)
    s.actions[0].reuse_existing = "Update_Opp"
    assert not blocking(evaluate(s, INV))


def test_custom_logic_that_is_not_generated_is_flagged() -> None:
    s = spec()
    s.actions[0].implementation = "flow"
    assert "CUSTOM_LOGIC_NOT_GENERATED" in codes(evaluate(s, INV), Severity.WARNING)


def test_blocking_questions_and_old_api_versions_block() -> None:
    s = spec(unresolved_questions=[{"question": "Which region?", "blocking": True}])
    assert "BLOCKING_QUESTION" in codes(evaluate(s, INV), Severity.ERROR)
    old = spec()
    old.agent.target_api_version = "66.0"
    assert "API_VERSION_UNSUPPORTED" in codes(evaluate(old, INV), Severity.ERROR)


def test_sensitive_fields_and_orphan_actions_warn() -> None:
    s = spec()
    s.components[0].data_requirements[0].fields = ["Name", "SSN__c"]
    s.components[0].actions = []
    c = codes(evaluate(s, InventoryFacts()), Severity.WARNING)
    assert {"SENSITIVE_FIELD", "ACTION_UNUSED"} <= c


def test_readiness_and_partial_discovery_warn() -> None:
    f = evaluate(
        spec(), InventoryFacts(available=True, objects=INV.objects, readiness="not_detected", partial=True)
    )
    assert {"AGENTFORCE_READINESS", "INVENTORY_PARTIAL"} <= codes(f, Severity.WARNING)
