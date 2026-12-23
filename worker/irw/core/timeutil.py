from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from functools import cache
from zoneinfo import ZoneInfo

# Fallback when no AppSettings.timezone is at hand (matches config/settings.yaml).
DEFAULT_TIMEZONE = "Asia/Kolkata"

_NAMED_DATES = (
    "%B %d, %Y",
    "%b %d, %Y",
    "%d %B %Y",
    "%d %b %Y",
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%m/%d/%Y",
    "%d-%m-%Y",
)

_RELATIVE = re.compile(
    r"\b(?:posted\s+)?(\d+)\s+(hour|hr|day|week|month)s?\s+ago\b",
    re.I,
)


def utcnow() -> datetime:
    return datetime.now(UTC)


def as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def parse_datetime(value: str | datetime | int | float | None) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)
    if isinstance(value, (int, float)):
        ts = float(value)
        if ts > 1e12:
            ts /= 1000.0
        if ts > 1e9:
            return datetime.fromtimestamp(ts, tz=UTC)
        return None
    text = str(value).strip()
    if text.isdigit():
        return parse_datetime(int(text))
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed: datetime | None
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        parsed = _parse_named_or_relative(text)
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _parse_named_or_relative(text: str, now: datetime | None = None) -> datetime | None:
    for fmt in _NAMED_DATES:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    lowered = text.lower()
    now = now or utcnow()
    if "today" in lowered and "posted" in lowered:
        return now
    if "yesterday" in lowered and "posted" in lowered:
        return now - timedelta(days=1)
    match = _RELATIVE.search(text)
    if not match:
        return None
    count = int(match.group(1))
    unit = match.group(2).lower()
    if unit.startswith("hour") or unit == "hr":
        return now - timedelta(hours=count)
    if unit.startswith("day"):
        return now - timedelta(days=count)
    if unit.startswith("week"):
        return now - timedelta(weeks=count)
    if unit.startswith("month"):
        return now - timedelta(days=30 * count)
    return None


@cache
def zone(tz: str = DEFAULT_TIMEZONE) -> ZoneInfo:
    return ZoneInfo(tz)


def local_now(now: datetime | None = None, tz: str = DEFAULT_TIMEZONE) -> datetime:
    return (as_utc(now) or utcnow()).astimezone(zone(tz))


def local_hour(now: datetime | None = None, tz: str = DEFAULT_TIMEZONE) -> int:
    return local_now(now, tz).hour


def local_day_key(now: datetime | None = None, tz: str = DEFAULT_TIMEZONE) -> str:
    return local_now(now, tz).strftime("%Y-%m-%d")


def format_local(dt: datetime | None, tz: str = DEFAULT_TIMEZONE) -> str:
    if dt is None:
        return "Not provided"
    aware = as_utc(dt)
    assert aware is not None
    return aware.astimezone(zone(tz)).strftime("%Y-%m-%d %H:%M %Z")


def relative_label(dt: datetime | None, now: datetime | None = None) -> str:
    if dt is None:
        return "Not provided"
    now = as_utc(now) or utcnow()
    dt = as_utc(dt)
    if dt is None:
        return "Not provided"
    delta = now - dt
    if delta < timedelta(0):
        return "just now"
    minutes = int(delta.total_seconds() // 60)
    if minutes < 1:
        return "just now"
    if minutes < 60:
        return f"{minutes} min ago"
    hours = minutes // 60
    if hours < 48:
        return f"{hours} hour{'s' if hours != 1 else ''} ago"
    days = hours // 24
    return f"{days} day{'s' if days != 1 else ''} ago"
