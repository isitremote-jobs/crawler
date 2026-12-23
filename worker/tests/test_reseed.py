from datetime import UTC, datetime, timedelta

from irw.core.errors import ErrorType, SourceError
from irw.crawl import merge_seeds
from irw.fetchers import Board
from irw.reseed import board_from_url, boards_in_text, classify_error, due, load_yc, make_board


def test_board_from_url_covers_every_ats():
    cases = {
        "https://boards.greenhouse.io/airbnb/jobs/123": ("greenhouse", "airbnb"),
        "https://job-boards.greenhouse.io/embed/job_board?for=acme": ("greenhouse", "acme"),
        "https://jobs.lever.co/palantir/abc-def": ("lever", "palantir"),
        "https://jobs.ashbyhq.com/openai?utm=x": ("ashby", "openai"),
        "https://apply.workable.com/kreyco/j/ABC/": ("workable", "kreyco"),
        "https://jobs.smartrecruiters.com/Dominos/123": ("smartrecruiters", "Dominos"),
        "https://ats.rippling.com/rippling/jobs": ("rippling", "rippling"),
        "https://TGS.recruitee.com/o/dev": ("recruitee", "tgs"),
        "https://acme.teamtailor.com/jobs/1": ("teamtailor", "acme"),
        "https://acme.jobs.personio.de/job/1": ("personio", "acme"),
        "https://acme.bamboohr.com/careers/12": ("bamboohr", "acme"),
        "https://acme.breezy.hr/p/1": ("breezy", "acme"),
        "https://acme.pinpointhq.com/en/postings/1": ("pinpoint", "acme"),
    }
    for url, want in cases.items():
        assert board_from_url(url) == want, url


def test_ats_own_hosts_are_not_boards():
    for url in ("https://www.bamboohr.com/", "https://app.teamtailor.com/", "https://www.recruitee.com/blog",
                "https://boards.greenhouse.io/embed/job_board/js", "https://jobs.ashbyhq.com/api/x"):
        assert board_from_url(url) is None, url


def test_most_linked_board_first():
    html = ('<a href="https://jobs.lever.co/other">x</a>' + '<a href="https://jobs.ashbyhq.com/acme/1">y</a>' * 3)
    assert boards_in_text(html)[0] == ("ashby", "acme")


def test_make_board_matches_seed_csv_shapes():
    b = make_board("greenhouse", "svetness")
    assert b.api_url == "https://boards-api.greenhouse.io/v1/boards/svetness/jobs" and b.key == "greenhouse:svetness"
    assert make_board("lever", "boxlunch").api_url == "https://api.lever.co/v0/postings/boxlunch?mode=json"
    assert make_board("personio", "x").api_url == "https://x.jobs.personio.de/xml"


def test_classify_error():
    assert classify_error(SourceError(ErrorType.HTTP, "HTTP 404", http_status=404)) == "invalid"
    assert classify_error(SourceError(ErrorType.PARSER, "bad xml")) == "invalid"
    assert classify_error(SourceError(ErrorType.RATE_LIMIT, "HTTP 429", http_status=429)) == "error"
    assert classify_error(SourceError(ErrorType.TIMEOUT, "timed out")) == "error"
    assert classify_error(SourceError(ErrorType.NETWORK, "[Errno 8] nodename nor servname provided")) == "invalid"


def test_due():
    now = datetime(2027, 1, 1, tzinfo=UTC)

    def row(key, status, days):
        return {"key": key, "status": status, "checked_at": (now - timedelta(days=days)).isoformat()}
    assert due(None, now)
    assert not due(row("lever:a", "ok", 400), now)
    assert not due(row("lever:a", "invalid", 30), now) and due(row("lever:a", "invalid", 200), now)
    assert due(row("lever:a", "error", 1), now) and due(row("lever:a", "held", 1), now)
    assert not due(row("site:a.com", "no_ats", 30), now) and due(row("site:a.com", "no_ats", 100), now)
    assert not due(row("site:a.com", "ok", 30), now) and due(row("site:a.com", "ok", 100), now)


def test_merge_seeds():
    csv = [Board("lever", "Acme", "Acme", "u", "b"), Board("ashby", "dead", "d", "u", "b")]
    seeds = {"ok": [{"ats": "lever", "slug": "acme", "api_url": "x"},  # same board, other case: CSV wins
                    {"ats": "ashby", "slug": "new", "api_url": "https://api.ashbyhq.com/posting-api/job-board/new"},
                    {"ats": "site", "slug": "a.com", "api_url": "lever:a"}],
             "invalid": ["ashby:dead"]}
    assert [b.key for b in merge_seeds(csv, seeds)] == ["lever:Acme", "ashby:new"]
    assert [b.key for b in merge_seeds(csv, {})] == ["lever:Acme", "ashby:dead"]


def test_load_yc_dedupes_domains():
    raw = '[{"name":"A","website":"https://www.a.com","status":"Active"},{"name":"A2","website":"a.com/x","status":"Active"},' \
          '{"name":"B","website":"https://b.io","status":"Inactive"},{"name":"C","website":"","status":"Active"}]'
    assert [(s.domain, s.company) for s in load_yc(raw)] == [("a.com", "A")]
