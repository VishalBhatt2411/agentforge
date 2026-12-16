"""Importing this package registers every job handler."""

from agentforge.worker.handlers import (  # noqa: F401
    analysis,
    deployment,
    discovery,
    generation,
    spec_generation,
    testing,
    validation,
)
