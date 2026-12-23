from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal

from irw.core.plaintext import collapse_whitespace

_SPLIT = re.compile(r"\s*[,|/·•–—]\s*")
_COMPANY_SUFFIX = re.compile(
    r"\b(incorporated|corporation|company|limited|private|pvt\.?|ltd\.?|llc|inc\.?|corp\.?|plc|gmbh|ag|technologies|technology|labs?|software)\b",
    re.I,
)
_WORKPLACE_TOKENS = {
    "office",
    "onsite",
    "on-site",
    "on site",
    "in-office",
    "in office",
    "hybrid",
    "remote",
    "anywhere",
}
_REMOTE_HINTS = ("remote", "work from home", "wfh", "anywhere", "work-from-home")

RemoteType = Literal["remote", "hybrid", "office", "unknown"]

# Single source for Indian city names; job_facts.INDIA_TEXT is derived from it.
CITY_ALIASES = {
    "bangalore": "Bengaluru",
    "bengaluru": "Bengaluru",
    "bengalooru": "Bengaluru",
    "blr": "Bengaluru",
    "gurgaon": "Gurugram",
    "gurugram": "Gurugram",
    "bombay": "Mumbai",
    "mumbai": "Mumbai",
    "new delhi": "Delhi",
    "delhi ncr": "Delhi",
    "ncr": "Delhi",
    "delhi": "Delhi",
    "calcutta": "Kolkata",
    "kolkata": "Kolkata",
    "madras": "Chennai",
    "chennai": "Chennai",
    "poona": "Pune",
    "pune": "Pune",
    "trivandrum": "Thiruvananthapuram",
    "thiruvananthapuram": "Thiruvananthapuram",
    "cochin": "Kochi",
    "kochi": "Kochi",
    "mysore": "Mysuru",
    "mysuru": "Mysuru",
    "mangalore": "Mangaluru",
    "mangaluru": "Mangaluru",
    "vizag": "Visakhapatnam",
    "visakhapatnam": "Visakhapatnam",
    "hyderabad": "Hyderabad",
    "secunderabad": "Hyderabad",
    "noida": "Noida",
    "greater noida": "Noida",
    "ahmedabad": "Ahmedabad",
    "jaipur": "Jaipur",
    "coimbatore": "Coimbatore",
    "indore": "Indore",
    "chandigarh": "Chandigarh",
    "lucknow": "Lucknow",
    "bhubaneswar": "Bhubaneswar",
    "bhubaneshwar": "Bhubaneswar",
}

_CITY_LOOKUP = {key: value for key, value in CITY_ALIASES.items()}
for _canonical in set(CITY_ALIASES.values()):
    _CITY_LOOKUP.setdefault(_canonical.lower(), _canonical)

INDIAN_STATES = {
    "andhra pradesh": "Andhra Pradesh",
    "arunachal pradesh": "Arunachal Pradesh",
    "assam": "Assam",
    "bihar": "Bihar",
    "chhattisgarh": "Chhattisgarh",
    "goa": "Goa",
    "gujarat": "Gujarat",
    "haryana": "Haryana",
    "himachal pradesh": "Himachal Pradesh",
    "jharkhand": "Jharkhand",
    "karnataka": "Karnataka",
    "kerala": "Kerala",
    "madhya pradesh": "Madhya Pradesh",
    "maharashtra": "Maharashtra",
    "manipur": "Manipur",
    "meghalaya": "Meghalaya",
    "mizoram": "Mizoram",
    "nagaland": "Nagaland",
    "odisha": "Odisha",
    "orissa": "Odisha",
    "punjab": "Punjab",
    "rajasthan": "Rajasthan",
    "sikkim": "Sikkim",
    "tamil nadu": "Tamil Nadu",
    "telangana": "Telangana",
    "tripura": "Tripura",
    "uttar pradesh": "Uttar Pradesh",
    "uttarakhand": "Uttarakhand",
    "west bengal": "West Bengal",
    "delhi": "Delhi",
    "nct": "Delhi",
}

COUNTRY_ALIASES = {
    "india": "IN",
    "ind": "IN",
    "bharat": "IN",
    "in": "IN",
    "united states": "US",
    "united states of america": "US",
    "usa": "US",
    "us": "US",
    "united kingdom": "GB",
    "uk": "GB",
    "great britain": "GB",
    "canada": "CA",
    "germany": "DE",
    "singapore": "SG",
    "australia": "AU",
    "ireland": "IE",
    "netherlands": "NL",
}

COUNTRY_LABELS = {
    "IN": "India",
    "US": "United States",
    "GB": "United Kingdom",
    "CA": "Canada",
    "DE": "Germany",
    "SG": "Singapore",
    "AU": "Australia",
    "IE": "Ireland",
    "NL": "Netherlands",
}

INDIAN_CITIES = {name.lower() for name in CITY_ALIASES.values()} | set(CITY_ALIASES)

