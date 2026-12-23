"""Job quality rules of 20 Dec 2026: no middlemen or reposters, Lever EU boards, more facts from descriptions."""

import asyncio

import irw.fetchers as f
from irw.core.errors import ErrorType, SourceError
from irw.crawl import RETIRED, retired, to_row
from irw.facts import employment_in_text, level_of, parse_salary_text
from irw.fetchers import Board, Posting


def board(ats: str, slug: str, company: str = "") -> Board:
    return Board(ats=ats, slug=slug, company=company or slug, api_url="", board_url="")


# ---------------------------------------------------------------- middlemen and reposters
def test_own_apply_link():
    assert f.own_apply_link("https://jobs.lever.co/acme/1")
    assert f.own_apply_link("https://acme.com/careers/1")
    assert not f.own_apply_link("https://himalayas.app/companies/kodiak-freight/jobs/x?utm_source=api")
    assert not f.own_apply_link("https://www.himalayas.app/companies/x/jobs/y")
    assert not f.own_apply_link("https://remoteok.com/remote-jobs/123")
    assert not f.own_apply_link("https://jobgether.com/offer/abc")


def test_retired_boards():
    for key in RETIRED:
        ats, slug = key.split(":", 1)
        assert retired(board(ats, slug))
    assert retired(board("greenhouse", "jobgether2", "Jobgether"))  # the same reposter on another board
    assert retired(board("ashby", "x", "Jobs For Humanity"))
    assert not retired(board("lever", "acme", "Acme"))
    assert not retired(board("greenhouse", "weekdays-inc", "Weekdays Inc"))


def test_rows_never_link_to_a_middleman():
    b = board("greenhouse", "acme", "Acme")
    ok = Posting(ext_id="1", title="Engineer", url="https://acme.com/jobs/1", location="Remote")
    assert to_row(ok, b)
    assert to_row(Posting(ext_id="2", title="Engineer", url="https://himalayas.app/companies/a/jobs/b"), b) is None
    assert to_row(Posting(ext_id="3", title="Engineer", url="https://acme.com/3", company="Jobgether"), b) is None


class Pages:
    def __init__(self, pages):
        self.pages = pages

    async def get_json(self, url, params=None):
        return self.pages.pop(0)


def test_himalayas_keeps_only_the_employers_link():
    jobs = [
        {"guid": "g1", "title": "A", "applicationLink": "https://himalayas.app/companies/a/jobs/a?utm_source=api"},
        {"guid": "g2", "title": "B", "applicationLink": "https://boards.greenhouse.io/b/jobs/2"},
    ]
    res = asyncio.run(f.himalayas(Pages([{"jobs": jobs, "nextCursor": None}]), board("himalayas", "all")))
    assert [p.ext_id for p in res.postings] == ["g2"] and res.complete


# ---------------------------------------------------------------- Lever EU
class Lever:
    def __init__(self, eu_only: bool):
        self.eu_only, self.urls = eu_only, []

    async def get_json(self, url, params=None):
        self.urls.append(url)
        if self.eu_only and "api.eu.lever.co" not in url:
            raise SourceError(ErrorType.HTTP, f"HTTP 404 for {url}", http_status=404)
        if "api.eu.lever.co" not in url and "nope" in url:
            raise SourceError(ErrorType.HTTP, f"HTTP 404 for {url}", http_status=404)
        return [{"id": "x1", "text": "Engineer", "hostedUrl": "https://jobs.eu.lever.co/acme/x1", "categories": {}}]


def lever_board(slug: str) -> Board:
    return Board(ats="lever", slug=slug, company=slug, api_url=f"https://api.lever.co/v0/postings/{slug}?mode=json", board_url="")


def test_lever_falls_back_to_the_eu_host():
    http = Lever(eu_only=True)
    res = asyncio.run(f.lever(http, lever_board("mobileye")))
    assert [p.url for p in res.postings] == ["https://jobs.eu.lever.co/acme/x1"]
    assert http.urls == ["https://api.lever.co/v0/postings/mobileye?mode=json", "https://api.eu.lever.co/v0/postings/mobileye?mode=json"]


def test_lever_us_board_needs_one_request():
    http = Lever(eu_only=False)
    asyncio.run(f.lever(http, lever_board("acme")))
    assert len(http.urls) == 1


def test_lever_other_errors_are_not_retried_on_eu():
    class Down:
        urls: list[str] = []

        async def get_json(self, url, params=None):
            self.urls.append(url)
            raise SourceError(ErrorType.HTTP, "HTTP 500", http_status=500)

    http = Down()
    try:
        asyncio.run(f.lever(http, lever_board("acme")))
    except SourceError as exc:
        assert exc.http_status == 500
    assert len(http.urls) == 1


# ---------------------------------------------------------------- facts
def test_more_levels():
    assert level_of("QA Engineer (medior)") == 3
    assert level_of("Ausbildung zum Kaufmann für IT-System-Management (m/w/d)") == 1
    assert level_of("Experienced Consultant, AI & Data") == 4
    assert level_of("Directeur commercial") == 6
    assert level_of("Gerente de ventas") == 5
    assert level_of("Stage Manager") == 5  # "stage" alone is not an internship
    assert level_of("Software Engineer") is None


def test_employment_from_description():
    assert employment_in_text("Position Details: Employment Type: Part-time Schedule: Monday") == 2
    assert employment_in_text("This is a temporary, 13-month position based in Austin.") == 5
    assert employment_in_text("This is a full-time, hybrid position based in NYC.") == 1
    assert employment_in_text("JOB TYPE: FULL-TIME HOURLY RATE: $25.00") == 1
    assert employment_in_text("All full-time employees get 25 days off.") is None
    assert employment_in_text("You will review contract terms with vendors.") is None


def test_salary_between_and():
    assert parse_salary_text("The salary range for this position is between $68,000 and $82,000 a year.") == {
        "salary_min": 68000, "salary_max": 82000, "salary_cur": "USD", "salary_period": "y"}


def test_salary_from_the_end_of_a_long_description():
    b = board("greenhouse", "acme", "Acme")
    desc = "About us. " * 600 + "Salary Range $96,250 — $120,000 USD"
    r = to_row(Posting(ext_id="1", title="Engineer", url="https://acme.com/1", location="Remote, US", description=desc), b)
    assert r["salary_min"] == 96250 and r["salary_max"] == 120000
