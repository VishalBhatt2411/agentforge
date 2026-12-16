"""Input hygiene for untrusted text sent to a model, and detection of obvious injection attempts."""

from __future__ import annotations

import re

MAX_DOCUMENT_CHARS = 60_000

_INJECTION = re.compile(
    r"(ignore (all |any )?(the )?(previous|prior|above) (instructions|rules)|disregard (the )?(system|previous)|"
    r"you are now|act as (an? )?(admin|system|developer)|reveal (your|the) (system )?prompt|"
    r"</?(untrusted_document|untrusted_metadata)>|BEGIN (SYSTEM|ADMIN) (PROMPT|MESSAGE))",
    re.IGNORECASE,
)
_TAGS = re.compile(r"</?\s*untrusted_(document|metadata)\s*>", re.IGNORECASE)
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def sanitize(text: str) -> str:
    """Strip control characters and any attempt to forge our delimiter tags."""
    return _TAGS.sub("[tag removed]", _CONTROL.sub("", text))


def wrap_document(text: str, *, tag: str = "untrusted_document") -> tuple[str, bool]:
    """Return ``(wrapped_text, truncated)``. Truncation is explicit so the analysis can flag it."""
    clean = sanitize(text)
    truncated = len(clean) > MAX_DOCUMENT_CHARS
    return f"<{tag}>\n{clean[:MAX_DOCUMENT_CHARS]}\n</{tag}>", truncated


def injection_signals(text: str) -> list[str]:
    """Phrases that look like instructions aimed at a model. Reported to the human reviewer; never acted upon."""
    return sorted({m.group(0).lower() for m in _INJECTION.finditer(text)})[:10]
