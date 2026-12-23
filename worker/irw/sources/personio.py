from __future__ import annotations

import xml.etree.ElementTree as ET

from irw.core.models import NormalizedJob, SourceInstance
from irw.sources.base import BaseAdapter, DiscoveredJob
from irw.sources.fields import infer_employment, infer_remote


class PersonioAdapter(BaseAdapter):
    name = "personio"
    complete_snapshot = True
    board_param = "subdomain"

    async def discover_jobs(self, instance: SourceInstance) -> list[DiscoveredJob]:
        slug = self.board(instance)
        domain = instance.params.get("domain") or "jobs.personio.de"
        xml_text = await self.http.get_text(f"https://{slug}.{domain}/xml?language=en")
        root = ET.fromstring(xml_text)
        jobs: list[DiscoveredJob] = []
        seen: set[str] = set()
        for posting in root.findall(".//position") + root.findall(".//job"):
            job_id = (posting.findtext("id") or posting.findtext("officeId") or "")
            title = posting.findtext("name") or posting.findtext("title") or ""
            if not title:
                continue
            job_id = job_id or title
            if str(job_id) in seen:
                continue
            seen.add(str(job_id))
            location = posting.findtext("office") or posting.findtext("location") or ""
            url = posting.findtext("url") or posting.findtext("apply_url") or instance.careers_url
            jobs.append(
                DiscoveredJob(
                    source_job_id=str(job_id),
                    url=url or "",
                    title=title,
                    company=instance.company or slug,
                    location=location,
                    raw={"xml": ET.tostring(posting, encoding="unicode")},
                ).with_uid(self.name, slug)
            )
        return jobs

    async def fetch_job_details(
        self, instance: SourceInstance, job: DiscoveredJob
    ) -> NormalizedJob | None:
        posting = ET.fromstring(job.raw["xml"])
        description = "\n".join("".join(node.itertext()).strip() for node in posting.findall(".//jobDescription"))
        return self.build_job(
            instance,
            job.source_job_id,
            url=job.url,
            location=job.location,
            company=instance.company or self.board(instance),
            title=job.title,
            remote_type=infer_remote(job.location),
            employment_type=infer_employment(posting.findtext("employmentType") or ""),
            description=description,
        )
