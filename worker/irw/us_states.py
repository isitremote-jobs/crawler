"""US state rules for remote jobs open to the US: "Remote, Texas", "must reside in CA, NY or WA", "we can't hire in
New York or Hawaii".

``us_states()`` returns the sorted state codes a remote job is limited to, or None when it names no state rule (open
to the whole US, or we can't tell). Unsure means None: a job wrongly hidden from someone is worse than one shown.
"""

from __future__ import annotations

import re

STATES: dict[str, str] = {
    "AL": "alabama", "AK": "alaska", "AZ": "arizona", "AR": "arkansas", "CA": "california", "CO": "colorado",
    "CT": "connecticut", "DE": "delaware", "DC": "district of columbia", "FL": "florida", "GA": "georgia",
    "HI": "hawaii", "ID": "idaho", "IL": "illinois", "IN": "indiana", "IA": "iowa", "KS": "kansas", "KY": "kentucky",
    "LA": "louisiana", "ME": "maine", "MD": "maryland", "MA": "massachusetts", "MI": "michigan", "MN": "minnesota",
    "MS": "mississippi", "MO": "missouri", "MT": "montana", "NE": "nebraska", "NV": "nevada", "NH": "new hampshire",
    "NJ": "new jersey", "NM": "new mexico", "NY": "new york", "NC": "north carolina", "ND": "north dakota", "OH": "ohio",
    "OK": "oklahoma", "OR": "oregon", "PA": "pennsylvania", "RI": "rhode island", "SC": "south carolina",
    "SD": "south dakota", "TN": "tennessee", "TX": "texas", "UT": "utah", "VT": "vermont", "VA": "virginia",
    "WA": "washington", "WV": "west virginia", "WI": "wisconsin", "WY": "wyoming",
}
ALL = frozenset(STATES)

# Big cities that often appear without their state ("Remote US; Chicago; Boston").
CITIES: dict[str, str] = {
    "new york city": "NY", "nyc": "NY", "brooklyn": "NY", "manhattan": "NY", "san francisco": "CA", "los angeles": "CA",
    "san diego": "CA", "san jose": "CA", "palo alto": "CA", "mountain view": "CA", "menlo park": "CA", "oakland": "CA",
    "sacramento": "CA", "irvine": "CA", "santa monica": "CA", "chicago": "IL", "boston": "MA", "seattle": "WA",
    "bellevue": "WA", "austin": "TX", "dallas": "TX", "houston": "TX", "san antonio": "TX", "denver": "CO",
    "boulder": "CO", "atlanta": "GA", "miami": "FL", "tampa": "FL", "orlando": "FL", "jacksonville": "FL",
    "philadelphia": "PA", "pittsburgh": "PA", "phoenix": "AZ", "scottsdale": "AZ", "minneapolis": "MN",
    "detroit": "MI", "nashville": "TN", "charlotte": "NC", "raleigh": "NC", "durham": "NC", "salt lake city": "UT",
    "las vegas": "NV", "baltimore": "MD", "st. louis": "MO", "indianapolis": "IN", "cleveland": "OH",
    "cincinnati": "OH", "columbus": "OH", "new orleans": "LA", "honolulu": "HI", "anchorage": "AK",
}

_DC = re.compile(r"\bwashington,?\s*(?:d\.?\s?c\.?|district of columbia)(?![a-z])|\bd\.c\.(?!\w)", re.I)
_NAMES = sorted(((n, c) for c, n in STATES.items()), key=lambda x: -len(x[0]))
# "(?!\s+city)": Kansas City and New York City are cities ("Kansas City, Missouri" is not Kansas).
_NAME_RE = re.compile(r"(?<!fort )(?<!mount )(?<!lake )(?<!port )\b(" + "|".join(re.escape(n) for n, _ in _NAMES) + r")\b(?!\s+city)", re.I)
# "Washington, Utah" / "Remote, Virginia, Minnesota": a state name used as a city, followed by its real state.
_CITY_THEN_STATE = re.compile(
    r"^\s*(?:remote\s*[,\-–]\s*)?(" + "|".join(re.escape(n) for n, _ in _NAMES) + r")\s*,\s*("
    + "|".join(re.escape(n) for n, _ in _NAMES) + r")\b", re.I)