# Aliases too ambiguous to treat as an India signal in free text (e.g. "NCR Voyix" job titles).
_AMBIGUOUS_CITY_TOKENS = {"ncr"}
INDIA_TEXT = re.compile(
    r"\b(?:"
    + "|".join(
        re.escape(name)
        for name in sorted({"india", "bharat"} | (INDIAN_CITIES - _AMBIGUOUS_CITY_TOKENS), key=lambda n: (-len(n), n))
    )
    + r")\b",
    re.I,
)


@dataclass(frozen=True)
class LocationInfo:
    raw: str = ""
    normalized: str = ""
    city: str = ""
    region: str = ""
    country: str = ""
    remote_type: RemoteType = "unknown"


def normalize_company(value: str | None) -> str:
    text = collapse_whitespace(value).lower()
    if not text:
        return ""
    text = _COMPANY_SUFFIX.sub(" ", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return collapse_whitespace(text)


def canonical_city(value: str | None) -> str:
    text = collapse_whitespace(value).lower()
    if not text:
        return ""
    if text in _CITY_LOOKUP:
        return _CITY_LOOKUP[text]
    for alias, city in sorted(CITY_ALIASES.items(), key=lambda item: -len(item[0])):
        if re.search(rf"\b{re.escape(alias)}\b", text):
            return city
    return ""


def location_match_key(value: str | None) -> str:
    text = collapse_whitespace(value).lower()
    if not text:
        return ""
    if any(hint in text for hint in _REMOTE_HINTS) and not canonical_city(text):
        return "remote"
    city = canonical_city(text)
    if city:
        return city.lower()
    return text


def infer_remote(location: str | None, extra: str = "") -> RemoteType:
    text = f"{location or ''} {extra}".lower()
    has_hybrid = "hybrid" in text
    has_remote = any(hint in text for hint in _REMOTE_HINTS)
    if has_hybrid and has_remote:
        return "hybrid"
    if has_hybrid:
        return "hybrid"
    if has_remote:
        return "remote"
    if collapse_whitespace(location):
        return "office"
    return "unknown"


def guess_country(location: str | None) -> str:
    return parse_location(location).country


def parse_location(raw: str | None) -> LocationInfo:
    original = collapse_whitespace(raw)
    if not original:
        return LocationInfo()

    remote_type = infer_remote(original)
    parts = [part.strip() for part in _SPLIT.split(original) if part.strip()]
    city = ""
    region = ""
    country = ""

    for part in parts:
        lowered = part.lower()
        lowered = re.sub(r"\((remote|hybrid|office|on-?site)\)", "", lowered).strip()
        if not lowered or lowered in _REMOTE_HINTS or lowered in _WORKPLACE_TOKENS or lowered in {"hybrid", "office", "onsite", "on-site"}:
            continue
        country_code = COUNTRY_ALIASES.get(lowered)
        if country_code:
            country = country_code
            continue
        state = INDIAN_STATES.get(lowered)
        if state:
            region = state
            if not country:
                country = "IN"
            continue
        found_city = canonical_city(lowered)
        if found_city and not city:
            city = found_city
            continue
        if not city and lowered not in {"india", "ind"}:
            # Keep a source token as city only when it looks like a place name, not a country.
            if lowered not in COUNTRY_ALIASES and len(lowered) > 2:
                city = part.strip()

    if not city:
        city = canonical_city(original)

    if not country:
        if city.lower() in INDIAN_CITIES or region.lower() in INDIAN_STATES:
            country = "IN"
        else:
            lowered = original.lower()
            for alias, code in COUNTRY_ALIASES.items():
                if len(alias) <= 2:
                    continue
                if re.search(rf"\b{re.escape(alias)}\b", lowered):
                    country = code
                    break

    normalized = _compose_normalized(original, city, region, country)
    return LocationInfo(
        raw=original,
        normalized=normalized,
        city=city,
        region=region,
        country=country,
        remote_type=remote_type,
    )


def _compose_normalized(original: str, city: str, region: str, country: str) -> str:
    label = COUNTRY_LABELS.get(country, "")
    pieces: list[str] = []
    if city:
        pieces.append(city)
    if region and region.lower() not in {city.lower(), "delhi"}:
        pieces.append(region)
    if label:
        pieces.append(label)
    if pieces:
        return ", ".join(pieces)
    return original


def apply_location(job: Any) -> None:
    raw = getattr(job, "location", "") or ""
    info = parse_location(raw)
    job.normalized_location = info.normalized
    job.city = info.city
    job.region = info.region
    loc = raw.strip()
    if info.country:
        job.country = info.country
    elif loc.lower() in _WORKPLACE_TOKENS or re.match(r"^in-?office$", loc, re.I):
        job.country = ""
    remote = getattr(job, "remote_type", "unknown") or "unknown"
    if remote == "unknown" and info.remote_type != "unknown":
        job.remote_type = info.remote_type
