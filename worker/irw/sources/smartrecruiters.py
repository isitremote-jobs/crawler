from __future__ import annotations

from typing import Any

from irw.core.models import NormalizedJob, SourceInstance
from irw.core.timeutil import parse_datetime
from irw.sources.base import BaseAdapter, DiscoveredJob, DiscoveryBatch, posting_confidence
from irw.sources.fields import infer_employment, infer_remote

_PAGE_SIZE = 100


class SmartRecruitersAdapter(BaseAdapter):
    name = "smartrecruiters"
    complete_snapshot = True
    board_param = "company_id"

    async def discover_jobs(self, instance: SourceInstance) -> list[DiscoveredJob]:
        company_id = self.board(instance)

        async def fetch_page(offset: int, limit: int) -> list[Any]:
            payload = await self.http.get_json(
                f"https://api.smartrecruiters.com/v1/companies/{company_id}/postings",
                params={"limit": limit, "offset": offset},
            )
            return payload.get("content") or []

        postings, complete = await self.paginate(fetch_page, limit=_PAGE_SIZE, max_pages=instance.max_pages)
        jobs: list[DiscoveredJob] = []
        for raw in postings:
            job_id = str(raw.get("id") or raw.get("uuid") or "")
            if not job_id:
                continue
            location = ""
            loc = raw.get("location") or {}
            if isinstance(loc, dict):
                location = loc.get("city") or loc.get("fullLocation") or ""
            jobs.append(
                DiscoveredJob(
                    source_job_id=job_id,
                    url=raw.get("ref") or raw.get("applyUrl") or "",
                    title=raw.get("name") or raw.get("title") or "",
                    company=instance.company or company_id,
                    location=location,
                    posted_at=parse_datetime(raw.get("releasedDate")),
                    raw=raw,
                ).with_uid(self.name, company_id)
            )
        return DiscoveryBatch(jobs, complete=complete)

    async def fetch_job_details(
        self, instance: SourceInstance, job: DiscoveredJob
    ) -> NormalizedJob | None:
        raw = job.raw or {}
        loc = raw.get("location") or {}
        location = job.location
        if isinstance(loc, dict):
            location = loc.get("fullLocation") or loc.get("city") or location
        sections = ((raw.get("jobAd") or {}).get("sections") or {})
        description = "\n".join(
            section.get("text", "") for section in sections.values() if isinstance(section, dict)
        )
        posted_value = raw.get("releasedDate") or raw.get("createdOn")
        posted = parse_datetime(posted_value)
        return self.build_job(
            instance,
            job.source_job_id,
            url=raw.get("applyUrl") or job.url,
            location=location,
            posted_at=posted,
            confidence=posting_confidence(posted_value, posted),
            company=instance.company or raw.get("company", {}).get("name") or self.board(instance),
            title=raw.get("name") or job.title,
            remote_type=infer_remote(location),
            employment_type=infer_employment((raw.get("typeOfEmployment") or {}).get("label")),
            description=description,
            raw_data={"id": raw.get("id")},
        )
