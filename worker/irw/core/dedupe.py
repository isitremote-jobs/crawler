from __future__ import annotations

import re
from urllib.parse import urlsplit

from irw.core.normalize import canonical_city, normalize_company

_ID_IN_PATH = re.compile(r"\d{4,}|[a-f0-9]{8,}", re.I)
_JOB_PATH = re.compile(r"job|jobs|requisition|opening|gh_jid|lever|ashby", re.I)


def url_is_strong_identity(url: str | None) -> bool:
    text = (url or "").strip().lower()
    if not text or text in {"https://", "http://"}:
        return False
    path = urlsplit(text).path.strip("/")
    if not path:
        return False
    parts = [part for part in path.split("/") if part]
    if len(parts) < 2:
        return False
    return bool(_ID_IN_PATH.search(path) or _JOB_PATH.search(path))


def same_requisition(left, right) -> bool:
    left_id = (getattr(left, "source_job_id", "") or "").strip()
    right_id = (getattr(right, "source_job_id", "") or "").strip()
    if len(left_id) < 4 or left_id.lower() != right_id.lower():
        return False
    left_company = normalize_company(getattr(left, "company", ""))
    right_company = normalize_company(getattr(right, "company", ""))
    if not left_company or left_company != right_company:
        return False
    left_city = (getattr(left, "city", "") or canonical_city(getattr(left, "location", ""))).strip().lower()
    right_city = (getattr(right, "city", "") or canonical_city(getattr(right, "location", ""))).strip().lower()
    if not left_city or left_city != right_city:
        return False
    return True


def find_canonical_peer(job, candidates: list) -> object | None:
    url = (getattr(job, "canonical_url", "") or "").strip().lower()
    if url_is_strong_identity(url):
        for other in candidates:
            if getattr(other, "job_uid", None) == getattr(job, "job_uid", None):
                continue
            other_url = (getattr(other, "canonical_url", "") or "").strip().lower()
            if other_url == url:
                return other
    for other in candidates:
        if getattr(other, "job_uid", None) == getattr(job, "job_uid", None):
            continue
        if same_requisition(job, other):
            return other
    return None


def canonical_id_for(job, peer=None) -> str:
    if peer is not None:
        return (getattr(peer, "canonical_job_id", "") or getattr(peer, "job_uid", "") or "").strip() or job.job_uid
    existing = (getattr(job, "canonical_job_id", "") or "").strip()
    return existing or job.job_uid


class UnionFind:
    def __init__(self, keys: list[str]):
        self.parent = {key: key for key in keys}

    def find(self, key: str) -> str:
        parent = self.parent.setdefault(key, key)
        if parent != key:
            self.parent[key] = self.find(parent)
        return self.parent[key]

    def union(self, left: str, right: str) -> None:
        a, b = self.find(left), self.find(right)
        if a == b:
            return
        if a < b:
            self.parent[b] = a
        else:
            self.parent[a] = b