_NAME_CODE = {n: c for n, c in _NAMES}
_CITY_RE = re.compile(r"\b(" + "|".join(re.escape(n) for n in sorted(CITIES, key=len, reverse=True)) + r")\b", re.I)
# A code after a comma, dash or bracket, or in a list: "Austin, TX", "Remote - CA", "(NY)".
_LOC_CODE = re.compile(r"(?:^|[,(\-–/]\s*)(" + "|".join(sorted(ALL)) + r")(?=\s*(?:$|[,);/\-–]|\s\d))")
_CODE_ANY = re.compile(r"\b(" + "|".join(sorted(ALL)) + r")\b")

# Words that only say "remote somewhere in the US": a segment made of nothing else is US-wide.
_US_WIDE_WORDS = re.compile(
    r"\b(?:remote|remotely|anywhere|nationwide|virtual|work from home|wfh|home[- ]based|fully|flexible|hub cities|"
    r"united states(?: of america)?|usa|u\.s\.a\.|u\.s\.|us|america|in|within|the|from|only|based|location|"
    r"locations|multiple|any|state|states|country|all|50|across|north america|americas|timezones?|time zones?|"
    r"est|pst|cst|mst|et|pt|ct)\b",
    re.I,
)
_SPLIT = re.compile(r";|\||\n| or (?=[A-Z])|\s*/\s*")

_INCLUDE = re.compile(
    r"(?:must|need to|needs to|required to|will need to|should|have to)\s+(?:currently\s+|already\s+)?"
    r"(?:reside|live|be (?:located|based|residing|living|a (?:legal )?resident))\s+(?:in|within)"
    r"|(?:only\s+)?(?:able|eligible|authorized|registered|licensed)\s+to\s+(?:hire|employ|consider)\s+"
    r"(?:candidates\s+|employees\s+|people\s+)?(?:in|from|who (?:reside|live) in|residing in|located in|residents of)"
    r"|(?:currently\s+)?(?:hiring|hire|employ|recruiting)\s+(?:only\s+)?(?:in|from)\s+(?:the\s+)?(?:following|these|select)"
    r"|(?:open|available)\s+(?:only\s+)?to\s+(?:candidates|residents|applicants|people)\s+(?:in|of|located in|residing in|who (?:reside|live) in)"
    r"|(?:states|locations) (?:we|where we) (?:can |are able to |currently )*(?:hire|employ)",
    re.I,
)
_EXCLUDE = re.compile(
    r"(?:not|unable to|cannot|can't|can not|are not able to)\s+(?:currently\s+)?(?:able to\s+|eligible to\s+)?"
    r"(?:hire|employ|consider|accept|support)\s+(?:candidates\s+|applicants\s+|employees\s+|residents\s+|people\s+)?"
    r"(?:in|from|who (?:reside|live) in|residing in|located in|living in|based in|of)"
    r"|\bexcluding\b|\bwith the exception of\b|\bexcept(?: for)?\b",
    re.I,
)
_STATE_FIRST = re.compile(
    r"\s*:?\s*(?:the\s+)?(?:(?:us\s+)?states?\s+of\s+|residents\s+of\s+|candidates\s+(?:in|from)\s+)?(?:"
    + "|".join(re.escape(n) for n, _ in _NAMES) + r"|washington,?\s*d\.?c|(?-i:" + "|".join(sorted(ALL)) + r")\b)",
    re.I,
)
_SOFT = re.compile(r"\b(?:prefer|preferred|preferably|ideally|bonus|plus|nice to have|a plus)\b", re.I)
_US_WIDE_BODY = re.compile(
    r"anywhere (?:in|within) the (?:us|u\.s\.|united states|continental us)|all 50 states|any (?:us|u\.s\.) state",
    re.I,
)


def _names(text: str) -> set[str]:
    text = _DC.sub(" district of columbia ", text)
    return {_NAME_CODE[m.lower()] for m in _NAME_RE.findall(text)}


