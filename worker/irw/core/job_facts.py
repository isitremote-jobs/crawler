"""Rule-based job facts and the keep/drop rules. Source of truth for matcher.py too."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from irw.core.models import FACT_FIELDS, copy_fields
from irw.core.normalize import INDIA_TEXT, location_match_key
from irw.core.plaintext import plain_text

# Whole-word intern only. Does not match Internal / International / Internet.
INTERN_WORD = re.compile(r"\bintern(?:ship|s)?\b", re.I)
# Internal-transfer postings mention "intern" but are not internships. INTERN_WORD is
# whole-word, so Internal/International/Internet titles never matched it anyway.
INTERNAL_MOBILITY = re.compile(r"\binternal\s+mobility\b", re.I)

NEW_GRAD = re.compile(
    r"\b(?:new[\s-]?grad(?:uate)?s?|university hire|campus hire|campus recruit|"
    r"graduate (?:engineer|trainee|program|hire)|grad(uate)? program)\b",
    re.I,
)
GRADUATE_ROLE = re.compile(
    r"\b(?:graduate trainee|graduate engineer|grad trainee|management trainee)\b",
    re.I,
)
EARLY_TITLE = re.compile(
    r"\b(?:sde[\s-]?i\b|sde[\s-]?1\b|engineer i\b|"
    r"junior|fresher|entry[\s-]?level|associate software|software associate|trainee|mts|smts|asde|p?get)\b",
    re.I,
)
TECH_INTERN = re.compile(
    r"\b(?:software|engineer|sde|developer|backend|front[\s-]?end|full[\s-]?stack|"
    r"python|product|platform|data|ml|machine learning|research|swe|web|cloud)\b",
    re.I,
)
SENIOR_TITLE = re.compile(
    r"\b(?:senior|sr\.?|(?<!member of technical )staff|principal|manager|director|lead|architect|head of|vp|vice president)\b",
    re.I,
)
RELEVANT_ROLE = re.compile(
    r"\b(?:software|developer|engineer|sde|backend|front[\s-]?end|full[\s-]?stack|"
    r"python|swe|sdet|devops|platform|ml|machine learning|data scientist)\b",
    re.I,
)

YEAR_PLUS = re.compile(
    r"\b(\d{1,2})\s*\+\s*years?(?:\s+of)?(?:\s+(?:professional|relevant|prior|software|development|engineering))?(?:\s+experience)?\b",
    re.I,
)
YEAR_RANGE = re.compile(
    r"\b(\d{1,2})\s*(?:-|–|—|−|to)\s*(\d{1,2})\s*years?",
    re.I,
)
YEAR_AT_LEAST = re.compile(
    r"\b(?:at least|minimum(?: of)?|min(?:imum)?(?: of)?|over|more than)\s+(\d{1,2})\s*\+?\s*years?\b",
    re.I,
)
YEAR_EXPERIENCE = re.compile(
    r"(?<![\d\-–—−])(\d{1,2})\s*\+?\s*years?\s+(?:of\s+)?(?:professional\s+|relevant\s+|prior\s+)?"
    r"(?:software\s+)?(?:development\s+|engineering\s+)?experience\b",
    re.I,
)

# INDIA_TEXT (India + Indian city names/aliases) comes from normalize.CITY_ALIASES.
US_TEXT = re.compile(
    r"\b(?:united states|\busa\b|\baustin\b|\bseattle\b|san francisco|new york|\bnyc\b|"
    r"bay area|california|texas|\btexas\b|\btx\b|\bca\b|\bwa\b|\bny\b)\b",
    re.I,
)
GENERIC_LOCATION = re.compile(r"^(in-?office|office|on-?site|remote|hybrid|anywhere)$", re.I)


@dataclass
class JobFacts:
    career_level: str | None = None
    experience_min_years: int | None = None
    experience_max_years: int | None = None
    role_type: str | None = None
    early_career: bool | None = None
    internship: bool | None = None
    new_grad: bool | None = None
    graduate_role: bool | None = None
    confidence: str | None = None


def title_is_internship(title: str, employment_type: str = "") -> bool:
    text = title or ""
    if INTERNAL_MOBILITY.search(text):
        return False
    if INTERN_WORD.search(text):
        return True
    if employment_type == "internship":
        return True
    return False


def extract_experience_years(description: str, title: str = "") -> tuple[int | None, int | None]:
    blob = plain_text(f"{title}\n{description or ''}", limit=20000)
    mins: list[int] = []
    maxes: list[int] = []
    for match in YEAR_PLUS.finditer(blob):
        mins.append(int(match.group(1)))
    for match in YEAR_RANGE.finditer(blob):
        mins.append(int(match.group(1)))
        maxes.append(int(match.group(2)))
    for match in YEAR_AT_LEAST.finditer(blob):
        mins.append(int(match.group(1)))
    for match in YEAR_EXPERIENCE.finditer(blob):
        mins.append(int(match.group(1)))
    mins = [n for n in mins if 0 <= n <= 40]
    maxes = [n for n in maxes if 0 <= n <= 40]
    min_years = max(mins) if mins else None
    max_years = max(maxes) if maxes else None
    if min_years is not None and max_years is not None and max_years < min_years:
        max_years = None
    return min_years, max_years


def extract_job_facts(title: str, description: str, employment_type: str = "") -> JobFacts:
    title = title or ""
    intern = title_is_internship(title, employment_type)
    min_years, max_years = extract_experience_years(description, title)
    new_grad = bool(NEW_GRAD.search(title) or NEW_GRAD.search(plain_text(description, limit=4000)))
    graduate = bool(GRADUATE_ROLE.search(title))
    early_title = bool(EARLY_TITLE.search(title))
    senior_title = bool(SENIOR_TITLE.search(title)) and not intern

    if intern:
        # Intern postings sometimes mention "learn from engineers with 8 years".
        # Title intern token wins; do not treat those years as the candidate requirement.
        min_years, max_years = None, None

    if min_years is not None and min_years >= 3:
        intern = False
        new_grad = False
        graduate = False

    early = intern or new_grad or graduate or early_title
    if senior_title or (min_years is not None and min_years >= 6):
        early = False

    level: str | None
    role: str | None
    if intern:
        level = "intern"
        role = "internship"
    elif new_grad or graduate:
        level = "entry_level"
        role = "new_grad" if new_grad else "graduate"
    elif min_years is not None and min_years >= 8:
        level = "senior"
        role = "full_time"
    elif min_years is not None and min_years >= 5:
        level = "mid"
        role = "full_time"
    elif senior_title:
        level = "senior"
        role = "full_time"
    elif early_title:
        level = "entry_level"
        role = "full_time"
    else:
        level = None
        role = "full_time" if employment_type == "full_time" else (employment_type or None)

    confidence = "high" if intern or min_years is not None else "medium" if (new_grad or graduate or early_title or senior_title) else "low"

    return JobFacts(
        career_level=level,
        experience_min_years=min_years,
        experience_max_years=max_years,
        role_type=role,
        early_career=early,
        internship=intern,
        new_grad=new_grad if intern or min_years is None or min_years < 3 else False,
        graduate_role=graduate if intern or min_years is None or min_years < 3 else False,
        confidence=confidence,
    )


def apply_job_facts(job: Any) -> None:
    facts = extract_job_facts(job.title or "", job.description or "", job.employment_type or "")
    copy_fields(facts, job, FACT_FIELDS)
    job.metadata_fingerprint = "rules"


def preferred_location_keys(profile: Any) -> set[str]:
    return {location_match_key(item) for item in (getattr(profile, "locations", None) or [])}


def location_key_matches(key: str, preferred: set[str]) -> bool:
    """A non-remote location key equals, contains, or is contained in a preferred key."""
    return bool(key) and key != "remote" and any(
        key == item or key in item or item in key for item in preferred if item != "remote"
    )


def is_nearby(job: Any, profile: Any) -> bool:
    hay = " ".join(
        [
            getattr(job, "location", "") or "",
            getattr(job, "normalized_location", "") or "",
            getattr(job, "city", "") or "",
            getattr(job, "title", "") or "",
        ]
    )
    if US_TEXT.search(hay) and not INDIA_TEXT.search(hay):
        return False
    loc = (getattr(job, "location", "") or "").strip()
    if GENERIC_LOCATION.match(loc) and not INDIA_TEXT.search(hay):
        return False
    country = (getattr(job, "country", "") or "").strip().lower()
    if country in {"in", "india", "ind"}:
        return True
    if INDIA_TEXT.search(hay):
        return True
    city_key = location_match_key(getattr(job, "city", "") or getattr(job, "location", "") or "")
    preferred = preferred_location_keys(profile)
    if location_key_matches(city_key, preferred):
        return True
    remote = (getattr(job, "remote_type", "") or "") == "remote"
    if remote and "remote" in preferred and INDIA_TEXT.search(hay):
        return True
    return False


def experience_ceiling(profile: Any) -> int:
    max_years = int(getattr(profile, "experience_max_years", 3) or 0)
    slack = int(getattr(profile, "experience_slack_years", 2) or 0)
    return max(0, max_years + slack)


def fits_employment(job: Any, profile: Any) -> bool:
    allowed = {item.lower() for item in (getattr(profile, "employment_types", None) or []) if item}
    if not allowed:
        return True
    if getattr(job, "internship", False):
        return "internship" in allowed
    employment = (getattr(job, "employment_type", "") or "unknown").lower()
    if employment in {"", "unknown"}:
        return True
    return employment in allowed


def years_overreach(min_years: int | None, max_years: int | None, ceiling: int, floor: int = 0) -> bool:
    """True when the posting's floor sits at/above your ceiling and wants people above your band.

    Unstated years are not overreach. "2–4" vs a 0–4 profile fits. "at least 4" / "4–6"
    vs a 0–4 intern/fresher profile does not.
    """
    if min_years is None:
        return False
    if min_years > ceiling:
        return True
    if max_years is not None and max_years < floor and min_years < floor:
        return True
    return False


def fits_experience(job: Any, profile: Any) -> bool:
    if getattr(job, "internship", False):
        return True
    if getattr(job, "new_grad", False) or getattr(job, "graduate_role", False):
        min_years = getattr(job, "experience_min_years", None)
        if min_years is None or min_years < 3:
            return True
    ceiling = experience_ceiling(profile)
    floor = int(getattr(profile, "experience_min_years", 0) or 0)
    min_years = getattr(job, "experience_min_years", None)
    max_years = getattr(job, "experience_max_years", None)
    return not years_overreach(min_years, max_years, ceiling, floor)


def is_relevant_role(job: Any, profile: Any) -> bool:
    title = job.title or ""
    if getattr(job, "internship", False):
        return bool(TECH_INTERN.search(title) or RELEVANT_ROLE.search(title))
    if RELEVANT_ROLE.search(title):
        return True
    if EARLY_TITLE.search(title) or NEW_GRAD.search(title) or GRADUATE_ROLE.search(title):
        return True
    lowered = title.lower()
    for keyword in getattr(profile, "keywords", None) or []:
        needle = keyword.lower().strip()
        if needle and needle in lowered:
            return True
    return False


def has_excluded_title_word(job: Any, profile: Any) -> bool:
    """Title contains a profile-excluded word. Internships and "Member of Technical Staff"
    (for the word "staff") are exempt."""
    if getattr(job, "internship", False):
        return False
    title = (getattr(job, "title", "") or "").lower()
    for word in getattr(profile, "excluded_title_words", None) or []:
        if word and re.search(rf"\b{re.escape(word.lower())}\b", title):
            if word.lower() == "staff" and "member of technical staff" in title:
                continue
            return True
    return False


def is_too_senior(job: Any, profile: Any) -> bool:
    if getattr(job, "internship", False):
        return False
    return has_excluded_title_word(job, profile) or not fits_experience(job, profile)


def is_early_career_job(job: Any, profile: Any) -> bool:
    """Internships, new-grad / fresher / SDE 1, or stated years within the profile ceiling."""
    title = job.title or ""
    intern = bool(getattr(job, "internship", False) or title_is_internship(title, getattr(job, "employment_type", "") or ""))
    if intern:
        return True
    if SENIOR_TITLE.search(title):
        return False
    if getattr(job, "new_grad", False) or getattr(job, "graduate_role", False):
        min_years = getattr(job, "experience_min_years", None)
        return min_years is None or min_years < 3
    if EARLY_TITLE.search(title):
        return fits_experience(job, profile)
    min_years = getattr(job, "experience_min_years", None)
    if min_years is None:
        return is_relevant_role(job, profile)
    return fits_experience(job, profile)


def should_persist(job: Any, profile: Any, matched: bool = False) -> bool:
    status = (getattr(job, "application_status", None) or "FOUND").upper()
    if status not in {"", "FOUND"}:
        return True
    if not fits_employment(job, profile):
        return False
    if is_too_senior(job, profile):
        return False
    if not is_nearby(job, profile):
        return False
    if getattr(profile, "early_career_only", False) and not is_early_career_job(job, profile):
        return False
    if matched or is_relevant_role(job, profile):
        return True
    return False


def should_enrich(job: Any, profile: Any) -> bool:
    """Cheap list-stage gate so we still fetch intern/1–3 YOE roles with messy locations."""
    if should_persist(job, profile, False):
        return True
    title = job.title or ""
    hay = f"{title} {getattr(job, 'location', '') or ''}"
    if US_TEXT.search(hay) and not INDIA_TEXT.search(hay):
        return False
    if getattr(job, "internship", False) or getattr(job, "new_grad", False) or EARLY_TITLE.search(title):
        return is_relevant_role(job, profile)
    return False
