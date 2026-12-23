from __future__ import annotations

from irw.core.models import NormalizedJob, SourceInstance
from irw.core.timeutil import parse_datetime
from irw.sources.base import BaseAdapter, DiscoveredJob, posting_confidence
from irw.sources.fields import infer_employment, infer_remote

_BOARD = "remotive"
_JOBS_PER_PAGE = 50


class RemotiveAdapter(BaseAdapter):
    name = "remotive"
    complete_snapshot = False

    def board(self, instance: SourceInstance) -> str:
        return _BOARD

    async def discover_jobs(self, instance: SourceInstance) -> list[DiscoveredJob]:
        payload = await self.http.get_json("https://remotive.com/api/remote-jobs")
        jobs: list[DiscoveredJob] = []
        for raw in payload.get("jobs") or []:
            job_id = str(raw.get("id") or "")
            if not job_id:
                continue
            jobs.append(
                DiscoveredJob(
                    source_job_id=job_id,
                    url=raw.get("url") or "",
                    title=raw.get("title") or "",
                    company=raw.get("company_name") or "",
                    location=raw.get("candidate_required_location") or "Remote",
                    posted_at=parse_datetime(raw.get("publication_date")),
                    raw=raw,
                ).with_uid(self.name, _BOARD)
            )
        return jobs[: _JOBS_PER_PAGE * max(instance.max_pages, 1)]

    async def fetch_job_details(
        self, instance: SourceInstance, job: DiscoveredJob
    ) -> NormalizedJob | None:
        raw = job.raw or {}
        posted = parse_datetime(raw.get("publication_date"))
        return self.build_job(
            instance,
            job.source_job_id,
            url=job.url,
            location=job.location or "Remote",
            # Remotive's candidate location is an eligibility region, not an office.
            country="",
            posted_at=posted,
            confidence=posting_confidence(raw.get("publication_date"), posted),
            company=job.company,
            title=job.title,
            remote_type=infer_remote(job.location, "remote"),
            employment_type=infer_employment(raw.get("job_type")),
            description=raw.get("description") or "",
            raw_data={"id": raw.get("id")},
        )
