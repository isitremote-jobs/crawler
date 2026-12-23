from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from irw.core.models import SourceInstance


@dataclass
class Classification:
    adapter: str
    params: dict[str, Any]
    confidence: str
    notes: str = ""


_GREENHOUSE = re.compile(
    r"(?:boards|job-boards)\.greenhouse\.io/([^/?#]+)", re.I
)
_LEVER = re.compile(r"jobs\.lever\.co/([^/?#]+)", re.I)
_ASHBY = re.compile(r"jobs\.ashbyhq\.com/([^/?#]+)", re.I)
_SR = re.compile(r"(?:jobs|careers)\.smartrecruiters\.com/([^/?#]+)", re.I)
_WORKABLE = re.compile(r"apply\.workable\.com/([^/?#]+)", re.I)
_RECRUITEE = re.compile(r"https?://([^.]+)\.recruitee\.com", re.I)
_TEAMTAILOR = re.compile(r"https?://([^.]+)\.teamtailor\.com", re.I)
_PERSONIO = re.compile(r"https?://([^.]+)\.jobs\.personio\.(de|com)", re.I)
_BREEZY = re.compile(r"https?://([^.]+)\.breezy\.hr", re.I)
_WORKDAY = re.compile(
    r"https?://([^.]+)\.(wd\d+)\.myworkdayjobs\.com(?:/[^/]+)?/([^/?#]+)",
    re.I,
)
_ORACLE = re.compile(
    r"https?://([^/]+)\.oraclecloud\.com/hcmUI/CandidateExperience/[^/]+/sites/([^/?#]+)",
    re.I,
)


def classify_careers_url(url: str) -> Classification | None:
    text = (url or "").strip()
    if not text:
        return None
    if "amazon.jobs" in text:
        return Classification("amazon", {"country": "IND"}, "high", "amazon.jobs search.json")
    if match := _GREENHOUSE.search(text):
        return Classification("greenhouse", {"board_token": match.group(1)}, "high")
    if match := _LEVER.search(text):
        return Classification("lever", {"site_slug": match.group(1)}, "high")
    if match := _ASHBY.search(text):
        return Classification("ashby", {"board_name": match.group(1)}, "high")
    if match := _SR.search(text):
        return Classification("smartrecruiters", {"company_id": match.group(1)}, "high")
    if match := _WORKABLE.search(text):
        return Classification("workable", {"account": match.group(1)}, "medium")
    if match := _RECRUITEE.search(text):
        return Classification("recruitee", {"subdomain": match.group(1)}, "high")
    if match := _TEAMTAILOR.search(text):
        return Classification("teamtailor", {"subdomain": match.group(1)}, "high")
    if match := _PERSONIO.search(text):
        return Classification(
            "personio",
            {"subdomain": match.group(1), "domain": f"jobs.personio.{match.group(2)}"},
            "high",
        )
    if match := _ORACLE.search(text):
        host = urlparse(text).netloc
        return Classification(
            "oracle",
            {"host": host, "site": match.group(2)},
            "high",
            "Oracle Cloud HCM recruitingCE JSON — public, no login",
        )
    if match := _WORKDAY.search(text):
        host = urlparse(text).netloc
        return Classification(
            "workday",
            {"host": host, "tenant": match.group(1), "site": match.group(3)},
            "high",
            "Workday CXS — disable if Akamai challenges appear",
        )
    if _BREEZY.search(text):
        return Classification("skip", {}, "low", "Breezy JSON exists but is unverified per tenant")
    if any(token in text.lower() for token in ("linkedin.com", "naukri.com", "indeed.com", "wellfound.com")):
        return Classification("skip", {}, "high", "Do not automate this portal")
    return Classification("unknown", {}, "low", "Custom career page — add adapter params manually")


_NOT_AUTOMATED = {"skip", "unknown", "manual"}


def _int_setting(raw: dict[str, Any], defaults: dict[str, Any], key: str) -> int:
    """First explicitly configured value wins (0 included); else the SourceInstance default."""
    for value in (raw.get(key), defaults.get(key)):
        if value is not None and value != "":
            return int(value)
    return int(SourceInstance.model_fields[key].default)


def instance_from_company(raw: dict[str, Any], defaults: dict[str, Any]) -> SourceInstance | None:
    adapter = raw.get("adapter") or "unknown"
    company = raw.get("name") or raw.get("company") or ""
    slug = raw.get("id") or re.sub(r"[^a-z0-9]+", "-", company.lower()).strip("-")
    if not slug:
        return None
    source_id = raw.get("source_id") or f"{adapter}:{slug}"
    enabled = bool(raw.get("enabled", True))
    mode = "live" if enabled and adapter not in _NOT_AUTOMATED else "manual"
    return SourceInstance(
        id=source_id,
        name=company or source_id,
        adapter=adapter,
        enabled=enabled,
        # priority is per-source only; there is no global default in settings.
        priority=_int_setting(raw, {}, "priority"),
        interval_minutes=_int_setting(raw, defaults, "interval_minutes"),
        min_interval_minutes=_int_setting(raw, defaults, "min_interval_minutes"),
        max_pages=_int_setting(raw, defaults, "max_pages"),
        company=company,
        careers_url=raw.get("careers_url") or "",
        params=raw.get("params") or {},
        notes=raw.get("notes") or "",
        mode=mode,
    )
