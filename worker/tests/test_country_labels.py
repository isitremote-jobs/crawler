"""Countries read wrongly on the live site, 27 Dec 2026: US states taken for countries, and offices taken for "worldwide"."""

import pytest

from irw.eligibility import classify
from irw.facts import country_of


def allowed(location: str, home: str | None = None, title: str = "Engineer", description: str = "") -> set[str] | str:
    e = classify(title=title, location=location, description=description, remote_hint=True, country_hint=home)
    return "worldwide" if e.worldwide else e.allowed()


@pytest.mark.parametrize(("location", "home", "want"), [
    # US state codes that are also country codes
    ("RI - Work from home; DE - Work from home; IN - Work from home; KY - Work from home", "US", {"US"}),
    ("Telecommuter GA; Telecommuter MN; Telecommuter TX; Telecommuter DE; Telecommuter IN", None, {"US"}),
    ("Remote-DE", "US", {"US"}),
    ("Remote - IN", None, {"IN"}),
    ("Remote - DE", "DE", {"DE"}),
    ("IN KA BANGALORE Home Office PTPP1", "IN", {"IN"}),
    ("New York, NY; Bangalore, IN", "US", {"IN", "US"}),
    ("Austin, TX; Raleigh, NC; Berlin, DE", "US", {"DE", "US"}),
    # country codes that are also US state codes
    ("Remote, Buenos Aires, AR", "AR", {"AR"}),
    ("Remote, Bogotá, CO", "CO", {"CO"}),
    ("Remote, Denver, CO", "US", {"US"}),
    ("Remote, Little Rock, AR", None, {"US"}),
    ("Remote, Perth, WA", "AU", {"AU"}),
    # towns named after another place
    ("New Britain, Connecticut", "US", {"US"}),
    ("London, Ontario", "CA", {"CA"}),
    ("Remote, Poland, OH", "US", {"US"}),
    ("Remote, Poland", "PL", {"PL"}),
    ("Valencia, CA, Remote", "US", {"US"}),
    # "any location" is any office; "anywhere" next to a place is that place
    ("Any Location / Remote", "US", {"US"}),
    ("Any Location / Remote", None, set()),
    ("Anywhere in Québec", "CA", {"CA"}),
    ("Iraq (Anywhere)", "IQ", {"IQ"}),
    ("Remote, Worldwide", "US", "worldwide"),
    ("Global Remote", "US", "worldwide"),
    ("Warsaw; Kyiv; Worldwide", "PL", "worldwide"),
    ("Work Remotely Anywhere in the Contiguous 48 States", None, {"US"}),
])
def test_place(location, home, want):
    assert allowed(location, home) == want


def test_titles():
    assert allowed("Remote, Cheyenne, Wyoming, United States", "US", "Dietitian - Work from Anywhere") == {"US"}
    assert allowed("Argentina, Buenos Aires", "AR", "Analyst (100% remote Worldwide)") == "worldwide"
    assert allowed("Remote", "US", "Marketer - Work from Anywhere") == "worldwide"


def test_perk_policy_is_not_worldwide():
    assert allowed("Remote", "GB", description="Flexible hours and a work from anywhere policy help our team.") == set()


def test_latam_job_is_open_where_it_is_posted():
    got = allowed("Managua, Nicaragua", "NI", "DevOps Engineer - Remote, Latin America")
    assert {"NI", "BR", "MX"} <= got


def test_uk_is_gb():
    assert country_of("London", "UK") == "GB"
