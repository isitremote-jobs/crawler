from __future__ import annotations

import re
from typing import Any

from irw.core.errors import SourceError
from irw.core.models import NormalizedJob, PostingConfidence, SourceInstance
from irw.core.timeutil import parse_datetime
from irw.sources.base import BaseAdapter, DiscoveredJob
from irw.sources.fields import infer_employment, infer_remote

_LOCALE_JOB = re.compile(r"^/(en(?:-[A-Za-z]{2})?)/(job/.+)$", re.I)
_PAGE_SIZE = 20
_MAX_PAGES = 8


def apply_url(host: str, site: str, path: str) -> str:
    host = (host or "").strip().rstrip("/")
    site = (site or "").strip().strip("/")
    path = (path or "").strip()
    if path.startswith("http://") or path.startswith("https://"):
        return path
    if path and not path.startswith("/"):
        path = f"/{path}"
    if not host:
        return path
    lowered = path.lower()
    site_l = site.lower()
    if site_l and (lowered.startswith(f"/{site_l}/") or lowered == f"/{site_l}"):
        return f"https://{host}{path}"
    locale = _LOCALE_JOB.match(path)
    if locale and site:
        return f"https://{host}/{locale.group(1)}/{site}/{locale.group(2)}"
    if path.startswith("/job/") and site:
        return f"https://{host}/{site}{path}"
    if path:
        return f"https://{host}{path}"
    if site:
        return f"https://{host}/{site}"
    return f"https://{host}"


def job_path_from_url(url: str, site: str = "") -> str:
    text = (url or "").split("?", 1)[0]
    site = (site or "").strip().strip("/")
    lowered = text.lower()
    if site:
        marker = f"/{site.lower()}/job/"
        idx = lowered.find(marker)
        if idx >= 0:
            return "/job/" + text[idx + len(marker) :]
    idx = lowered.find("/job/")
    if idx >= 0:
        return text[idx:]
    return ""


def cxs_job_url(host: str, tenant: str, site: str, path: str) -> str:
    host = (host or "").strip().rstrip("/")
    tenant = (tenant or "").strip().strip("/")
    site = (site or "").strip().strip("/")
    path = (path or "").strip()
    if path and not path.startswith("/"):
        path = f"/{path}"
    locale = _LOCALE_JOB.match(path)
    if locale:
        path = f"/{locale.group(2)}"
    if site and path.lower().startswith(f"/{site.lower()}/"):
        path = path[len(site) + 1 :]
        if path and not path.startswith("/"):
            path = f"/{path}"
    return f"https://{host}/wday/cxs/{tenant}/{site}{path}"


class WorkdayAdapter(BaseAdapter):
    name = "workday"
    complete_snapshot = False

    def board(self, instance: SourceInstance) -> str:
        return instance.params.get("tenant") or instance.company

    def _jobs_url(self, instance: SourceInstance) -> str:
        host = instance.params["host"]
        tenant = instance.params["tenant"]
        site = instance.params["site"]
        return f"https://{host}/wday/cxs/{tenant}/{site}/jobs"

    async def discover_jobs(self, instance: SourceInstance) -> list[DiscoveredJob]:
        url = self._jobs_url(instance)

        async def fetch_page(offset: int, limit: int) -> list[Any]:
            payload = await self.http.post_json(
                url,
                json={
                    "appliedFacets": instance.params.get("facets") or {},
                    "limit": limit,
                    "offset": offset,
                    "searchText": instance.params.get("search_text") or "",
                },
            )
            return payload.get("jobPostings") or []

        postings, _ = await self.paginate(
            fetch_page, limit=_PAGE_SIZE, max_pages=min(instance.max_pages, _MAX_PAGES)
        )
        jobs: list[DiscoveredJob] = []
        for raw in postings:
            path = raw.get("externalPath") or ""
            job_id = str((raw.get("bulletFields") or [None])[0] or raw.get("jobPostingId") or path)
            if not job_id:
                continue
            jobs.append(
                DiscoveredJob(
                    source_job_id=job_id,
                    url=apply_url(instance.params["host"], instance.params.get("site") or "", path),
                    title=raw.get("title") or "",
                    company=instance.company,
                    location=raw.get("locationsText") or "",
                    raw=raw,
                ).with_uid(self.name, self.board(instance))
            )
        return jobs

    async def fetch_job_details(
        self, instance: SourceInstance, job: DiscoveredJob
    ) -> NormalizedJob | None:
        posting = job.raw or {}
        host = instance.params["host"]
        tenant = self.board(instance)
        site = instance.params.get("site") or ""
        path = posting.get("externalPath") or job_path_from_url(job.url or "", site)
        location = job.location or posting.get("locationsText") or ""
        url = job.url or apply_url(host, site, path)
        title = posting.get("title") or job.title
        description = ""
        posted_at = job.posted_at
        confidence: PostingConfidence = "RELATIVE" if posted_at else "UNKNOWN"
        employment = infer_employment(posting.get("timeType") or "")
        if path:
            try:
                payload = await self.http.get_json(cxs_job_url(host, tenant, site, path))
            except SourceError:
                payload = None
            if payload is not None:
                info = payload.get("jobPostingInfo") or {}
                description = info.get("jobDescription") or ""
                location = info.get("location") or location
                title = info.get("title") or title
                posting = {**posting, **info}
                detailed = infer_employment(posting.get("timeType") or "")
                if detailed != "unknown":
                    employment = detailed
                parsed = parse_datetime(info.get("startDate") or info.get("postedOn"))
                if parsed is not None:
                    posted_at = parsed
                    confidence = "SOURCE_DATE"
        return self.build_job(
            instance,
            job.source_job_id,
            url=url,
            location=location,
            posted_at=posted_at,
            confidence=confidence,
            company=instance.company,
            title=title,
            remote_type=infer_remote(location),
            employment_type=employment,
            description=description,
            raw_data={"id": job.source_job_id},
        )
