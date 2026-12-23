from datetime import UTC, datetime, timedelta

from irw.freshness import evaluate, open_day_before, report

NOW = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)


def iso(hours_ago: float) -> str:
    return (NOW - timedelta(hours=hours_ago)).isoformat()


def health(**kw):
    h = {
        "boards": {"last_ok_at": iso(6), "ok_30h": 29000, "ok_7d": 30000, "total": 30500, "failing": 600},
        "jobs": {"open": 190000, "closed_24h": 3000},
        "runs": [{"started_at": iso(8), "boards_ok": 20000, "boards_failed": 400, "open_jobs": 190000,
                  "by_ats": {"greenhouse": {"ok": 5000, "failed": 50}}},
                 {"started_at": iso(12), "boards_ok": 40, "boards_failed": 0, "open_jobs": 189000}]  # a manual re-run
        + [{"started_at": iso(8 + 24 * i), "boards_ok": 20000, "boards_failed": 400, "open_jobs": 188000} for i in range(1, 5)],
    }
    for k, v in kw.items():
        h[k] = {**h[k], **v} if isinstance(v, dict) else v
    return h


def test_healthy():
    assert evaluate(health(), NOW) == []
    assert report(health(), [], NOW).startswith("**Healthy**")


def test_stale_crawl():
    p = evaluate(health(boards={"last_ok_at": iso(31)}), NOW)
    assert len(p) == 1 and p[0].startswith("No board crawled successfully in 31 h")
    assert evaluate(health(boards={"last_ok_at": None}), NOW)[0] == "No board crawled successfully yet."


def test_open_jobs_drop():
    assert open_day_before(health()["runs"]) == 188000  # skips the re-run 4 h earlier
    assert evaluate(health(jobs={"open": 148000}), NOW)[0].startswith("Open jobs fell 21% since the previous day")
    assert evaluate(health(jobs={"open": 158000}), NOW) == []  # 16%
    assert evaluate(health(runs=health()["runs"][:2]), NOW) == []  # first day: nothing to compare with


def test_error_rate_absolute_and_spike():
    runs = health()["runs"]
    bad = [{**runs[0], "boards_ok": 14000, "boards_failed": 6000}, *runs[1:]]
    assert "30% of boards" in evaluate(health(runs=bad), NOW)[0]
    spike = [{**runs[0], "boards_ok": 17600, "boards_failed": 2400}, *runs[1:]]  # 12% vs usual 2%
    assert "x the usual" in evaluate(health(runs=spike), NOW)[0]
    small = [{**runs[0], "boards_ok": 10, "boards_failed": 40}, *runs[1:]]  # a 50-board manual sample is ignored
    assert evaluate(health(runs=small), NOW) == []


def test_whole_ats_failing():
    runs = health()["runs"]
    runs[0] = {**runs[0], "by_ats": {"greenhouse": {"ok": 0, "failed": 4000}, "lever": {"ok": 0, "failed": 3}}}
    assert evaluate(health(runs=runs), NOW) == ["greenhouse: every board failed in the last crawl (4000 failed)."]
