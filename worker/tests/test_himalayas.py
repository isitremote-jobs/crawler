import asyncio

import pytest

import irw.fetchers as f
from irw.core.errors import ErrorType, SourceError

BOARD = f.Board(ats="himalayas", slug="himalayas", company="Himalayas", api_url="", board_url="")


def job(i: int) -> dict:
    return {"guid": f"g{i}", "title": f"Job {i}", "applicationLink": f"https://x/{i}", "companyName": "Acme"}


class FakeHttp:
    """Serves pages in order; `fail` maps a call number to an HTTP status to raise instead."""

    def __init__(self, pages: list[dict], fail: dict[int, int]):
        self.pages, self.fail, self.calls, self.served = pages, fail, 0, 0

    async def get_json(self, url, params=None):
        self.calls += 1
        if self.calls in self.fail:
            raise SourceError(ErrorType.RATE_LIMIT, "HTTP 429", http_status=self.fail[self.calls])
        page = self.pages[self.served]
        self.served += 1
        return page


PAGES = [
    {"jobs": [job(1)], "nextCursor": "c1"},
    {"jobs": [job(2)], "nextCursor": "c2"},
    {"jobs": [job(3)], "nextCursor": None},
]


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    async def instant(_s):
        return None

    monkeypatch.setattr(asyncio, "sleep", instant)


def test_resumes_after_a_429():
    http = FakeHttp(PAGES, fail={2: 429})
    res = asyncio.run(f.himalayas(http, BOARD))
    assert [p.ext_id for p in res.postings] == ["g1", "g2", "g3"]
    assert res.complete


def test_keeps_partial_result_when_429_persists():
    http = FakeHttp(PAGES, fail={2: 429, 3: 429, 4: 429, 5: 429})
    res = asyncio.run(f.himalayas(http, BOARD))
    assert [p.ext_id for p in res.postings] == ["g1"]
    assert not res.complete  # partial: must not close jobs


def test_first_page_failure_still_raises():
    http = FakeHttp(PAGES, fail={1: 500})
    with pytest.raises(SourceError):
        asyncio.run(f.himalayas(http, BOARD))
