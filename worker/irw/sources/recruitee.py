from __future__ import annotations

from irw.core.models import NormalizedJob, SourceInstance
from irw.core.timeutil import parse_datetime
from irw.sources.base import BaseAdapter, DiscoveredJob, posting_confidence
from irw.sources.fields import infer_employment, infer_remote


class RecruiteeAdapter(BaseAdapter):
    name = "recruitee"
    complete_snapshot = True
    board_param = "subdomain"

    async def discover_jobs(self, instance: SourceInstance) -> list[DiscoveredJob]:
        slug = self.board(instance)
        payload = await self.http.get_json(f"https://{slug}.recruitee.com/api/offers/")
        jobs: list[DiscoveredJob] = []
        for raw in payload.get("offers") or []:
            if (raw.get("status") or "published") not in ("published", "active"):
                continue
            job_id = str(raw.get("id") or raw.get("slug") or "")
            if not job_id:
                continue
            jobs.append(
                DiscoveredJob(
                    source_job_id=job_id,
                    url=raw.get("careers_url") or "",
                    title=raw.get("title") or "",
                    company=raw.get("company_name") or instance.company or slug,
                    location=raw.get("location") or raw.get("city") or "",
                    posted_at=parse_datetime(raw.get("published_at") or raw.get("created_at")),
                    raw=raw,
                ).with_uid(self.name, slug)
            )
        return jobs

    async def fetch_job_details(
        self, instance: SourceInstance, job: DiscoveredJob
    ) -> NormalizedJob | None:
        raw = job.raw or {}
        posted_value = raw.get("published_at") or raw.get("created_at")
        posted = parse_datetime(posted_value)
        return self.build_job(
            instance,
            job.source_job_id,
            url=job.url or raw.get("careers_url") or "",
            location=job.location,
            posted_at=posted,
            confidence=posting_confidence(posted_value, posted),
            company=raw.get("company_name") or instance.company or self.board(instance),
            title=job.title,
            remote_type=infer_remote(job.location, str(raw.get("remote") or "")),
            employment_type=infer_employment(raw.get("employment_type_code") or raw.get("employment_type")),
            description=raw.get("description") or raw.get("requirements") or "",
            raw_data={"id": raw.get("id")},
        )