def _segment_states(seg: str, allowed: set[str]) -> set[str] | None:
    """States named in one location segment; empty if none; None if the segment is the whole US."""
    parts = [x.strip() for x in seg.split(",")]
    if len(parts) >= 3 and parts[-1].lower() == "remote" and not re.search(r"\b(?:usa|united states|us)\b", seg, re.I):
        return None  # "SF, NYC, Seattle, Remote": an office list with remote as the other option
    found = _names(seg) | {c for c in _LOC_CODE.findall(_DC.sub(" DC ", seg))}
    m = _CITY_THEN_STATE.match(_DC.sub(" district of columbia ", seg))
    if m and m.group(1).lower() != m.group(2).lower():
        found.discard(_NAME_CODE[m.group(1).lower()])
    if "CA" in allowed and "CA" in found and "california" not in seg.lower():
        found.discard("CA")  # "Remote - CA" on a job open to Canada
    if "GE" in allowed and "georgia" in seg.lower():
        found.discard("GA")
    if not found:
        found = {CITIES[m.lower()] for m in _CITY_RE.findall(seg)}
    if not found:
        rest = _US_WIDE_WORDS.sub(" ", seg)
        if not re.sub(r"[\s,.()\-–:]+", "", rest):
            return None
    return found


def location_states(location: str, allowed: set[str] | frozenset[str] = frozenset({"US"})) -> set[str] | None:
    """States a location line limits the job to, or None (US-wide, or a part we can't read)."""
    from irw.eligibility import COUNTRIES, _city_countries  # local: avoid a cycle at import time

    out: set[str] = set()
    for seg in _SPLIT.split(location or ""):
        seg = seg.strip(" ,")
        if not seg:
            continue
        got = _segment_states(seg, set(allowed))
        if got is None:
            return None  # a US-wide remote option
        if got:
            out |= got
            continue
        if _city_countries(seg) - {"US"}:
            continue  # "Berlin", "London": an office abroad in a multi-location list
        low = f" {seg.lower()} "
        if any(re.search(rf"\b{re.escape(n)}\b", low) for code, names in COUNTRIES.items() if code != "US" for n in names):
            continue  # another country's office in a multi-location list
        return None  # can't read this part: don't guess
    return out or None


def _window(text: str, start: int) -> str:
    w = text[start:start + 400]
    cut = re.search(r"\.\s|\n\s*\n", w)
    return w[: cut.start()] if cut and cut.start() > 0 else w


def _window_states(w: str) -> set[str]:
    found = _names(w)
    codes = set(_CODE_ANY.findall(_DC.sub(" DC ", w)))
    if len(codes) >= 2:
        found |= codes
    return found


def description_states(description: str) -> tuple[str, set[str]] | None:
    """("only", states) / ("except", states) from an explicit rule in the text, ("us", set()) for "anywhere in the US"."""
    text = re.sub(r"<[^>]+>", " ", description or "")[:30000]
    text = re.sub(r"&nbsp;|&#160;", " ", text)
    for m in _INCLUDE.finditer(text):
        if re.search(r"\b(?:not|unable|cannot)\b|n't", text[max(0, m.start() - 16):m.start()], re.I):
            continue  # "we are not able to hire in ..." is an exclusion
        w = _window(text, m.end())
        if _SOFT.search(w[:80]):
            continue
        got = _window_states(w)
        if got:
            return "only", got
    for m in _EXCLUDE.finditer(text):
        w = _window(text, m.end())
        if not m.group(0)[0].isalpha() or m.group(0).lower().split()[0] in ("excluding", "with", "except"):
            # A bare "except"/"excluding" counts only when a state follows at once ("except Hawaii and Alaska"),
            # not "excluding bonus) for New York is ...".
            if not _STATE_FIRST.match(w):
                continue
        got = _window_states(w[:200])
        if got and len(got) < 30:
            return "except", got
    if _US_WIDE_BODY.search(text):
        return "us", set()
    return None


def us_states(location: str, description: str = "", allowed: set[str] | frozenset[str] = frozenset({"US"})) -> list[str] | None:
    """Sorted state codes a US remote job is limited to, or None when it is open to the whole US (or unclear)."""
    if "US" not in allowed:
        return None
    rule = description_states(description) if description else None
    if rule:
        kind, got = rule
        if kind == "only":
            return sorted(got)
        if kind == "except":
            return sorted(ALL - got)
        return None  # "anywhere in the US" beats the city on the location line
    got = location_states(location, allowed)
    return sorted(got) if got else None
