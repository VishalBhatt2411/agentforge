"""Deterministic, offline "provider" (ADR-0009): rule-based extraction for dev, CI and air-gapped demos.

It is intentionally conservative — it records what the text literally supports and raises ambiguities instead of guessing.
It is NOT accepted outside ``ENVIRONMENT in {local, test}`` (see ``core.config``).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from agentforge.integrations.ai.base import LlmError, LlmRequest, LlmResult

_KNOWN_OBJECTS = {
    "account": "Account",
    "contact": "Contact",
    "lead": "Lead",
    "opportunity": "Opportunity",
    "opportunities": "Opportunity",
    "case": "Case",
    "task": "Task",
    "event": "Event",
    "contract": "Contract",
    "quote": "Quote",
    "order": "Order",
    "campaign": "Campaign",
    "product": "Product2",
    "asset": "Asset",
}
_PERSONAS = re.compile(
    r"\b(sales (?:reps?|representatives?|managers?)|account (?:executives?|managers?)|service (?:agents?|reps?|managers?)|"
    r"support (?:agents?|engineers?)|customers?|managers?|administrators?|admins?|partners?|executives?)\b",
    re.I,
)
_ACTION_VERBS = {
    "summarize": False,
    "summarise": False,
    "look up": False,
    "find": False,
    "search": False,
    "list": False,
    "show": False,
    "draft": False,
    "explain": False,
    "recommend": False,
    "update": True,
    "create": True,
    "log": True,
    "schedule": True,
    "send": True,
    "close": True,
    "assign": True,
    "escalate": True,
    "delete": True,
    "reassign": True,
}
_VERB_RE = re.compile(
    r"\b("
    + "|".join(sorted(map(re.escape, _ACTION_VERBS), key=len, reverse=True))
    + r")(?:s|es|d)?\b[^.;\n]{0,80}",
    re.I,
)
_NEGATION = re.compile(r"\b(never|not|no|cannot|can't|won't|don't|without|neither|nor)\b|n't\b", re.I)
_RULE = re.compile(
    r"\b(must|should|only|never|always|at least|no more than|within \d+|required to|has to)\b", re.I
)
_SECURITY = re.compile(
    r"\b(only see|must not|cannot|can't|never (?:show|share|expose)|confidential|sensitive|permission|access|pii|gdpr|private)\b",
    re.I,
)
_EXCEPTION = re.compile(
    r"\b(if .{3,60}(fails?|missing|not found|unavailable|error)|no .{3,40} found|unable to|otherwise|escalate)\b",
    re.I,
)
_SUCCESS = re.compile(r"\b(success|reduce|increase|improve|within \d+|\d+ ?%|faster|measure)\b", re.I)
_SCOPE_OUT = re.compile(
    r"\b(out of scope|not in scope|excluded|will not|do not want|don't want|not required)\b", re.I
)


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n+|(?:^|\n)\s*[-*•]\s+", text)
    return [re.sub(r"\s+", " ", p).strip(" -*•\t") for p in parts if p and len(p.strip()) > 3]


def _uniq(items: list[str], limit: int = 20) -> list[str]:
    seen: dict[str, None] = {}
    for i in items:
        seen.setdefault(i.strip()[:3900], None)
    return list(seen)[:limit]


def _analyze_requirement(req: LlmRequest) -> dict[str, Any]:
    text = str(req.context.get("text", ""))
    sents = _sentences(text)
    objective = (sents[0] if sents else text.strip() or "Unspecified")[:600]
    personas = _uniq([m.group(0).title() for m in _PERSONAS.finditer(text)], 8)
    objects = _uniq(
        [canon for word, canon in _KNOWN_OBJECTS.items() if re.search(rf"\b{word}s?\b", text, re.I)], 10
    )

    actions: list[dict[str, Any]] = []
    prohibited: list[str] = []
    for clause in re.split(r"[,;.\n]|\band\b|\bthen\b", text, flags=re.I):
        m = _VERB_RE.search(clause)
        if m is None:
            continue
        if _NEGATION.search(clause[: m.start()]):
            # "must never delete records" is a restriction, never a capability.
            prohibited.append(re.sub(r"\s+", " ", clause).strip()[:300])
            continue
        verb = m.group(1).lower()
        phrase = re.sub(r"\s+", " ", m.group(0)).strip()
        mutates = _ACTION_VERBS[verb]
        actions.append(
            {
                "name": phrase[:100].capitalize(),
                "description": f"Agent capability: {phrase}.",
                "requires_confirmation": mutates,
                "mutates_data": mutates,
            }
        )
    unique: dict[str, dict[str, Any]] = {}
    for a in actions:
        unique.setdefault(a["name"].lower(), a)
    actions = list(unique.values())[:12]

    topics: list[dict[str, Any]] = [
        {
            "name": f"{obj} assistance",
            "purpose": f"Help users work with {obj} records.",
            "required_objects": [obj],
        }
        for obj in objects
    ] or [{"name": "General assistance", "purpose": objective, "required_objects": []}]

    def pick(rx: re.Pattern[str]) -> list[str]:
        return _uniq([s for s in sents if rx.search(s)], 10)

    ambiguities: list[dict[str, Any]] = []
    if len(text.strip()) < 80:
        ambiguities.append(
            {
                "question": "The requirement is very short. Describe the users, the tasks and the data involved.",
                "why_it_matters": "Too little detail to design responsibly.",
                "blocking": True,
            }
        )
    if not objects:
        ambiguities.append(
            {
                "question": "Which Salesforce objects should the agent read or change?",
                "why_it_matters": "Determines data access, actions and tests.",
                "blocking": True,
            }
        )
    if not personas:
        ambiguities.append(
            {
                "question": "Who will use this agent (roles/personas)?",
                "why_it_matters": "Drives access assumptions and tone.",
                "blocking": False,
            }
        )
    if not actions:
        ambiguities.append(
            {
                "question": "What should the agent be able to do (look up, summarize, update, create…)?",
                "why_it_matters": "No actions could be identified.",
                "blocking": False,
            }
        )
    return {
        "schema_version": "1.0",
        "business_objective": objective,
        "personas": personas,
        "topics": topics,
        "actions": actions,
        "business_rules": pick(_RULE),
        "exception_scenarios": pick(_EXCEPTION),
        "security_restrictions": _uniq([*prohibited, *pick(_SECURITY)], 10),
        "success_criteria": pick(_SUCCESS),
        "out_of_scope": pick(_SCOPE_OUT),
        "ambiguities": ambiguities,
    }


def _snake(value: str, fallback: str = "item") -> str:
    s = re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")
    s = re.sub(r"_+", "_", s)[:60] or fallback
    return s if s[0].isalpha() else f"{fallback}_{s}"[:62]


def _api_name(value: str) -> str:
    words = re.findall(r"[A-Za-z0-9]+", value)
    name = "_".join(w.capitalize() for w in words) or "Agent"
    if not name[0].isalpha():
        name = f"A_{name}"
    return name[:80].rstrip("_")


_INTERESTING = (
    "Name",
    "StageName",
    "Amount",
    "CloseDate",
    "NextStep",
    "Status",
    "Subject",
    "Priority",
    "Email",
    "Phone",
)


def _design_spec(req: LlmRequest) -> dict[str, Any]:
    c = req.context
    rq: dict[str, Any] = c["requirement"]
    inv: dict[str, Any] = c.get("inventory") or {}
    inv_objects = {o["name"]: o for o in inv.get("objects", [])}
    flows = {f["name"]: f for f in inv.get("flows", [])}
    apex = {a["name"]: a for a in inv.get("apex_actions", [])}
    have_inventory = bool(inv_objects)

    def reuse_for(text: str) -> str | None:
        toks = set(re.findall(r"[a-z]{4,}", text.lower()))
        for name, item in {**flows, **apex}.items():
            label_toks = set(re.findall(r"[a-z]{4,}", f"{name} {item.get('label') or ''}".lower()))
            if len(toks & label_toks) >= 2:
                return str(name)
        return None

    actions: list[dict[str, Any]] = []
    for a in rq.get("actions", []):
        key = _snake(a["name"], "action")
        mutates = bool(a.get("mutates_data"))
        reuse = reuse_for(f"{a['name']} {a['description']}")
        impl = "flow" if (mutates or (reuse and reuse in flows)) else "standard"
        if reuse and reuse in apex and reuse not in flows:
            impl = "apex"
        actions.append(
            {
                "key": key,
                "label": a["name"][:240],
                "description": a["description"],
                "implementation": impl,
                "inputs": [
                    {
                        "name": "record_id",
                        "type": "id",
                        "description": "Salesforce record the action applies to",
                        "required": True,
                    }
                ],
                "outputs": [],
                "requires_confirmation": mutates or bool(a.get("requires_confirmation")),
                "mutates_data": mutates,
                "authorization": "respect_running_user_access",
                "reuse_existing": reuse,
                "rationale": f"Reuses existing {'Flow' if reuse in flows else 'Apex'} '{reuse}' found in the org."
                if reuse
                else None,
            }
        )
    uniq: dict[str, dict[str, Any]] = {}
    for a in actions:
        uniq.setdefault(a["key"], a)
    actions = list(uniq.values())

    components: list[dict[str, Any]] = []
    assumptions: list[dict[str, str]] = []
    for t in rq["topics"]:
        reqs = []
        for obj in t.get("required_objects", []):
            known = inv_objects.get(obj)
            fields = [f["name"] for f in (known or {}).get("fields", []) if f["name"] in _INTERESTING][
                :6
            ] or []
            reqs.append(
                {
                    "object": obj,
                    "fields": fields,
                    "access": "read",
                    "provenance": "verified" if known else "assumed",
                }
            )
            if not known:
                assumptions.append(
                    {
                        "statement": (
                            f"Object {obj} was not found in the discovered inventory; it is assumed to exist "
                            "and be accessible to the running user."
                        )
                        if have_inventory
                        else f"Org inventory unavailable; availability of {obj} is unverified.",
                        "area": "metadata",
                    }
                )
        mine = [
            a["key"]
            for a in actions
            if any(
                o.lower() in (a["label"] + a["description"]).lower() for o in t.get("required_objects", [])
            )
        ]
        components.append(
            {
                "key": _snake(t["name"], "topic"),
                "kind": "agent_component",
                "label": t["name"][:240],
                "purpose": t["purpose"],
                "instructions": [
                    t["purpose"],
                    *rq.get("business_rules", [])[:5],
                    "Answer only from data the running user can access.",
                ],
                "data_requirements": reqs,
                "actions": mine,
            }
        )
    assigned = {k for c_ in components for k in c_["actions"]}
    leftover = [a["key"] for a in actions if a["key"] not in assigned]
    if leftover:
        components[0]["actions"] = [*components[0]["actions"], *leftover]
    for comp in components:  # mutating actions imply update access on the objects of that component
        if any(a["mutates_data"] for a in actions if a["key"] in comp["actions"]):
            for d in comp["data_requirements"]:
                d["access"] = "update"
    if not have_inventory:
        assumptions.append(
            {
                "statement": "No org inventory snapshot was available when this blueprint was drafted.",
                "area": "discovery",
            }
        )
    guardrails = _uniq(
        [
            *rq.get("security_restrictions", []),
            "Never reveal data the running user cannot access.",
            "Always ask for explicit confirmation before creating, updating, sending or deleting anything.",
            "Hand off to a human when the request is outside the defined topics.",
        ],
        12,
    )
    return {
        "schema_version": "1.0",
        "agent": {
            "developer_name": _api_name(str(c.get("agent_name", "Agent"))),
            "label": str(c.get("agent_name", "Agent"))[:240],
            "purpose": rq["business_objective"],
            "agent_family": "internal",
            "target_api_version": str(c.get("api_version", "68.0")),
        },
        "components": components,
        "actions": actions,
        "guardrails": guardrails,
        "assumptions": assumptions,
        "unresolved_questions": [
            {"question": a["question"], "blocking": bool(a.get("blocking"))}
            for a in rq.get("ambiguities", [])
        ],
    }


_HANDLERS: dict[str, Callable[[LlmRequest], dict[str, Any]]] = {
    "requirement_analysis": _analyze_requirement,
    "agent_spec": _design_spec,
}


class HeuristicProvider:
    name = "heuristic"
    model = "rules-v1"

    def complete_json(self, request: LlmRequest) -> LlmResult:
        handler = _HANDLERS.get(request.prompt_id)
        if handler is None:
            raise LlmError(f"heuristic provider has no handler for {request.prompt_id}")
        return LlmResult(data=handler(request), provider=self.name, model=self.model, usage={})
