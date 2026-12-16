"""Canonical, Salesforce-neutral specifications (ADR-0007).

* :class:`RequirementDoc` — Stage 1 output (what the business wants).
* :class:`AgentSpec` — Stage 2 output / the editable, approvable blueprint.

Only the template adapter layer maps these to Salesforce metadata.
"""

from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

SCHEMA_VERSION: Literal["1.0"] = "1.0"
REQUIREMENT_SCHEMA_VERSION: Literal["1.0"] = "1.0"

_API_NAME = re.compile(r"^[A-Za-z](?:[A-Za-z0-9]|_(?!_))*[A-Za-z0-9]$|^[A-Za-z]$")
_KEY = re.compile(r"^[a-z][a-z0-9_]{0,62}$")

ApiName = Annotated[str, StringConstraints(min_length=1, max_length=80)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def is_valid_api_name(value: str) -> bool:
    """Salesforce API-name shape: letters/digits/underscore, starts with a letter, no trailing or double underscore."""
    return bool(_API_NAME.match(value)) and len(value) <= 80


# ───────────────────────────── Stage 1: requirement ─────────────────────────────


class RequirementTopic(Strict):
    name: ShortText
    purpose: Text
    required_objects: list[ShortText] = Field(default_factory=list)


class RequirementAction(Strict):
    name: ShortText
    description: Text
    requires_confirmation: bool = False
    mutates_data: bool = False


class Ambiguity(Strict):
    question: Text
    why_it_matters: ShortText | None = None
    blocking: bool = False


class RequirementDoc(Strict):
    schema_version: Literal["1.0"] = REQUIREMENT_SCHEMA_VERSION
    business_objective: Text
    personas: list[ShortText] = Field(default_factory=list)
    topics: list[RequirementTopic] = Field(min_length=1)
    actions: list[RequirementAction] = Field(default_factory=list)
    business_rules: list[Text] = Field(default_factory=list)
    exception_scenarios: list[Text] = Field(default_factory=list)
    security_restrictions: list[Text] = Field(default_factory=list)
    success_criteria: list[Text] = Field(default_factory=list)
    out_of_scope: list[Text] = Field(default_factory=list)
    ambiguities: list[Ambiguity] = Field(default_factory=list)

    @property
    def has_blocking_ambiguity(self) -> bool:
        return any(a.blocking for a in self.ambiguities)


# ───────────────────────────── Stage 2: agent spec ─────────────────────────────

AgentFamily = Literal["internal"]
ActionImplementation = Literal["standard", "flow", "apex"]
Provenance = Literal["verified", "assumed"]


class AgentSection(Strict):
    developer_name: ApiName
    label: ShortText
    purpose: Text
    agent_family: AgentFamily = "internal"
    target_api_version: Annotated[str, StringConstraints(pattern=r"^\d{2}\.0$")]

    @field_validator("developer_name")
    @classmethod
    def _api_name(cls, v: str) -> str:
        if not is_valid_api_name(v):
            raise ValueError(
                "developer_name must be a valid Salesforce API name (letters, digits, single underscores)"
            )
        return v


class DataRequirement(Strict):
    object: ShortText
    fields: list[ShortText] = Field(default_factory=list)
    access: Literal["read", "create", "update"] = "read"
    provenance: Provenance = "assumed"


class AgentComponent(Strict):
    """Salesforce-neutral unit of agent behaviour (maps to topic/subagent in the adapter)."""

    key: Annotated[str, StringConstraints(pattern=_KEY.pattern)]
    kind: Literal["agent_component"] = "agent_component"
    label: ShortText
    purpose: Text
    instructions: list[Text] = Field(min_length=1)
    data_requirements: list[DataRequirement] = Field(default_factory=list)
    actions: list[Annotated[str, StringConstraints(pattern=_KEY.pattern)]] = Field(default_factory=list)


class ActionInput(Strict):
    name: Annotated[str, StringConstraints(pattern=_KEY.pattern)]
    type: Literal["string", "id", "date", "boolean", "number"] = "string"
    description: ShortText
    required: bool = True


class AgentAction(Strict):
    key: Annotated[str, StringConstraints(pattern=_KEY.pattern)]
    label: ShortText
    description: Text
    implementation: ActionImplementation
    inputs: list[ActionInput] = Field(default_factory=list)
    outputs: list[ActionInput] = Field(default_factory=list)
    requires_confirmation: bool = False
    mutates_data: bool = False
    authorization: Literal["respect_running_user_access"] = "respect_running_user_access"
    rationale: Text | None = None
    reuse_existing: ShortText | None = (
        None  # e.g. an existing Flow/invocable action API name found in the org
    )

    @model_validator(mode="after")
    def _mutations_need_confirmation(self) -> AgentAction:
        if self.mutates_data and not self.requires_confirmation:
            raise ValueError(f"action '{self.key}' mutates data and must require confirmation")
        return self


class Assumption(Strict):
    statement: Text
    area: ShortText = "metadata"


class UnresolvedQuestion(Strict):
    question: Text
    blocking: bool = False


class AgentSpec(Strict):
    schema_version: Literal["1.0"] = SCHEMA_VERSION
    agent: AgentSection
    components: list[AgentComponent] = Field(min_length=1)
    actions: list[AgentAction] = Field(default_factory=list)
    guardrails: list[Text] = Field(min_length=1)
    assumptions: list[Assumption] = Field(default_factory=list)
    unresolved_questions: list[UnresolvedQuestion] = Field(default_factory=list)

    @model_validator(mode="after")
    def _references_resolve(self) -> AgentSpec:
        keys = [a.key for a in self.actions]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate action keys")
        ckeys = [c.key for c in self.components]
        if len(ckeys) != len(set(ckeys)):
            raise ValueError("duplicate component keys")
        known = set(keys)
        for c in self.components:
            missing = [a for a in c.actions if a not in known]
            if missing:
                raise ValueError(f"component '{c.key}' references unknown actions: {missing}")
        return self

    @property
    def has_blocking_questions(self) -> bool:
        return any(q.blocking for q in self.unresolved_questions)

    def objects_used(self) -> set[str]:
        return {d.object for c in self.components for d in c.data_requirements}
