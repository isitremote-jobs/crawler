from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from irw.core.identity import make_job_uid
from irw.core.models import NormalizedJob, PostingConfidence, SourceInstance
from irw.core.urls import canonicalize_url
from irw.sources.fields import guess_country
from irw.sources.http import HttpClient

PageFetcher = Callable[[int, int], Awaitable[list[Any]]]


@dataclass
class DiscoveredJob:
    source_job_id: str
    url: str = ""
    title: str = ""
    company: str = ""
    location: str = ""
    posted_at: datetime | None = None
    raw: dict[str, Any] = field(default_factory=dict)
    job_uid: str = ""

    def with_uid(self, adapter: str, board: str) -> DiscoveredJob:
        self.job_uid = make_job_uid(adapter, board, self.source_job_id)
        return self


def posting_confidence(value: Any, posted_at: datetime | None) -> PostingConfidence:
    """Label a source-provided publication time by its precision.

    EXACT: the source gave a full timestamp (epoch number or a string with a
    time of day). SOURCE_DATE: the source gave only a calendar date.
    UNKNOWN: nothing parseable. Mirrors web/lib/extraction/schema.ts.
    """
    if posted_at is None:
        return "UNKNOWN"
    if isinstance(value, (int, float, datetime)):
        return "EXACT"
    text = str(value or "").strip()
    if text.isdigit() or ("T" in text and ":" in text) or (" " in text and ":" in text):
        return "EXACT"
    return "SOURCE_DATE"


def normalized_job(
    *,
    source: str,
    source_instance: str,
    board: str,
    job_id: str,
    url: str,
    location: str = "",
    country: str | None = None,
    posted_at: datetime | None = None,
    confidence: PostingConfidence | None = None,
    **fields: Any,
) -> NormalizedJob:
    """Build and finalize a NormalizedJob with the fields every adapter derives the same way.

    ``country`` defaults to ``guess_country(location)``; ``confidence`` defaults to
    SOURCE_DATE when ``posted_at`` is set, else UNKNOWN.
    """
    return NormalizedJob(
        source=source,
        source_instance=source_instance,
        source_job_id=job_id,
        job_uid=make_job_uid(source, board, job_id),
        location=location,
        country=guess_country(location) if country is None else country,
        url=url,
        canonical_url=canonicalize_url(url),
        posted_at=posted_at,
        posting_time_confidence=confidence or ("SOURCE_DATE" if posted_at else "UNKNOWN"),
        **fields,
    ).finalize()


class BaseAdapter:
    name = "base"
    complete_snapshot = True
    # instance.params key naming the board/tenant; falls back to the id suffix.
    board_param = ""

    def __init__(self, http: HttpClient) -> None:
        self.http = http

    def board(self, instance: SourceInstance) -> str:
        return (self.board_param and instance.params.get(self.board_param)) or instance.id.split(":", 1)[-1]

    def build_job(self, instance: SourceInstance, job_id: str, **fields: Any) -> NormalizedJob:
        return normalized_job(
            source=self.name,
            source_instance=instance.id,
            board=self.board(instance),
            job_id=job_id,
            **fields,
        )

    @staticmethod
    async def paginate(fetch_page: PageFetcher, *, limit: int, max_pages: int) -> tuple[list[Any], bool]:
        """Offset pagination: call ``fetch_page(offset, limit)`` until a short page.

        Returns ``(items, complete)``; ``complete`` is False when ``max_pages`` ran out first.
        """
        items: list[Any] = []
        offset = 0
        for _ in range(max_pages):
            batch = await fetch_page(offset, limit)
            items.extend(batch)
            if len(batch) < limit:
                return items, True
            offset += limit
        return items, False

    async def discover_jobs(self, instance: SourceInstance) -> list[DiscoveredJob]:
        raise NotImplementedError

    async def fetch_job_details(
        self, instance: SourceInstance, job: DiscoveredJob
    ) -> NormalizedJob | None:
        raise NotImplementedError

    async def close(self) -> None:
        return None


class DiscoveryBatch(list[DiscoveredJob]):
    """Completeness belongs to this response, not to a shared adapter instance."""

    def __init__(self, jobs: list[DiscoveredJob], *, complete: bool) -> None:
        super().__init__(jobs)
        self.complete = complete
