"""Golden tests for the crawler's own fetchers (irw/fetchers.py), fed the synthetic payloads of the adapter golden
tests ported from an earlier in-house scraper (tests/test_sources_golden.py). They pin ids, titles, links, locations, hints, dates,
the requests made and the ``complete`` flag (which drives the two-miss close rule), and check that one malformed
posting is skipped instead of failing the whole board.

Regenerate after an intentional change: GOLDEN_DUMP=1 uv run pytest tests/test_fetchers_golden.py -q (rewrites
tests/data/fetchers_golden.json; review the diff).
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import Any

import httpx
import pytest
from test_sources_golden import (
    ashby_handler,
    greenhouse_handler,
    lever_handler,
    personio_handler,
    recruitee_handler,
    smartrecruiters_handler,
    workable_handler,
)

from irw.fetchers import FETCHERS, Board
from irw.sources.http import HttpClient


def smartrecruiters_two_pages(request: httpx.Request) -> httpx.Response:
    """Same payload, plus totalFound so the fetcher asks for page two (whose odd posting has no id)."""
    res = smartrecruiters_handler(request)
    return httpx.Response(200, json={**res.json(), "totalFound": 101})


GOLDEN = Path(__file__).parent / "data" / "fetchers_golden.json"
CASES = {
    "greenhouse": greenhouse_handler,
    "lever": lever_handler,
    "ashby": ashby_handler,
    "recruitee": recruitee_handler,
    "smartrecruiters": smartrecruiters_two_pages,
    "personio": personio_handler,
    "workable": workable_handler,
}


async def run_case(ats: str, handler: Any) -> dict[str, Any]:
    log: list[str] = []

    def recording(request: httpx.Request) -> httpx.Response:
        log.append(f"{request.method} {request.url.path}" + (f" ?{request.url.query.decode()}" if request.url.query else ""))
        return handler(request)

    http = HttpClient(retries=0, min_interval_seconds=0)
    http.client = httpx.AsyncClient(transport=httpx.MockTransport(recording))
    try:
        res = await FETCHERS[ats](http, Board(ats=ats, slug="acme", company="Acme", api_url=f"https://acme.example/{ats}", board_url=""))
    finally:
        await http.close()
    rows = [{"ext_id": p.ext_id, "title": p.title, "url": p.url, "location": p.location, "workplace": p.workplace_hint,
             "remote": p.remote_hint, "posted_at": p.posted_at, "employment": p.employment_text.strip(), "company": p.company}
            for p in res.postings]
    return {"complete": res.complete, "count": len(rows), "postings": rows[:2] + rows[-1:] if len(rows) > 3 else rows,
            "requests": log}


def actual() -> dict[str, Any]:
    return {ats: asyncio.run(run_case(ats, h)) for ats, h in CASES.items()}


def test_golden_outputs():
    got = actual()
    if os.environ.get("GOLDEN_DUMP"):
        GOLDEN.write_text(json.dumps(got, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
        return
    expected = json.loads(GOLDEN.read_text())
    for ats in CASES:
        assert got[ats] == expected[ats], ats


@pytest.mark.parametrize("ats", ["recruitee", "smartrecruiters", "greenhouse"])
def test_malformed_posting_is_skipped_not_fatal(ats):
    got = asyncio.run(run_case(ats, CASES[ats]))
    assert got["complete"] is True and got["count"] > 0
    assert all(r["ext_id"] not in (None, "", "None") for r in got["postings"])



def test_ashby_title_name_reads_the_company_from_an_id_board_page():
    from irw.fetchers import ID_TOKEN, ashby_title_name
    assert ashby_title_name("<html><title>Spring Health Jobs</title></html>") == "Spring Health"
    assert ashby_title_name("<title>Ben &amp; Jerry&#x27;s Jobs</title>") == "Ben & Jerry's"
    assert ashby_title_name("<title>Jobs</title>") == ""
    assert ID_TOKEN.fullmatch("deaa6ad2-d184-436b-b69e-17f761da1d94")
    assert not ID_TOKEN.fullmatch("springhealth")
