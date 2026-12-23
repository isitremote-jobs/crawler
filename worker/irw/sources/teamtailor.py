from __future__ import annotations

from irw.core.models import NormalizedJob, SourceInstance
from irw.core.timeutil import parse_datetime
from irw.sources.base import BaseAdapter, DiscoveredJob, posting_confidence
from irw.sources.fields import infer_remote


class TeamtailorAdapter(BaseAdapter):
    name = "teamtailor"
    complete_snapshot = True

    def board(self, instance: SourceInstance) -> str:
        return instance.params.get("subdomain") or instance.company

    async def discover_jobs(self, instance: SourceInstance) -> list[DiscoveredJob]:
        base = instance.params.get("base_url") or f"https://{instance.params.get('subdomain')}.teamtailor.com"
        payload = await self.http.get_json(f"{base.rstrip('/')}/jobs.json")
        jobs: list[DiscoveredJob] = []
        board = self.board(instance)
        for raw in payload.get("items") or []:
            job_id = str(raw.get("id") or raw.get("url") or "")
            if not job_id:
                continue
            jobs.append(
                DiscoveredJob(
                    source_job_id=job_id,
                    url=raw.get("url") or "",
                    title=raw.get("title") or "",
                    company=instance.company,
                    location="",
                    posted_at=parse_datetime(raw.get("date_published")),
                    raw={"item": raw},
                ).with_uid(self.name, board)
            )
        return jobs

    async def fetch_job_details(
        self, instance: SourceInstance, job: DiscoveredJob
    ) -> NormalizedJob | None:
        raw = (job.raw or {}).get("item") or job.raw or {}
        posted = parse_datetime(raw.get("date_published"))
        return self.build_job(
            instance,
            job.source_job_id,
            url=job.url,
            location=job.location,
            posted_at=posted,
            confidence=posting_confidence(raw.get("date_published"), posted),
            company=instance.company,
            title=job.title,
            remote_type=infer_remote(job.location),
            description=raw.get("content_html") or raw.get("content_text") or "",
        )
