from irw.crawl import WP_CODE, merge_duplicates, to_row
from irw.fetchers import Board, Posting

B = Board(ats="smartrecruiters", slug="acme", company="Acme", api_url="", board_url="")


def row(**kw):
    return to_row(Posting(ext_id="1", title=kw.pop("title", "Engineer"), url="https://x", **kw), B)


def test_workplace_codes():
    assert WP_CODE == {"unknown": 0, "onsite": 1, "hybrid": 2, "remote": 3}
    assert row(location="London, , United Kingdom")["workplace"] == 1  # no flags, a city → on-site
    assert row(location="Reno, NV, United States", workplace_hint="hybrid")["workplace"] == 2  # ATS says hybrid
    assert row(location="Reno, NV", remote_hint=True, workplace_hint="remote")["workplace"] == 3
    assert row(title="Engineer (Hybrid)", location="Berlin")["workplace"] == 2
    assert row(location="")["workplace"] == 0
    assert row(location="Remote, United Kingdom")["workplace"] == 3


def test_remote_row_has_allowed_countries():
    r = row(location="Remote, United Kingdom")
    assert r["allowed"] == ["GB"] and r["country"] == "GB"
    assert row(location="Berlin, Germany")["allowed"] is None


def test_aggregator_restrictions_and_worldwide():
    r = row(location="United States", allowed_hint=["United States"], always_remote=True)
    assert r["workplace"] == 3 and r["allowed"] == ["US"] and r["worldwide"] is False
    assert row(location="Worldwide", allowed_hint=[], always_remote=True)["worldwide"] is True


def test_salary_out_of_range_dropped():
    r = row(location="Berlin", salary={"salary_min": 5, "salary_max": 500_000_000, "salary_cur": "USD", "salary_period": "y"})
    assert "salary_min" not in r


def test_merge_duplicates():
    ps = [Posting(ext_id="A", title="t", url="u", location="Paris"), Posting(ext_id="A", title="t", url="u", location="Lyon")]
    out = merge_duplicates(ps)
    assert len(out) == 1 and out[0].location == "Paris; Lyon"


def test_company_display_name():
    from irw.crawl import company_name, pretty_slug

    empty = Board(ats="bamboohr", slug="acme-corp_uk", company="acme-corp_uk", api_url="", board_url="")
    assert pretty_slug("acme-corp_uk") == "Acme Corp Uk"
    assert company_name(Posting(ext_id="1", title="t", url="u", company="acme-corp_uk"), empty) == "Acme Corp Uk"
    assert company_name(Posting(ext_id="1", title="t", url="u", company="acme-corp_uk", display_company="ACME Careers"), empty) == "ACME Careers"
    named = Board(ats="breezy", slug="acme", company="Acme Inc", api_url="", board_url="", seed_name="Acme Inc")
    assert company_name(Posting(ext_id="1", title="t", url="u", company="Acme Incorporated"), named) == "Acme Incorporated"
    r = to_row(Posting(ext_id="1", title="Engineer", url="u", location="Berlin", company="acme-corp_uk"), empty)
    assert r["company"]["slug"] == "acme-corp-uk" and r["company"]["name"] == "Acme Corp Uk"


def test_dead_boards_skip_rule():
    from datetime import UTC, datetime

    from irw.crawl import dead_boards

    rows = [
        {"key": "greenhouse:gone", "fail_count": 3, "last_error": "SourceError: HTTP 404 for https://x"},
        {"key": "greenhouse:new404", "fail_count": 2, "last_error": "SourceError: HTTP 404 for https://x"},
        {"key": "workable:busy", "fail_count": 9, "last_error": "SourceError: HTTP 429 for https://x"},
        {"key": "lever:flaky", "fail_count": 7, "last_error": "SourceError: timed out"},
        {"key": "personio:badxml", "fail_count": 4, "last_error": "SourceError: bad xml: syntax error"},
        # failed before the Lever EU fallback existed: retried; a 404 on the EU host is dead as usual
        {"key": "lever:eu", "fail_count": 4, "last_error": "SourceError: HTTP 404 for https://api.lever.co/v0/postings/eu?mode=json"},
        {"key": "lever:gone", "fail_count": 4, "last_error": "SourceError: HTTP 404 for https://api.eu.lever.co/v0/postings/gone?mode=json"},
    ]
    monday = datetime(2026, 12, 14, tzinfo=UTC)
    assert dead_boards(rows, monday) == {"greenhouse:gone", "lever:flaky", "personio:badxml", "lever:gone"}
    assert dead_boards(rows, datetime(2026, 12, 20, tzinfo=UTC)) == set()  # Sunday: everyone gets a retry
