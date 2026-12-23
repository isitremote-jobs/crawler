from __future__ import annotations

from typing import Any

from irw.core.models import NormalizedJob, SourceInstance
from irw.core.timeutil import parse_datetime
from irw.sources.base import BaseAdapter, DiscoveredJob, posting_confidence
from irw.sources.fields import guess_country, infer_employment, infer_remote

_DEFAULT_SITE = "CX_1001"
_DEFAULT_PAGE_SIZE = 25
_MAX_PAGES = 12


class OracleAdapter(BaseAdapter):
    """Oracle Cloud HCM Candidate Experience recruitingCE JSON (public, no login)."""

    name = "oracle"
    complete_snapshot = False

    def board(self, instance: SourceInstance) -> str:
        return instance.params.get("site") or _DEFAULT_SITE

    def _jobs_url(self, instance: SourceInstance) -> str:
        host = instance.params["host"]
        return f"https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitions"

    def _apply_url(self, instance: SourceInstance, job_id: str) -> str:
        host = instance.params["host"]
        site = self.board(instance)
        locale = instance.params.get("locale") or "en"
        return f"https://{host}/hcmUI/CandidateExperience/{locale}/sites/{site}/job/{job_id}"

    async def discover_jobs(self, instance: SourceInstance) -> list[DiscoveredJob]:
        site = self.board(instance)
        keyword = instance.params.get("keyword") or instance.params.get("search_text") or ""

        async def fetch_page(offset: int, limit: int) -> list[Any]:
            finder = f"findReqs;siteNumber={site},limit={limit},offset={offset}"
            if keyword:
                finder += f",keyword={keyword}"
            payload = await self.http.get_json(
                self._jobs_url(instance),
                params={
                    "onlyData": "true",
                    "expand": "requisitionList.secondaryLocations",
                    "finder": finder,
                },
                headers={"REST-Framework-Version": "2"},
            )
            items = payload.get("items") or []
            return (items[0].get("requisitionList") or []) if items else []

        requisitions, _ = await self.paginate(
            fetch_page,
            limit=int(instance.params.get("limit") or _DEFAULT_PAGE_SIZE),
            max_pages=min(instance.max_pages, _MAX_PAGES),
        )
        jobs: list[DiscoveredJob] = []
        for raw in requisitions:
            job_id = str(raw.get("Id") or "")
            if not job_id:
                continue
            jobs.append(
                DiscoveredJob(
                    source_job_id=job_id,
                    url=self._apply_url(instance, job_id),
                    title=raw.get("Title") or "",
                    company=instance.company,
                    location=raw.get("PrimaryLocation") or "",
                    posted_at=parse_datetime(raw.get("PostedDate")),
                    raw=raw,
                ).with_uid(self.name, site)
            )
        return jobs

    async def fetch_job_details(
        self, instance: SourceInstance, job: DiscoveredJob
    ) -> NormalizedJob | None:
        raw = job.raw or {}
        posted = parse_datetime(raw.get("PostedDate"))
        location = job.location or raw.get("PrimaryLocation") or ""
        description = (
            raw.get("ShortDescriptionStr")
            or raw.get("ExternalResponsibilitiesStr")
            or raw.get("ExternalQualificationsStr")
            or ""
        )
        return self.build_job(
            instance,
            job.source_job_id,
            url=job.url or self._apply_url(instance, job.source_job_id),
            location=location,
            country=raw.get("PrimaryLocationCountry") or guess_country(location),
            posted_at=posted,
            confidence=posting_confidence(raw.get("PostedDate"), posted),
            company=instance.company,
            title=raw.get("Title") or job.title,
            remote_type=infer_remote(location, str(raw.get("WorkplaceType") or "")),
            employment_type=infer_employment(raw.get("WorkerType") or raw.get("JobType")),
            description=description,
            raw_data={"id": job.source_job_id},
        )
