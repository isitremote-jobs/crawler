from __future__ import annotations

from typing import Any

from irw.core.models import NormalizedJob, SourceInstance
from irw.core.timeutil import parse_datetime
from irw.sources.base import BaseAdapter, DiscoveredJob, normalized_job
from irw.sources.fields import infer_employment, infer_remote


def parse_greenhouse_jobs(
    payload: dict[str, Any],
    board: str,
    company_name: str = "",
) -> list[NormalizedJob]:
    jobs: list[NormalizedJob] = []
    for raw in payload.get("jobs") or []:
        job_id = str(raw.get("id") or "")
        if not job_id:
            continue
        url = raw.get("absolute_url") or f"https://boards.greenhouse.io/{board}/jobs/{job_id}"
        location = ""
        if isinstance(raw.get("location"), dict):
            location = raw["location"].get("name") or ""
        elif raw.get("location"):
            location = str(raw["location"])
        title = raw.get("title") or ""
        # updated_at is a last-modified time, not the publication time: keep SOURCE_DATE.
        jobs.append(
            normalized_job(
                source="greenhouse",
                source_instance=f"greenhouse:{board}",
                board=board,
                job_id=job_id,
                url=url,
                location=location,
                posted_at=parse_datetime(raw.get("updated_at") or raw.get("created_at")),
                company=company_name or board,
                title=title,
                remote_type=infer_remote(location, title),
                employment_type=infer_employment(raw.get("title")),
                description=(raw.get("content") or "").replace("<p>", " ").replace("</p>", " "),
                raw_data={"id": raw.get("id"), "updated_at": raw.get("updated_at")},
            )
        )
    return jobs


class GreenhouseAdapter(BaseAdapter):
    name = "greenhouse"
    complete_snapshot = True
    board_param = "board_token"

    async def discover_jobs(self, instance: SourceInstance) -> list[DiscoveredJob]:
        token = self.board(instance)
        payload = await self.http.get_json(
            f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs", params={"content": "true"}
        )
        jobs: list[DiscoveredJob] = []
        for raw in payload.get("jobs") or []:
            job_id = str(raw.get("id") or "")
            if not job_id:
                continue
            url = raw.get("absolute_url") or f"https://boards.greenhouse.io/{token}/jobs/{job_id}"
            location = ""
            if isinstance(raw.get("location"), dict):
                location = raw["location"].get("name") or ""
            jobs.append(
                DiscoveredJob(
                    source_job_id=job_id,
                    url=url,
                    title=raw.get("title") or "",
                    company=instance.company or token,
                    location=location,
                    posted_at=parse_datetime(raw.get("updated_at")),
                    raw=raw,
                ).with_uid(self.name, token)
            )
        return jobs

    async def fetch_job_details(
        self, instance: SourceInstance, job: DiscoveredJob
    ) -> NormalizedJob | None:
        raw = job.raw or {"id": job.source_job_id, "title": job.title, "absolute_url": job.url}
        parsed = parse_greenhouse_jobs({"jobs": [raw]}, self.board(instance), instance.company)
        return parsed[0] if parsed else None
