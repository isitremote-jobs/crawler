from __future__ import annotations

import html
import re

_SCRIPT = re.compile(r"<(script|style)[^>]*>.*?</\1>", re.I | re.S)
_TAGS = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")


def collapse_whitespace(value: object) -> str:
    """Collapse runs of whitespace to one space and strip; None/"" → ""."""
    if not value:
        return ""
    return _SPACE.sub(" ", str(value)).strip()


def plain_text(value: str | None, limit: int = 2500) -> str:
    text = html.unescape(value or "")
    if not text:
        return ""
    text = _SCRIPT.sub(" ", text)
    text = _TAGS.sub(" ", text)
    text = collapse_whitespace(text)
    if limit and len(text) > limit:
        return text[:limit].rsplit(" ", 1)[0] or text[:limit]
    return text
