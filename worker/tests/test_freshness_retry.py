import httpx
import pytest

from irw.freshness import with_retries

REQ = httpx.Request("GET", "https://ingest.example/health")


def calls(*results):
    """A call() that returns or raises the given results in order, and counts how often it ran."""
    seq = list(results)

    def call():
        call.n += 1
        r = seq.pop(0)
        if isinstance(r, Exception):
            raise r
        return httpx.Response(r, json={"ok": True}, request=REQ)

    call.n = 0
    return call


def test_retries_a_500_then_succeeds():
    waits = []
    call = calls(500, httpx.ConnectTimeout("slow", request=REQ), 200)
    assert with_retries(call, waits=(1, 2, 3), sleep=waits.append).json() == {"ok": True}
    assert call.n == 3 and waits == [1, 2]


def test_gives_up_after_the_last_wait():
    waits = []
    call = calls(503, 500, 502)
    with pytest.raises(httpx.HTTPStatusError):
        with_retries(call, waits=(1, 2), sleep=waits.append)
    assert call.n == 3 and waits == [1, 2]


def test_network_error_on_last_try_is_raised():
    call = calls(httpx.ConnectError("down", request=REQ))
    with pytest.raises(httpx.ConnectError):
        with_retries(call, waits=(), sleep=lambda s: None)


def test_client_error_fails_at_once():
    call = calls(404, 200)
    with pytest.raises(httpx.HTTPStatusError):
        with_retries(call, waits=(1, 2), sleep=lambda s: None)
    assert call.n == 1
