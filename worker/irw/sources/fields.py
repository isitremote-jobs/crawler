from __future__ import annotations

from irw.core.models import EmploymentType
from irw.core.normalize import guess_country, infer_remote

__all__ = ["infer_remote", "infer_employment", "guess_country"]


def infer_employment(value: str | None) -> EmploymentType:
    text = (value or "").lower()
    if "intern" in text:
        return "internship"
    if "contract" in text or "c2h" in text:
        return "contract"
    if "part" in text:
        return "part_time"
    if "full" in text or "permanent" in text or "fte" in text:
        return "full_time"
    return "unknown"

