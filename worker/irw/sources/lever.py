from __future__ import annotations

from typing import Any

from irw.core.errors import ErrorType, SourceError
from irw.core.models import NormalizedJob, SourceInstance
from irw.core.timeutil import parse_datetime
from irw.sources.base import BaseAdapter, DiscoveredJob, DiscoveryBatch, posting_confidence
from irw.sources.fields import infer_employment, infer_remote

_PAGE_SIZE = 100


class LeverAdapter(BaseAdapter):
    name = "lever"
    complete_snapshot = True
    board_param = "site_slug"

    def _urls(self, slug: str) -> list[str]:
        return [
            f"https://api.lever.co/v0/postings/{slug}",
            f"https://api.eu.lever.co/v0/postings/{slug}",
        ]

    async def discover_jobs(self, instance: SourceInstance) -> list[DiscoveredJob]:
        slug = self.board(instance)
        urls = self._urls(slug)
        url = urls[0]

        async def fetch_page(offset: int, limit: int) -> list[Any]:
            nonlocal url
            params = {"mode": "json", "limit": limit, "skip": offset}
            try:
                batch = await self.http.get_json(url, params=params)
            except SourceError as exc:
                # Unknown on the global host: the board may live in the EU region.
                if offset == 0 and exc.http_status == 404:
                    url = urls[1]
                    batch = await self.http.get_json(url, params=params)
                else:
                    raise
            if not isinstance(batch, list):
                raise SourceError(ErrorType.PARSER, "Lever response must be a list")
            return batch

        payload, complete = await self.paginate(
            fetch_page, limit=_PAGE_SIZE, max_pages=max(1, instance.max_pages)
        )
        jobs: list[DiscoveredJob] = []
        for raw in payload:
            job_id = str(raw.get("id") or "")
            if not job_id:
                continue
            categories = raw.get("categories") or {}
            location = categories.get("location") or raw.get("country") or ""
            jobs.append(
                DiscoveredJob(
                    source_job_id=job_id,
                    url=raw.get("hostedUrl") or raw.get("applyUrl") or "",
                    title=raw.get("text") or raw.get("title") or "",
                    company=instance.company or slug,
                    location=location,
                    posted_at=parse_datetime(raw.get("createdAt")),
                    raw=raw,
                ).with_uid(self.name, slug)
            )
        return DiscoveryBatch(jobs, complete=complete)

    async def fetch_job_details(
        self, instance: SourceInstance, job: DiscoveredJob
    ) -> NormalizedJob | None:
        raw = job.raw or {}
        categories = raw.get("categories") or {}
        location = job.location or categories.get("location") or ""
        description = "\n".join(filter(None, [
            raw.get("descriptionPlain") or raw.get("description") or "",
            *[section.get("content", "") for section in raw.get("lists", [])],
            raw.get("additionalPlain") or raw.get("additional") or "",
        ]))
        posted_value = raw.get("createdAt") or raw.get("created_at")
        posted = parse_datetime(posted_value)
        return self.build_job(
            instance,
            job.source_job_id,
            url=job.url or raw.get("hostedUrl") or "",
            location=location,
            posted_at=posted,
            confidence=posting_confidence(posted_value, posted),
            company=instance.company or self.board(instance),
            title=job.title,
            remote_type=infer_remote(location, str(raw.get("workplaceType") or "")),
            employment_type=infer_employment(categories.get("commitment")),
            description=description,
            raw_data={"id": raw.get("id")},
        )
