"""Requirement document text extraction. Untrusted input: bounded, no XML parser (no XXE/billion-laughs surface)."""

from __future__ import annotations

import html
import io
import re
import zipfile

from agentforge.core.errors import ValidationFailed

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_TEXT_CHARS = 200_000
_MAX_XML_BYTES = 20 * 1024 * 1024
_ALLOWED = {".txt", ".md", ".markdown", ".docx"}

# Linear-time scanning only: every pattern is anchored on a fixed tag and bounded, so a hostile document.xml (for example
# thousands of unclosed <w:t> tags) cannot cause quadratic backtracking.
_TAG = re.compile(r"</w:p>|<w:t(?: [^>]{0,300})?>|</w:t>|<w:tab\s{0,5}/>|<w:br\s{0,5}/>")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def normalize_text(text: str) -> str:
    text = _CONTROL.sub("", text.replace("\r\n", "\n").replace("\r", "\n"))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _docx_text(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            info = zf.getinfo("word/document.xml")
            if info.file_size > _MAX_XML_BYTES:
                raise ValidationFailed("The document is too large to process.", code="DOCUMENT_TOO_LARGE")
            xml = zf.read(info).decode("utf-8", errors="replace")
    except (zipfile.BadZipFile, KeyError) as exc:
        raise ValidationFailed("This is not a valid .docx file.", code="DOCUMENT_INVALID") from exc
    paragraphs: list[str] = []
    parts: list[str] = []
    text_start: int | None = None
    for m in _TAG.finditer(xml):
        tag = m.group(0)
        if tag == "</w:t>":
            if text_start is not None:
                parts.append(html.unescape(xml[text_start : m.start()]))
            text_start = None
        elif tag.startswith("<w:t>") or tag.startswith("<w:t "):
            text_start = m.end()
        elif tag.startswith("<w:tab"):
            parts.append("\t")
        elif tag.startswith("<w:br"):
            parts.append("\n")
        elif tag == "</w:p>":
            paragraphs.append("".join(parts))
            parts = []
            text_start = None
    if parts:
        paragraphs.append("".join(parts))
    out = paragraphs
    return "\n".join(out)


def extract_text(filename: str, data: bytes) -> str:
    if len(data) > MAX_UPLOAD_BYTES:
        raise ValidationFailed("The file exceeds the 5 MB limit.", code="DOCUMENT_TOO_LARGE")
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in _ALLOWED:
        raise ValidationFailed("Supported formats: .txt, .md, .docx.", code="DOCUMENT_UNSUPPORTED")
    if ext == ".docx":
        raw = _docx_text(data)
    else:
        try:
            raw = data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValidationFailed("Text files must be UTF-8.", code="DOCUMENT_ENCODING") from exc
    text = normalize_text(raw)
    if not text:
        raise ValidationFailed("The document contains no text.", code="DOCUMENT_EMPTY")
    if len(text) > MAX_TEXT_CHARS:
        raise ValidationFailed("The document text exceeds 200,000 characters.", code="DOCUMENT_TOO_LARGE")
    return text
