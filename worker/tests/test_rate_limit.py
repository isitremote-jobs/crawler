"""429 handling for Workable-style hosts: fail fast, cool the host down, re-queue the board once (no network)."""

import asyncio

import httpx
import pytest

import irw.crawl as crawl
from irw.core.errors import SourceError
from irw.fetchers import Board, BoardResult
from irw.sources.http import HttpClient

HOST = "apply.workable.com"


def board(slug: str) -> Board:
    return Board(ats="workable", slug=slug, company=slug, api_url=f"https://{HOST}/api/v1/widget/accounts/{slug}",
                 board_url="")


def client(handler, **kw) -> HttpClient:
    http = HttpClient(retries=3, host_intervals={HOST: 0.0}, fail_fast_429={HOST}, **kw)
    http.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return http


def test_429_on_fail_fast_host_is_one_request_and_cools_the_host():
    calls = []

    def handler(req):
        calls.append(req.url.path)
        return httpx.Response(429, headers={"Retry-After": "7"})

    async def go():
        http = client(handler)
        http.host_intervals[HOST] = http._base_intervals[HOST] = 1.0
        loop = asyncio.get_running_loop()
        with pytest.raises(SourceError) as exc:
            await http.get_json(f"https://{HOST}/api/v1/widget/accounts/a")
        assert exc.value.http_status == 429
        assert len(calls) == 1 and http.retry_wait_s == 0  # no retries, no backoff sleep
        assert http.rate_limited[HOST] == 1
        assert 6.5 < http._cooldown_until[HOST] - loop.time() <= 7.0  # honours Retry-After
        assert http.host_intervals[HOST] == 1.5  # slowed down…
        for _ in range(10):
            http._on_429(HOST, None)
        assert http.host_intervals[HOST] == 4.0  # …but capped
        for _ in range(200):
            http._on_success(HOST)
        assert http.host_intervals[HOST] == 1.0  # and eased back to the configured pace
        await http.close()

    asyncio.run(go())


def test_other_hosts_still_retry_429(monkeypatch):
    async def instant(_s):
        return None

    monkeypatch.setattr(asyncio, "sleep", instant)
    n = []

    def handler(req):
        n.append(1)
        return httpx.Response(429) if len(n) < 3 else httpx.Response(200, json={"ok": True})

    async def go():
        http = client(handler)
        assert await http.get_json("https://api.lever.co/v0/postings/x") == {"ok": True}
        assert len(n) == 3
        await http.close()

    asyncio.run(go())


def test_rate_limited_board_is_requeued_once_then_recorded_as_busy(monkeypatch):
    attempts: dict[str, int] = {}
    always_busy = {"b"}

    async def fake_fetch(http, b):
        attempts[b.slug] = attempts.get(b.slug, 0) + 1
        if b.slug in always_busy or (b.slug == "a" and attempts["a"] == 1):
            raise SourceError("RATE_LIMIT", f"HTTP 429 for {b.api_url}", http_status=429)
        return BoardResult([])

    class FakeIngest:
        def __init__(self):
            self.calls = []

        async def rpc(self, fn, body):
            self.calls.append((fn, body))
            return {"seen": 0}

    monkeypatch.setitem(crawl.FETCHERS, "workable", fake_fetch)
    ing, st = FakeIngest(), crawl.Stats()

    async def go():
        async def one(b, defer):
            await crawl.crawl_board(b, None, ing, st, None, frozenset({3}), defer)
        await crawl.run_lane([board("a"), board("b"), board("c")], one, 2, requeue=True)

    asyncio.run(go())
    assert attempts == {"a": 2, "b": 2, "c": 1}  # each 429'd board gets exactly one more try, at the back
    assert st.requeued == 2 and st.ok["workable"] == 2 and st.failed["workable"] == 1 and st.done == 3
    failed = [body for fn, body in ing.calls if fn == "board_failed"]
    assert [f["p_key"] for f in failed] == ["workable:b"]
    assert crawl.BUSY_ERROR.search(failed[0]["p_error"])  # busy, so never counted towards the dead-board skip


def test_boards_refused_yesterday_are_crawled_first_whatever_their_slice():
    boards = [board(s) for s in "abcdefghij"] + [Board(ats="lever", slug="z", company="z", api_url="x", board_url="")]
    day = 5
    sliced = crawl.rotate(boards, day)
    out_of_slice = next(b for b in boards if b.ats == "workable" and b not in sliced)
    got = crawl.rotate(boards, day, {out_of_slice.key, "lever:z"})
    assert got[0] == out_of_slice and len(got) == len(sliced) + 1
    assert [b.key for b in got].count("lever:z") == 1


