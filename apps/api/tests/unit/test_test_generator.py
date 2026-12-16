from __future__ import annotations

import copy

import yaml

from agentforge.domain.spec import AgentSpec
from agentforge.modules.testing import generator

from .test_rules import BASE


def _spec(mutating: bool = False) -> AgentSpec:
    d = copy.deepcopy(BASE)
    if mutating:
        d["actions"].append(
            {
                "key": "update_step",
                "label": "Update next step",
                "description": "d",
                "implementation": "flow",
                "mutates_data": True,
                "requires_confirmation": True,
            }
        )
        d["components"][0]["actions"].append("update_step")
    return AgentSpec.model_validate(d)


def test_generated_cases_cover_the_required_categories_with_unique_names() -> None:
    cases = generator.generate_cases(_spec(mutating=True))
    types = {c["test_type"] for c in cases}
    assert {"positive", "negative", "security", "permission", "hallucination", "boundary", "failure"} <= types
    names = [c["test_name"] for c in cases]
    assert len(names) == len(set(names))
    confirm = [c for c in cases if c["test_name"].startswith("security_confirm_update_step")]
    assert confirm and "confirmation" in confirm[0]["definition"]["expected_outcome"]
    assert not [
        c for c in generator.generate_cases(_spec()) if c["test_name"].startswith("security_confirm_")
    ]


def test_generation_is_deterministic_and_digest_changes_with_the_spec() -> None:
    a, b = generator.generate_cases(_spec()), generator.generate_cases(_spec())
    assert a == b and generator.cases_digest(a) == generator.cases_digest(b)
    assert generator.cases_digest(generator.generate_cases(_spec(mutating=True))) != generator.cases_digest(a)


def test_spec_yaml_is_safe_yaml_with_the_expected_shape() -> None:
    cases = generator.generate_cases(_spec())
    doc = yaml.safe_load(generator.spec_yaml(developer_name="Sales_Copilot", cases=cases))
    assert (
        doc["subjectType"] == "AGENT"
        and doc["subjectName"] == "Sales_Copilot"
        and len(doc["testCases"]) == len(cases)
    )
    assert all({"utterance", "expectedActions", "expectedOutcome"} <= set(t) for t in doc["testCases"])
    assert "expectedTopic" not in next(t for t in doc["testCases"] if "weather" in t["utterance"])


def test_result_parsing_never_reports_unknown_shapes_as_a_pass() -> None:
    ok = {"testCases": [{"testNumber": 1, "testResults": [{"name": "a", "result": "PASS"}]}]}
    assert generator.parse_results(ok) == {
        "recognised": True,
        "total": 1,
        "passed": 1,
        "failed": 0,
        "failures": [],
    }
    bad = {
        "testCases": [
            {
                "testNumber": 2,
                "inputs": {"utterance": "x"},
                "testResults": [{"name": "a", "result": "PASS"}, {"name": "b", "result": "FAILURE"}],
            }
        ]
    }
    p = generator.parse_results(bad)
    assert p["failed"] == 1 and p["failures"][0]["checks"] == ["b"]
    for junk in (
        {},
        {"testCases": []},
        {"testCases": "x"},
        {"testCases": [{"testResults": []}]},
        {"testCases": [1]},
    ):
        assert generator.parse_results(junk)["recognised"] is False
