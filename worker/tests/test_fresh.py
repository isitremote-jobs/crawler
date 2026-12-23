from datetime import UTC, datetime

from irw.crawl import fresh

NOW = datetime(2026, 12, 18, tzinfo=UTC)


def test_recent_and_undated_jobs_are_kept():
    assert fresh({"posted_at": "2026-12-01T10:00:00+00:00"}, NOW)
    assert fresh({"posted_at": None}, NOW)
    assert fresh({"posted_at": "not a date"}, NOW)


def test_jobs_older_than_180_days_are_skipped():
    assert fresh({"posted_at": "2026-09-01T00:00:00+00:00"}, NOW)
    assert not fresh({"posted_at": "2026-05-01T00:00:00+00:00"}, NOW)
    assert not fresh({"posted_at": "2026-06-01T00:00:00Z"}, NOW)
