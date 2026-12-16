"""Regression tests for the independent security review (token claims, document parsing, CLI argument validation)."""

from __future__ import annotations

import contextlib
import io
import time
import zipfile

import pytest

from agentforge.core.errors import Unauthorized, ValidationFailed
from agentforge.core.security import _claims_from
from agentforge.integrations.salesforce import cli
from agentforge.modules.projects.documents import extract_text


def test_unverified_or_unspecified_email_is_rejected() -> None:
    base = {"sub": "u1", "email": "a@example.com"}
    for payload in (base, {**base, "email_verified": False}, {**base, "email_verified": "true"}):
        with pytest.raises(Unauthorized) as exc:
            _claims_from(payload)
        assert exc.value.code == "EMAIL_NOT_VERIFIED"
    assert _claims_from({**base, "email_verified": True}).email == "a@example.com"


def test_preferred_username_is_not_an_email_fallback() -> None:
    with pytest.raises(Unauthorized) as exc:
        _claims_from({"sub": "u1", "preferred_username": "victim@example.com", "email_verified": True})
    assert exc.value.code == "TOKEN_CLAIMS_MISSING"


def _docx_with(xml_body: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", f'<w:document xmlns:w="x"><w:body>{xml_body}</w:body></w:document>')
    return buf.getvalue()


@pytest.mark.parametrize(
    "hostile", ["<w:p>" * 20_000, "<w:t>" * 20_000, "<w:t " * 20_000, "<w:p><w:t>x" * 10_000]
)
def test_hostile_docx_is_parsed_in_linear_time(hostile: str) -> None:
    started = time.monotonic()
    with contextlib.suppress(ValidationFailed):  # "no text" is an acceptable outcome; hanging is not
        extract_text("x.docx", _docx_with(hostile))
    assert time.monotonic() - started < 3


def test_docx_text_tabs_breaks_and_entities_still_extract() -> None:
    xml = '<w:p><w:r><w:t xml:space="preserve">A &amp; B</w:t><w:tab/><w:t>C</w:t><w:br/><w:t>D</w:t></w:r></w:p><w:p><w:t>E</w:t></w:p>'
    assert extract_text("x.docx", _docx_with(xml)) == "A & B\tC\nD\nE"


@pytest.mark.parametrize(
    "fn,arg",
    [(cli.deploy_report, {"alias": "af_0123456789ab\n", "job_id": "0AfSTART0000001AAA", "wait_minutes": 5})],
)
def test_cli_arguments_reject_a_trailing_newline(fn, arg) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(cli.CliError):
        fn(**arg)
