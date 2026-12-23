from __future__ import annotations

from irw.core.models import NormalizedJob, SourceInstance
from irw.core.timeutil import parse_datetime
from irw.sources.base import BaseAdapter, DiscoveredJob, posting_confidence
from irw.sources.fields import infer_employment, infer_remote


class AshbyAdapter(BaseAdapter):
    name = "ashby"
    complete_snapshot = True
    board_param = "board_name"

    async def discover_jobs(self, instance: SourceInstance) -> list[DiscoveredJob]:
        board = self.board(instance)
        payload = await self.http.get_json(
            f"https://api.ashbyhq.com/posting-api/job-board/{board}"
        )
        jobs: list[DiscoveredJob] = []
        for raw in payload.get("jobs") or []:
            if raw.get("isListed") is False:
                continue
            job_id = str(raw.get("id") or raw.get("jobId") or raw.get("jobUrl") or "")
            if not job_id:
                continue
            url = raw.get("jobUrl") or raw.get("applyUrl") or ""
            jobs.append(
                DiscoveredJob(
                    source_job_id=job_id,
                    url=url,
                    title=raw.get("title") or "",
                    company=instance.company or board,
                    location=raw.get("location") or "",
                    posted_at=parse_datetime(raw.get("publishedAt") or raw.get("publishedDate")),
                    raw=raw,
                ).with_uid(self.name, board)
            )
        return jobs

    async def fetch_job_details(
        self, instance: SourceInstance, job: DiscoveredJob
    ) -> NormalizedJob | None:
        raw = job.raw or {}
        location = job.location or raw.get("location") or ""
        posted_value = raw.get("publishedAt") or raw.get("publishedDate")
        posted = parse_datetime(posted_value)
        return self.build_job(
            instance,
            job.source_job_id,
            url=job.url or raw.get("jobUrl") or "",
            location=location,
            posted_at=posted,
            confidence=posting_confidence(posted_value, posted),
            company=instance.company or self.board(instance),
            title=job.title,
            remote_type=infer_remote(location, str(raw.get("workplaceType") or "")),
            employment_type=infer_employment(raw.get("employmentType")),
            description=raw.get("descriptionPlain") or raw.get("descriptionHtml") or "",
            raw_data={"id": raw.get("id")},
        )
