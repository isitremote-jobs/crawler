from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, get_args

from pydantic import BaseModel, Field, PrivateAttr

from irw.core.identity import fingerprint, make_job_uid
from irw.core.normalize import apply_location
from irw.core.urls import canonicalize_url

PostingConfidence = Literal["EXACT", "SOURCE_DATE", "RELATIVE", "INFERRED", "UNKNOWN"]
JobStatus = Literal["ACTIVE", "REMOVED", "EXPIRED", "UNKNOWN"]
RemoteType = Literal["remote", "hybrid", "office", "unknown"]
EmploymentType = Literal["full_time", "internship", "contract", "part_time", "unknown"]

REMOTE_TYPES: tuple[str, ...] = get_args(RemoteType)
EMPLOYMENT_TYPES: tuple[str, ...] = get_args(EmploymentType)

# Rule-derived job facts, copied verbatim between NormalizedJob, JobRow and payloads.
FACT_FIELDS: tuple[str, ...] = (
    "career_level",
    "experience_min_years",
    "experience_max_years",
    "role_type",
    "early_career",
    "internship",
    "new_grad",
    "graduate_role",
    "confidence",
)

# Flags finalize() owns inside ``suspicious``; anything else in the list is preserved.
_FINALIZE_FLAGS = ("missing_title", "missing_company", "missing_url")

# Fields that finalize() neither reads nor writes. A change to one of these does not
# invalidate a previous finalize(), so the regex-heavy work is not repeated.
_FINALIZE_IGNORED = frozenset(
    {
        "posted_at",
        "posting_time_confidence",
        "first_seen_at",
        "last_seen_at",
        "updated_at",
        "status",
        "match_score",
        "application_status",
        "applied_at",
        "follow_up_due_at",
        "follow_up_status",
        "company_id",
        "portal",
        "discovery_source",
        "raw_data",
        "suspicious",
    }
)


def copy_fields(source: Any, target: Any, fields: tuple[str, ...] = FACT_FIELDS) -> None:
    """Copy ``fields`` from ``source`` to ``target`` (objects or ORM rows), missing → None."""
    for name in fields:
        setattr(target, name, getattr(source, name, None))


class NormalizedJob(BaseModel):
    source: str
    source_instance: str
    source_job_id: str
    job_uid: str = ""
    company: str = ""
    title: str = ""
    location: str = ""
    normalized_location: str = ""
    city: str = ""
    region: str = ""
    country: str = ""
    remote_type: RemoteType = "unknown"
    employment_type: EmploymentType = "unknown"
    description: str = ""
    url: str = ""
    canonical_url: str = ""
    posted_at: datetime | None = None
    posting_time_confidence: PostingConfidence = "UNKNOWN"
    first_seen_at: datetime | None = None
    last_seen_at: datetime | None = None
    updated_at: datetime | None = None
    status: JobStatus = "ACTIVE"
    fingerprint: str = ""
    match_score: int = 0
    application_status: str = "FOUND"
    applied_at: datetime | None = None
    follow_up_due_at: datetime | None = None
    follow_up_status: str = ""
    canonical_job_id: str = ""
    company_id: str = ""
    portal: str = ""
    discovery_source: str = ""
    career_level: str | None = None
    experience_min_years: int | None = None
    experience_max_years: int | None = None
    role_type: str | None = None
    early_career: bool | None = None
    internship: bool | None = None
    new_grad: bool | None = None
    graduate_role: bool | None = None
    confidence: str | None = None
    metadata_fingerprint: str = ""
    raw_data: dict[str, Any] = Field(default_factory=dict)
    suspicious: list[str] = Field(default_factory=list)

    _finalized_state: tuple[Any, ...] | None = PrivateAttr(default=None)

    def _finalize_state(self) -> tuple[Any, ...]:
        return tuple(
            getattr(self, name) for name in type(self).model_fields if name not in _FINALIZE_IGNORED
        )

    def finalize(self) -> NormalizedJob:
        """Derive uid, canonical URL, location, facts and fingerprint.

        Idempotent: calling it again without changing any input field is a no-op.
        """
        if self._finalized_state is not None and self._finalized_state == self._finalize_state():
            return self
        if not self.job_uid:
            board = self.source_instance.split(":", 1)[-1]
            self.job_uid = make_job_uid(self.source, board, self.source_job_id)
        if self.url and not self.canonical_url:
            self.canonical_url = canonicalize_url(self.url)
        apply_location(self)
        from irw.core.job_facts import apply_job_facts

        apply_job_facts(self)
        if not self.canonical_job_id:
            self.canonical_job_id = self.job_uid
        self.fingerprint = fingerprint(
            self.title,
            self.company,
            self.location,
            self.canonical_url,
            description=self.description,
            employment_type=self.employment_type,
        )
        missing = {"missing_title": not self.title, "missing_company": not self.company, "missing_url": not self.url}
        self.suspicious = [item for item in self.suspicious if item not in _FINALIZE_FLAGS] + [
            flag for flag in _FINALIZE_FLAGS if missing[flag]
        ]
        self._finalized_state = self._finalize_state()
        return self


class UserProfile(BaseModel):
    keywords: list[str] = Field(default_factory=list)
    locations: list[str] = Field(default_factory=list)
    employment_types: list[str] = Field(default_factory=lambda: ["full_time", "internship"])
    experience_min_years: int = 0
    experience_max_years: int = 3
    experience_slack_years: int = 2
    preferred_companies: list[str] = Field(default_factory=list)
    excluded_title_words: list[str] = Field(default_factory=list)
    min_score: int = 50
    early_career_only: bool = True
    weights: dict[str, int] = Field(
        default_factory=lambda: {
            "title": 35,
            "skills": 20,
            "company": 20,
            "location": 15,
            "experience": 10,
        }
    )


class SourceInstance(BaseModel):
    id: str
    name: str
    adapter: str
    enabled: bool = True
    priority: int = 2
    interval_minutes: int = 30
    min_interval_minutes: int = 10
    max_pages: int = 5
    company: str = ""
    careers_url: str = ""
    params: dict[str, Any] = Field(default_factory=dict)
    notes: str = ""
    mode: str = "live"
