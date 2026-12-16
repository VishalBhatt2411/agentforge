"""design.analyze_requirement — Stage 1 (FR-011…FR-014). The model proposes; the schema validates; a human reviews."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select

from agentforge.core.config import get_settings
from agentforge.db.models import AiCall, Project, Requirement
from agentforge.domain.enums import JobType, ProjectStatus
from agentforge.domain.spec import RequirementDoc
from agentforge.integrations.ai import get_provider
from agentforge.integrations.ai.base import LlmError, LlmInvalidOutput
from agentforge.integrations.ai.guard import injection_signals, wrap_document
from agentforge.integrations.ai.prompts import REQUIREMENT_ANALYSIS
from agentforge.integrations.ai.structured import structured_call
from agentforge.modules.audit import service as audit
from agentforge.modules.projects.service import advance_project
from agentforge.worker.runner import JobContext, PermanentJobError, RetryableJobError, register


@register(JobType.ANALYZE_REQUIREMENT)
def run_analysis(ctx: JobContext) -> dict[str, Any]:
    req_id = uuid.UUID(ctx.payload["requirement_id"])
    with ctx.scoped() as ts:
        req = ts.session.execute(select(Requirement).where(Requirement.id == req_id)).scalar_one_or_none()
        if req is None:
            raise PermanentJobError("Requirement not found.", code="REQUIREMENT_NOT_FOUND")
        content = req.content
    ctx.event("Analysis started", data={"requirement_id": str(req_id)})

    wrapped, truncated = wrap_document(content)
    signals = injection_signals(content)
    provider = get_provider()
    try:
        outcome = structured_call(
            provider,
            prompt_id=REQUIREMENT_ANALYSIS.id,
            system=REQUIREMENT_ANALYSIS.system,
            user=f"Analyze this requirement document.\n\n{wrapped}",
            model_cls=RequirementDoc,
            context={"text": content},
            max_repair_retries=get_settings().llm_max_repair_retries,
        )
    except LlmInvalidOutput as exc:
        _record_call(
            ctx, provider.name, provider.model, status="invalid_output", error=str(exc), attempts=exc.attempts
        )
        raise PermanentJobError(
            "The AI output could not be validated; try again or edit the requirement.",
            code="AI_INVALID_OUTPUT",
        ) from exc
    except LlmError as exc:
        _record_call(ctx, provider.name, provider.model, status="error", error=str(exc), attempts=1)
        raise RetryableJobError(str(exc)) from exc

    warnings = []
    if truncated:
        warnings.append(
            "The document exceeded the analysis size limit and was truncated; later content was not analysed."
        )
    if signals:
        warnings.append(
            "The document contains text that looks like instructions to an AI system. It was treated as data only."
        )
    doc = outcome.value
    with ctx.scoped() as ts:
        req = ts.session.execute(select(Requirement).where(Requirement.id == req_id)).scalar_one()
        req.analysis = {
            "document": doc.model_dump(mode="json"),
            "provider": outcome.result.provider,
            "model": outcome.result.model,
            "prompt": f"{REQUIREMENT_ANALYSIS.id}@{REQUIREMENT_ANALYSIS.version}",
            "warnings": warnings,
            "injection_signals": signals,
            "edited": False,
        }
        req.status = "analyzed"
        project = ts.session.execute(select(Project).where(Project.id == req.project_id)).scalar_one()
        if project.status == ProjectStatus.DRAFT.value:
            advance_project(project, ProjectStatus.IN_DESIGN)
        ts.session.add(
            AiCall(
                organization_id=ctx.org_id,
                job_id=ctx.job_id,
                stage="requirement_analysis",
                provider=outcome.result.provider,
                model=outcome.result.model,
                prompt_id=REQUIREMENT_ANALYSIS.id,
                prompt_version=REQUIREMENT_ANALYSIS.version,
                input_sha256=outcome.input_sha256,
                output_sha256=outcome.output_sha256,
                attempts=outcome.attempts,
                usage=outcome.result.usage,
                status="ok",
            )
        )
        audit.record(
            ts.session,
            org_id=ctx.org_id,
            actor_id=ctx.user_id,
            event_type="requirement.analyzed",
            target_type="requirement",
            target_id=req_id,
            payload={
                "provider": outcome.result.provider,
                "model": outcome.result.model,
                "attempts": outcome.attempts,
                "blocking_ambiguity": doc.has_blocking_ambiguity,
                "injection_signals": len(signals),
            },
        )
    ctx.event("Analysis finished", data={"blocking_ambiguity": doc.has_blocking_ambiguity})
    return {
        "requirement_id": str(req_id),
        "blocking_ambiguity": doc.has_blocking_ambiguity,
        "warnings": warnings,
    }


def _record_call(
    ctx: JobContext, provider: str, model: str, *, status: str, error: str, attempts: int
) -> None:
    with ctx.scoped() as ts:
        ts.session.add(
            AiCall(
                organization_id=ctx.org_id,
                job_id=ctx.job_id,
                stage="requirement_analysis",
                provider=provider,
                model=model,
                prompt_id=REQUIREMENT_ANALYSIS.id,
                prompt_version=REQUIREMENT_ANALYSIS.version,
                input_sha256="0" * 64,
                attempts=attempts,
                usage={},
                status=status,
                error=error[:2000],
            )
        )
