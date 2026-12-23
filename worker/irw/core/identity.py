from __future__ import annotations

import hashlib

from irw.core.plaintext import collapse_whitespace, plain_text


def make_job_uid(adapter: str, board: str, source_job_id: str) -> str:
    return f"{adapter}:{board}:{source_job_id}"


def normalize_text(value: str | None) -> str:
    return collapse_whitespace(value).lower()


def fingerprint(
    title: str | None,
    company: str | None,
    location: str | None,
    canonical_url: str | None,
    description: str | None = None,
    employment_type: str | None = None,
) -> str:
    payload = "|".join(
        [
            normalize_text(title),
            normalize_text(company),
            normalize_text(location),
            (canonical_url or "").strip().lower(),
            normalize_text(employment_type),
            normalize_text(plain_text(description, limit=4000)),
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
