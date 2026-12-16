"""Domain error hierarchy → standard error body ``{"error": {code, message, details, request_id}}``."""

from __future__ import annotations

from typing import Any


class AgentForgeError(Exception):
    status_code = 400
    code = "BAD_REQUEST"

    def __init__(
        self, message: str, *, code: str | None = None, details: dict[str, Any] | None = None
    ) -> None:
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        self.details = details or {}


class Unauthorized(AgentForgeError):
    status_code = 401
    code = "UNAUTHORIZED"


class Forbidden(AgentForgeError):
    status_code = 403
    code = "FORBIDDEN"


class NotFound(AgentForgeError):
    status_code = 404
    code = "NOT_FOUND"


class Conflict(AgentForgeError):
    status_code = 409
    code = "CONFLICT"


class ValidationFailed(AgentForgeError):
    status_code = 422
    code = "VALIDATION_FAILED"


class PreconditionFailed(AgentForgeError):
    """A business precondition is not met (state machine, gates, safeguards)."""

    status_code = 409
    code = "PRECONDITION_FAILED"


class UpstreamError(AgentForgeError):
    status_code = 502
    code = "UPSTREAM_ERROR"


class RateLimited(AgentForgeError):
    status_code = 429
    code = "RATE_LIMITED"


class GateViolation(PreconditionFailed):
    """One or more safeguards (ADR-0002/0008) refuse the operation. ``details['violations']`` lists them."""

    code = "GATE_VIOLATION"

    def __init__(self, message: str, violations: list[tuple[str, str]]) -> None:
        super().__init__(
            message,
            details={"violations": [{"code": c, "message": m} for c, m in violations]},
        )
        self.violations = violations