def test_timed_lane_takes_its_longest_unread_boards_not_a_fixed_slice():
    wd = [Board(ats="workday", slug=f"s{i}", company=f"s{i}", api_url="x", board_url="") for i in range(7)]
    others = [board(s) for s in "abcdef"]
    last = {b.key: f"2026-12-2{i}T00:00:00Z" for i, b in enumerate(wd) if i != 3}  # s3 was never read
    got = crawl.oldest_first(others + wd, 5, last)
    picked = [b.slug for b in got if b.ats == "workday"]
    assert picked == ["s3", "s0", "s1", "s2"]  # half of 7 rounded up: never read first, then oldest
    assert [b for b in got if b.ats != "workday"] == crawl.rotate(others, 5)
    # read today, they go to the back tomorrow, so the other sites get their turn
    last.update({f"workday:{s}": "2026-12-30T00:00:00Z" for s in picked})
    assert [b.slug for b in crawl.oldest_first(wd, 6, last) if b.ats == "workday"][:3] == ["s4", "s5", "s6"]


def workday_site(slug: str, dc: str = "wd1") -> Board:
    return Board(ats="workday", slug=slug, company=slug, api_url=f"https://x.{dc}.myworkdayjobs.com/wday/cxs/x/y/jobs", board_url="")


def test_big_us_workday_sites_get_three_of_four_turns_in_every_data_center(monkeypatch):
    big = [workday_site(f"big{i}-{dc}", dc) for dc in ("wd1", "wd5") for i in range(6)]
    small = [workday_site(f"small{i}-{dc}", dc) for dc in ("wd1", "wd5") for i in range(6, 12)]
    monkeypatch.setattr(crawl, "WORKDAY_FIRST", frozenset(b.key for b in big))
    got = crawl.oldest_first(small + big, 5, {})
    for dc in ("wd1", "wd5"):
        mine = [b.slug[:3] for b in got if crawl.data_center(b) == dc]
        assert mine[:8] == ["big", "big", "big", "sma", "big", "big", "big", "sma"]
    assert sum(b in big for b in got) == 12 and sum(b in small for b in got) == 6  # every big one, half of the rest
    # a big site read yesterday goes behind the ones not read since
    last = {b.key: "2027-01-01T00:00:00Z" for b in big[:2]} | {b.key: "2026-12-25T00:00:00Z" for b in big[2:]}
    assert [b.slug[:4] for b in crawl.oldest_first(big[:6], 5, last)] == ["big2", "big3", "big4", "big5", "big0", "big1"]


def test_every_first_site_is_a_known_workday_board():
    known = {b.key for b in crawl.load_boards(crawl.OWN_SEEDS / "workday.csv", None)}
    assert len(crawl.WORKDAY_FIRST) > 100 and crawl.WORKDAY_FIRST <= known


def test_host_that_keeps_refusing_gets_longer_pauses_and_one_answer_resets_them():
    async def go():
        http = client(lambda req: httpx.Response(200))
        now = asyncio.get_running_loop().time
        pauses = []
        for _ in range(5):
            http._on_429("h", None)
            http._on_429("h", None)  # a second request already on its way: same pause, not a longer one
            pauses.append(round(http._cooldown_until["h"] - now()))
            http._cooldown_until["h"] = 0
        assert pauses == [30, 60, 120, 240, 240]
        http._on_success("h")
        http._on_429("h", None)
        assert round(http._cooldown_until["h"] - now()) == 30 and http.answered["h"] == 1
        await http.close()

    asyncio.run(go())


def test_first_refusal_of_a_host_is_kept_for_the_run_log(monkeypatch):
    async def instant(_s):
        return None
    monkeypatch.setattr(asyncio, "sleep", instant)
    n = []

    def handler(req):
        n.append(1)
        return httpx.Response(429, headers={"Retry-After": str(3600 * len(n))}) if len(n) in (2, 3) else httpx.Response(200, json={})

    async def go():
        http = client(handler)
        for _ in range(2):
            await http.get_json("https://api.lever.co/v0/postings/x")
        assert http.first_refusal == {"api.lever.co": {"after_answers": 1, "retry_after": "7200"}}
        await http.close()

    asyncio.run(go())
