from __future__ import annotations

from irw.core.models import NormalizedJob, SourceInstance
from irw.core.timeutil import parse_datetime
from irw.sources.base import BaseAdapter, DiscoveredJob, posting_confidence
from irw.sources.fields import infer_employment, infer_remote


class WorkableAdapter(BaseAdapter):
    name = "workable"
    complete_snapshot = True
    board_param = "account"

    async def discover_jobs(self, instance: SourceInstance) -> list[DiscoveredJob]:
        slug = self.board(instance)
        payload = await self.http.get_json(
            f"https://apply.workable.com/api/v1/widget/accounts/{slug}",
            params={"details": "true"},
        )
        jobs: list[DiscoveredJob] = []
        for raw in payload.get("jobs") or []:
            job_id = str(raw.get("shortcode") or raw.get("id") or "")
            if not job_id:
                continue
            location = raw.get("city") or raw.get("country") or ""
            loc_list = raw.get("locations") or []
            if loc_list and isinstance(loc_list[0], dict):
                location = loc_list[0].get("city") or loc_list[0].get("country") or location
            url = raw.get("application_url") or f"https://apply.workable.com/j/{job_id}"
            jobs.append(
                DiscoveredJob(
                    source_job_id=job_id,
                    url=url,
                    title=raw.get("title") or "",
                    company=payload.get("name") or instance.company or slug,
                    location=location,
                    posted_at=parse_datetime(raw.get("published_on") or raw.get("created_at")),
                    raw=raw,
                ).with_uid(self.name, slug)
            )
        return jobs

    async def fetch_job_details(
        self, instance: SourceInstance, job: DiscoveredJob
    ) -> NormalizedJob | None:
        raw = job.raw or {}
        posted_value = raw.get("published_on") or raw.get("created_at")
        posted = parse_datetime(posted_value)
        return self.build_job(
            instance,
            job.source_job_id,
            url=job.url,
            location=job.location,
            posted_at=posted,
            confidence=posting_confidence(posted_value, posted),
            company=instance.company or self.board(instance),
            title=job.title,
            remote_type=infer_remote(job.location, str(raw.get("telecommuting") or "")),
            employment_type=infer_employment(raw.get("employment_type")),
            description=raw.get("description") or "",
        )
