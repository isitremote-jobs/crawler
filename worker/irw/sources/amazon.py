from __future__ import annotations

from typing import Any

from irw.core.models import NormalizedJob, SourceInstance
from irw.core.timeutil import parse_datetime
from irw.sources.base import BaseAdapter, DiscoveredJob, posting_confidence
from irw.sources.fields import guess_country, infer_employment, infer_remote

# Fallback when the source has no ``params.cities`` (config/companies.yaml normally sets it).
DEFAULT_CITIES = ("Bangalore", "Hyderabad", "Chennai", "Pune")
_PAGE_SIZE = 100
_MAX_PAGES = 3
_BOARD = "amazon"


class AmazonAdapter(BaseAdapter):
    name = "amazon"
    complete_snapshot = False

    def board(self, instance: SourceInstance) -> str:
        return _BOARD

    async def discover_jobs(self, instance: SourceInstance) -> list[DiscoveredJob]:
        cities = instance.params.get("cities") or list(DEFAULT_CITIES)
        jobs: list[DiscoveredJob] = []
        seen: set[str] = set()
        for city in cities:

            async def fetch_page(offset: int, limit: int, city: str = city) -> list[Any]:
                payload = await self.http.get_json(
                    "https://www.amazon.jobs/en/search.json",
                    params={
                        "result_limit": limit,
                        "offset": offset,
                        "sort": "recent",
                        "city": city,
                        "country": instance.params.get("country") or "IND",
                        "base_query": instance.params.get("query") or "",
                    },
                )
                return payload.get("jobs") or []

            results, _ = await self.paginate(
                fetch_page, limit=_PAGE_SIZE, max_pages=min(instance.max_pages, _MAX_PAGES)
            )
            for raw in results:
                job_id = str(raw.get("id_icims") or raw.get("id") or raw.get("job_id") or "")
                if not job_id or job_id in seen:
                    continue
                seen.add(job_id)
                path = raw.get("job_path") or raw.get("url_next_step") or ""
                url = path if str(path).startswith("http") else f"https://www.amazon.jobs{path}"
                jobs.append(
                    DiscoveredJob(
                        source_job_id=job_id,
                        url=url,
                        title=raw.get("title") or "",
                        company="Amazon",
                        location=raw.get("normalized_location") or raw.get("city") or city,
                        posted_at=parse_datetime(raw.get("posted_date") or raw.get("posted_timestamp")),
                        raw=raw,
                    ).with_uid(self.name, _BOARD)
                )
        return jobs

    async def fetch_job_details(
        self, instance: SourceInstance, job: DiscoveredJob
    ) -> NormalizedJob | None:
        raw = job.raw or {}
        posted_value = raw.get("posted_date") or raw.get("posted_timestamp")
        posted = parse_datetime(posted_value)
        return self.build_job(
            instance,
            job.source_job_id,
            url=job.url,
            location=job.location,
            country=guess_country(job.location) or "IN",
            posted_at=posted,
            confidence=posting_confidence(posted_value, posted),
            company="Amazon",
            title=job.title,
            remote_type=infer_remote(job.location),
            employment_type=infer_employment(raw.get("job_schedule_type")),
            description=raw.get("description") or raw.get("basic_qualifications") or "",
            raw_data={"id": job.source_job_id, "posted_date": posted_value},
        )
