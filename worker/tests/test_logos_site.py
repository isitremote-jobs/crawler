import asyncio
import re

import httpx

from irw.logos_site import KNOWN, from_posting, guess, icon, image_size, root, title_says


def test_root_domain():
    assert root("careers.bayada.com") == "bayada.com"
    assert root("jobs.example.co.uk") == "example.co.uk"


def test_the_posting_names_the_company_site_but_never_the_job_board():
    page = '<a href="https://www.linkedin.com/x">in</a> <a href="https://job-boards.greenhouse.io/flodesk">jobs</a> write to jobs@flodesk.com'
    assert from_posting("Flodesk", "https://job-boards.greenhouse.io/flodesk/jobs/1", page) == "flodesk.com"
    assert from_posting("Flodesk", "https://job-boards.greenhouse.io/flodesk/jobs/1", '<a href="https://othercorp.com">') is None
    assert from_posting("BAYADA Home Health Care", "https://jobs.bayada.com/en/jobs?gh_jid=1", "") == "bayada.com"


def test_a_guess_keeps_the_whole_name_and_skips_short_ones():
    assert guess("Booz Allen") == "boozallen.com"
    assert guess("Global Partners") == "globalpartners.com"  # not partners.com
    assert guess("Albert Invent Corp") == "albertinvent.com"
    assert guess("ODL") is None
    assert guess("Nüssli (Deutschland) GmbH") is None


def test_a_guessed_site_must_say_the_name_in_its_title():
    assert title_says("Booz Allen", "<title>Booz Allen Hamilton | Technology</title>")
    assert not title_says("Booz Allen", "<title>This domain is for sale</title>")
    assert not title_says("Solar Energy Solutions", "<title>SolarEnergySolutions.com is for sale | HugeDomains</title>")


def test_known_sites_are_plain_domains():
    assert len(KNOWN) > 300
    assert all(d == "-" or re.fullmatch(r"([a-z0-9-]+\.)+[a-z]{2,}", d) for d in KNOWN.values())


def test_image_size_reads_jpeg():
    jpeg = b"\xff\xd8\xff\xe0\x00\x04ab\xff\xc0\x00\x11\x08\x00\x40\x00\x80\x03" + b"\0" * 12
    assert image_size(jpeg) == 64
    assert image_size(b"<html>") == 0


def test_a_broken_icon_link_does_not_stop_the_run():
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(404)), cookies={"a": "1"}) as c:
            return await icon(c, "example.com", '<link rel="apple-touch-icon" href="data:image/png;base64,AAAA"><link rel="apple-touch-icon" href="foo:bar">')

    assert asyncio.run(run()) is None
