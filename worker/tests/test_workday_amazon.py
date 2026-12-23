"""Workday and Amazon fetchers (20 Dec 2026): paging past the list caps by facet, dates, locations, details only for
remote-looking jobs, and our own seed lists."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx

from irw import fetchers
from irw.crawl import load_boards, to_row
from irw.fetchers import Board, amazon, workday, workday_country_facet, workday_location, workday_posted
from irw.sources.http import HttpClient

NOW = datetime(2026, 12, 20, 15, tzinfo=UTC)
API = "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/External/jobs"


def client(handler) -> HttpClient:
    http = HttpClient(retries=0, min_interval_seconds=0)
    http.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return http


def test_workday_posted_dates():
    assert workday_posted("Posted Today", NOW) == "2026-12-20T00:00:00+00:00"
    assert workday_posted("Posted Yesterday", NOW) == "2026-12-19T00:00:00+00:00"
    assert workday_posted("Posted 5 Days Ago", NOW) == "2026-12-15T00:00:00+00:00"
    assert workday_posted("Posted 30+ Days Ago", NOW) == "2026-11-20T00:00:00+00:00"  # a lower bound, never "new"
    assert workday_posted("", NOW) is None


def test_workday_location_prefers_text_over_count():
    assert workday_location({"locationsText": "Austin, TX"}) == "Austin, TX"
    assert workday_location({"locationsText": "3 Locations", "externalPath": "/job/Germany-Remote/Dev_JR1"}) == "Germany Remote"


def test_workday_country_facet_finds_nested_countries():
    facets = [{"facetParameter": "jobFamilyGroup", "values": [{"descriptor": "Engineering", "id": "e", "count": 5}]},
              {"facetParameter": "locationMainGroup", "values": [
                  {"facetParameter": "locationHierarchy1", "descriptor": "Locations", "values": [
                      {"descriptor": "India", "id": "in", "count": 3}, {"descriptor": "Germany", "id": "de", "count": 2}]}]}]
    param, vals = workday_country_facet(facets)
    assert param == "locationHierarchy1" and [v["id"] for v in vals] == ["in", "de"]
    assert workday_country_facet(facets[:1]) is None


def _wd_handler(calls: list):
    jobs = {
        "in": [{"title": "Data Engineer", "externalPath": "/job/Bangalore/Data-Engineer_R1", "locationsText": "Bangalore",
                "postedOn": "Posted Today"}],
        "de": [{"title": "Backend Developer (Remote)", "externalPath": "/job/Germany-Remote/Backend-Developer_R2",
                "locationsText": "2 Locations", "postedOn": "Posted 3 Days Ago"}],
    }
    facets = [{"facetParameter": "locationHierarchy1", "descriptor": "Country", "values": [
        {"descriptor": "India", "id": "in", "count": 1}, {"descriptor": "Germany", "id": "de", "count": 1}]}]

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if request.method == "POST":
            body = json.loads(request.content)
            ids = (body["appliedFacets"] or {}).get("locationHierarchy1")
            page = jobs[ids[0]] if ids else jobs["in"] + jobs["de"]
            return httpx.Response(200, json={"total": len(page), "jobPostings": page, "facets": facets})
        assert request.url.path.endswith("/job/Germany-Remote/Backend-Developer_R2")  # only the remote-looking job
        return httpx.Response(200, json={"jobPostingInfo": {
            "location": "Germany, Remote", "additionalLocations": ["Netherlands, Remote"], "startDate": "2026-12-17",
            "timeType": "Full time", "jobDescription": "<p>Work from anywhere in Germany or the Netherlands.</p>",
            "jobRequisitionLocation": {"country": {"alpha2Code": "DE"}},
            "externalUrl": "https://acme.wd5.myworkdayjobs.com/External/job/Germany-Remote/Backend-Developer_R2"}})
    return handler


def test_workday_fetch_by_country_with_details_for_remote_only():
    calls: list = []
    b = Board(ats="workday", slug="acme/External", company="Acme", api_url=API, board_url="https://acme.wd5.myworkdayjobs.com/External")
    res = asyncio.run(workday(client(_wd_handler(calls)), b))
    assert res.complete
    by_id = {p.ext_id: p for p in res.postings}
    assert set(by_id) == {"R1", "R2"}
    assert by_id["R1"].country_hint == "IN" and by_id["R1"].url == "https://acme.wd5.myworkdayjobs.com/External/job/Bangalore/Data-Engineer_R1"
    remote = by_id["R2"]
    assert remote.location == "Germany, Remote; Netherlands, Remote" and remote.country_hint == "DE"
    assert remote.posted_at.startswith("2026-12-17")
    assert sum(1 for c in calls if "/job/" in c) == 1  # one detail call, for the remote job only
    row = to_row(remote, b)
    assert row["workplace"] == 3 and row["country"] == "DE"


def test_workday_big_site_without_country_facet_is_incomplete(monkeypatch):
    monkeypatch.setattr(fetchers, "WORKDAY_CAP", 40)
    page = [{"title": f"Job {i}", "externalPath": f"/job/X/Job_{i}", "locationsText": "Austin, TX", "postedOn": "Posted Today"} for i in range(20)]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"total": 40, "jobPostings": page, "facets": []})
    b = Board(ats="workday", slug="acme/External", company="Acme", api_url=API, board_url="https://acme.wd5.myworkdayjobs.com/External")
    res = asyncio.run(workday(client(handler), b))
    assert not res.complete  # capped list: no job may be closed for not being seen


def test_amazon_splits_big_countries_by_business():
    def handler(request: httpx.Request) -> httpx.Response:
        q = request.url.params
        if q.get("result_limit") == "1":
            if q.get("facets[]") == "normalized_country_code":
                return httpx.Response(200, json={"hits": 3, "jobs": [], "facets": {"normalized_country_code_facet": [{"USA": 20000}, {"IND": 1}]}})
            return httpx.Response(200, json={"hits": 20000, "jobs": [], "facets": {"business_category_facet": [{"aws": 1}, {"retail": 1}]}})
        cat, cc = q.get("business_category[]"), q.get("normalized_country_code[]")
        jid = {"aws": "1", "retail": "2", None: "3"}[cat]
        job = {"id_icims": jid, "title": f"Job {jid}", "job_path": f"/en/jobs/{jid}/x", "normalized_location": "Seattle, Washington, USA" if cc == "USA" else "Pune, Maharashtra, IND",
               "country_code": cc, "posted_date": "December 18, 2026", "job_schedule_type": "full-time"}
        return httpx.Response(200, json={"hits": 1, "jobs": [job]})
    res = asyncio.run(amazon(client(handler), Board(ats="amazon", slug="all", company="Amazon", api_url="https://www.amazon.jobs/en/search.json", board_url="")))
    by_id = {p.ext_id: p for p in res.postings}
    assert set(by_id) == {"1", "2", "3"} and res.complete
    assert by_id["3"].country_hint == "IN" and by_id["1"].url == "https://www.amazon.jobs/en/jobs/1/x"
    assert by_id["1"].posted_at.startswith("2026-12-18")


def test_own_seed_lists_join_the_seed_csv(tmp_path: Path):
    head = "ats,slug,company_name,open_jobs,board_url,api_url\n"
    seed = tmp_path / "boards.csv"
    seed.write_text(head + "greenhouse,acme,Acme,3,https://boards.greenhouse.io/acme,https://boards-api.greenhouse.io/v1/boards/acme/jobs\n")
    own = tmp_path / "own"
    own.mkdir()
    (own / "workday.csv").write_text(head + f"workday,acme/External,Acme,9,https://acme.wd5.myworkdayjobs.com/External,{API}\n"
                                     "greenhouse,acme,Acme,3,x,https://boards-api.greenhouse.io/v1/boards/acme/jobs\n")
    keys = [b.key for b in load_boards(seed, own)]
    assert keys == ["greenhouse:acme", "workday:acme/External"]


def test_workday_is_paced_per_data_center():
    from irw.crawl import FAIL_FAST_429, HOST_GROUPS, HOST_INTERVALS, REQUEUE_ATS
    http = HttpClient(retries=0, host_groups=HOST_GROUPS, host_intervals=dict(HOST_INTERVALS))
    a = http._host("https://nvidia.wd5.myworkdayjobs.com/wday/cxs/nvidia/X/jobs")
    b = http._host("https://visa.wd5.myworkdayjobs.com/wday/cxs/visa/Visa/jobs")
    assert a == b == "workday-wd5" and http._host("https://wk.wd3.myworkdayjobs.com/x") == "workday-wd3"
    assert HOST_INTERVALS["workday-wd1"] >= 1.0 and "workday-wd1" not in FAIL_FAST_429 and "workday" in REQUEUE_ATS
