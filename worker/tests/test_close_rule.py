"""Two-miss close rule, worker side: only a complete, successful listing may count as a miss.

The miss counting itself lives in SQL (ingest_batch / finish_board, see supabase/schema.sql). These tests pin down
what the crawler tells the database in each case, so a failed or partial crawl never closes anything.
"""

import asyncio
from typing import Any

import pytest

from irw import crawl
from irw.core.errors import ErrorType, SourceError
from irw.crawl import Stats, crawl_board
from irw.fetchers import Board, BoardResult, Posting, _items

B = Board(ats="greenhouse", slug="acme", company="Acme", api_url="", board_url="")
KEEP = frozenset({0, 1, 2, 3})


class FakeIngest:
    def __init__(self, fail_on: int | None = None) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.fail_on = fail_on  # index of the ingest_batch call that raises

    async def rpc(self, fn: str, body: dict[str, Any]) -> Any:
        self.calls.append((fn, body))
        if fn == "ingest_batch" and self.fail_on is not None and len(self.batches()) - 1 == self.fail_on:
            raise RuntimeError("ingest_batch HTTP 500")
        return {"seen": len(body.get("p_jobs", [])), "closed": 0} if fn == "ingest_batch" else 0

    def batches(self) -> list[dict[str, Any]]:
        return [b for f, b in self.calls if f == "ingest_batch"]

    def names(self) -> list[str]:
        return [f for f, _ in self.calls]


def postings(n: int) -> list[Posting]:
    return [Posting(ext_id=str(i), title="Engineer", url=f"https://x/{i}", location="Remote") for i in range(n)]


def run(monkeypatch: pytest.MonkeyPatch, result: BoardResult | Exception, ing: FakeIngest, chunk: int = 500) -> Stats:
    async def fetch(_http: Any, _b: Board) -> BoardResult:
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setitem(crawl.FETCHERS, "greenhouse", fetch)
    monkeypatch.setattr(crawl, "CHUNK", chunk)
    st = Stats()
    asyncio.run(crawl_board(B, None, ing, st, None, KEEP))  # type: ignore[arg-type]
    return st


def test_failed_fetch_records_failure_and_never_counts_a_miss(monkeypatch):
    ing = FakeIngest()
    st = run(monkeypatch, SourceError(ErrorType.HTTP, "HTTP 503", http_status=503), ing)
    assert ing.names() == ["board_failed"]
    assert st.failed["greenhouse"] == 1 and st.ok["greenhouse"] == 0


def test_complete_single_listing_closes_by_id_set(monkeypatch):
    ing = FakeIngest()
    run(monkeypatch, BoardResult(postings(3), complete=True), ing)
    assert ing.names() == ["ingest_batch"]
    assert ing.batches()[0]["p_complete"] is True


def test_empty_complete_listing_still_counts(monkeypatch):
    """A board that really took every job down: one miss now, closed on the second empty crawl."""
    ing = FakeIngest()
    run(monkeypatch, BoardResult([], complete=True), ing)
    assert ing.batches() == [{"p_board": {"key": "greenhouse:acme", "ats": "greenhouse", "token": "acme"},
                              "p_complete": True, "p_skip_same": True, "p_jobs": []}]


def test_partial_listing_never_counts_a_miss(monkeypatch):
    ing = FakeIngest()
    run(monkeypatch, BoardResult(postings(3), complete=False), ing, chunk=2)
    assert all(b["p_complete"] is False for b in ing.batches())
    assert all(b["p_skip_same"] is False for b in ing.batches())  # a partial listing keeps refreshing last_seen
    assert "finish_board" not in ing.names()
    ing = FakeIngest()
    run(monkeypatch, BoardResult(postings(3), complete=False), ing)
    assert ing.batches()[0]["p_complete"] is False


def test_chunked_listing_closes_once_after_every_chunk(monkeypatch):
    ing = FakeIngest()
    run(monkeypatch, BoardResult(postings(5), complete=True), ing, chunk=2)
    assert ing.names() == ["ingest_batch"] * 3 + ["finish_board"]
    assert all(b["p_complete"] is False for b in ing.batches())  # chunks never close by id set on their own
    # ...but none of them rewrites unchanged jobs, and finish_board gets every id to close the missing ones by
    assert all(b["p_skip_same"] is True for b in ing.batches())
    finish = next(body for f, body in ing.calls if f == "finish_board")
    assert finish["p_ids"] == ["0", "1", "2", "3", "4"]


def test_ingest_failure_mid_board_skips_finish(monkeypatch):
    ing = FakeIngest(fail_on=1)
    st = run(monkeypatch, BoardResult(postings(5), complete=True), ing, chunk=2)
    assert "finish_board" not in ing.names()
    assert st.failed["greenhouse"] == 1


@pytest.mark.parametrize(("data", "key"), [({"error": "not found"}, "jobs"), ("<html>", "jobs"), ({"jobs": None}, "jobs"),
                                           ({"message": "x"}, None), (None, None)])
def test_wrong_shape_is_a_failure_not_an_empty_board(data, key):
    with pytest.raises(SourceError):
        _items(data, key)


def test_right_shape_passes():
    assert _items({"jobs": []}, "jobs") == []
    assert _items([{"id": 1}]) == [{"id": 1}]
