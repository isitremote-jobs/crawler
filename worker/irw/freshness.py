"""Freshness alarm: fail loudly when the job data goes stale.

    uv run python -m irw.freshness            # print the report, exit 1 if unhealthy
    uv run python -m irw.freshness --github   # also open/update/close the "Freshness alarm" issue (gh CLI)

Reads only aggregates, from the public ``crawl_health()`` RPC (publishable key). Checks:
- no board crawled successfully in STALE_HOURS,
- open jobs down more than DROP_PCT since the previous day's crawl (snapshots in crawl_runs.stats),
- last crawl's board error rate above ERROR_RATE_MAX, or ERROR_RATE_SPIKE x the usual rate,
- an ATS with every board failing in the last crawl.
With --github: one issue titled "Freshness alarm" is opened when unhealthy, its body refreshed while it stays
unhealthy, and closed with a comment once healthy. Telegram gets a message only when the issue opens or closes, and
only if TELEGRAM_BOT_TOKEN and TELEGRAM_OWNER_CHAT are set (prints a dry run otherwise). With --redispatch, a stale
crawl with no crawl run queued or running starts crawl.yml once (GitHub sometimes drops scheduled runs).
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import httpx

from irw.crawl import load_env

TITLE = "Freshness alarm"
STALE_HOURS = 30
DROP_PCT = 20
DROP_MIN_BASE = 1000  # skip the drop check until there is a real day-ago count (first day, tiny tests)
ERROR_RATE_MAX = 0.25
ERROR_RATE_SPIKE = 3.0
ERROR_RATE_FLOOR = 0.10  # a spike only counts above this rate
RUN_MIN_BOARDS = 200  # manual sample runs (--limit 50) are too small to judge an error rate
ATS_MIN_FAILED = 20
HEALTH_RETRY_WAITS = (15, 45, 90)  # 20 Dec: a D1 overload gave /health one 500 and failed the check; wait it out
REDISPATCH_GAP_HOURS = 12
DAY_GAP_HOURS = 18  # "the previous day's crawl": daily runs, allowing for a late or re-run crawl


def _hours_since(ts: str | None, now: datetime) -> float | None:
    if not ts:
        return None
    return (now - datetime.fromisoformat(ts.replace("Z", "+00:00"))).total_seconds() / 3600


def _rate(r: dict[str, Any]) -> float | None:
    ok, failed = int(r.get("boards_ok") or 0), int(r.get("boards_failed") or 0)
    return failed / (ok + failed) if ok + failed >= RUN_MIN_BOARDS else None


def open_day_before(runs: list[dict[str, Any]]) -> int | None:
    """Open jobs recorded after the newest crawl that started at least DAY_GAP_HOURS before the latest one."""
    snaps = [r for r in runs if r.get("open_jobs") is not None and r.get("started_at")]
    if not snaps:
        return None
    latest = datetime.fromisoformat(snaps[0]["started_at"].replace("Z", "+00:00"))
    for r in snaps[1:]:
        if (latest - datetime.fromisoformat(r["started_at"].replace("Z", "+00:00"))).total_seconds() >= DAY_GAP_HOURS * 3600:
            return int(r["open_jobs"])
    return None


def evaluate(h: dict[str, Any], now: datetime | None = None) -> list[str]:
    """Problems found in a crawl_health() answer; [] means healthy."""
    now = now or datetime.now(UTC)
    problems: list[str] = []
    boards, jobs, runs = h.get("boards") or {}, h.get("jobs") or {}, h.get("runs") or []

    age = _hours_since(boards.get("last_ok_at"), now)
    if age is None or age > STALE_HOURS:
        problems.append("No board crawled successfully yet." if age is None else
                        f"No board crawled successfully in {age:.0f} h (limit {STALE_HOURS} h).")

    open_now, open_before = int(jobs.get("open") or 0), open_day_before(runs)
    if open_before and open_before >= DROP_MIN_BASE and open_now < open_before * (1 - DROP_PCT / 100):
        problems.append(f"Open jobs fell {100 * (1 - open_now / open_before):.0f}% since the previous day's crawl "
                        f"({open_before:,} → {open_now:,}, limit {DROP_PCT}%).")

    judged = [(r, _rate(r)) for r in runs]
    judged = [(r, x) for r, x in judged if x is not None]
    if judged:
        last, rate = judged[0]
        base = statistics.median([x for _, x in judged[1:]]) if len(judged) > 1 else None
        if rate > ERROR_RATE_MAX:
            problems.append(f"Last crawl failed on {rate:.0%} of boards (limit {ERROR_RATE_MAX:.0%}).")
        elif base is not None and rate > ERROR_RATE_FLOOR and rate > base * ERROR_RATE_SPIKE:
            problems.append(f"Last crawl failed on {rate:.0%} of boards, {rate / max(base, 1e-9):.1f}x the usual "
                            f"{base:.1%}.")
        for ats, v in sorted((last.get("by_ats") or {}).items()):
            if int(v.get("ok") or 0) == 0 and int(v.get("failed") or 0) >= ATS_MIN_FAILED:
                problems.append(f"{ats}: every board failed in the last crawl ({v['failed']} failed).")
    return problems


def report(h: dict[str, Any], problems: list[str], now: datetime | None = None) -> str:
    now = now or datetime.now(UTC)
    b, j, runs = h.get("boards") or {}, h.get("jobs") or {}, h.get("runs") or []
    age = _hours_since(b.get("last_ok_at"), now)
    lines = ["**Unhealthy**" if problems else "**Healthy**", ""]
    lines += [f"- {p}" for p in problems] + ([""] if problems else [])
    lines += [
        "| | |", "|---|---|",
        f"| Last successful board crawl | {b.get('last_ok_at') or 'never'}{f' ({age:.1f} h ago)' if age is not None else ''} |",
        f"| Boards OK in 30 h / 7 d / total | {b.get('ok_30h', 0):,} / {b.get('ok_7d', 0):,} / {b.get('total', 0):,} |",
        f"| Boards with recent failures | {b.get('failing', 0):,} |",
        f"| Open jobs now / previous day | {j.get('open') or 0:,} / {f'{prev:,}' if (prev := open_day_before(runs)) else '–'} |",
        f"| Jobs closed in 24 h | {j.get('closed_24h') or 0:,} |",
    ]
    if runs:
        lines += ["", "| Crawl started | Boards OK | Failed | Error rate |", "|---|---|---|---|"]
        for r in runs[:5]:
            ok, failed = int(r.get("boards_ok") or 0), int(r.get("boards_failed") or 0)
            rate = f"{failed / (ok + failed):.1%}" if ok + failed else "–"
            lines.append(f"| {r.get('started_at', '')[:16]} | {ok:,} | {failed:,} | {rate} |")
    lines += ["", f"Checked {now.isoformat(timespec='minutes')} by `.github/workflows/freshness.yml`."]
    return "\n".join(lines)


def with_retries(call: Callable[[], httpx.Response], waits: tuple[float, ...] = HEALTH_RETRY_WAITS,
                 sleep: Callable[[float], None] = time.sleep) -> httpx.Response:
    """Run call(); on a network error, 429 or 5xx, wait and try again. Other errors (4xx) fail at once."""
    for wait in (*waits, None):
        try:
            r = call()
            if r.status_code != 429 and r.status_code < 500:
                r.raise_for_status()
                return r
            if wait is None:
                r.raise_for_status()
            problem = f"HTTP {r.status_code}"
        except httpx.TransportError as e:
            if wait is None:
                raise
            problem = type(e).__name__
        print(f"health check got {problem}; retrying in {wait:g} s", file=sys.stderr)
        sleep(wait)
    raise AssertionError("unreachable")


def fetch_health(env: dict[str, str]) -> dict[str, Any]:
    if env.get("INGEST_URL"):  # 18 Dec 2026: the catalog lives in D1; same aggregates from ingest/worker.js
        url = env["INGEST_URL"].rstrip("/") + "/health"
        return with_retries(lambda: httpx.get(url, timeout=60)).json()
    key = env["SUPABASE_PUBLISHABLE_KEY"]
    url = env["SUPABASE_URL"].rstrip("/") + "/rest/v1/rpc/crawl_health"
    return with_retries(lambda: httpx.post(url, json={}, timeout=60,
                                           headers={"apikey": key, "Authorization": f"Bearer {key}"})).json()


# ------------------------------------------------------------------ side effects (GitHub issue, Telegram, re-run)
def gh(*args: str, stdin: str | None = None) -> str:
    return subprocess.run(["gh", *args], input=stdin, capture_output=True, text=True, check=True).stdout


def open_issue() -> int | None:
    rows = json.loads(gh("issue", "list", "--state", "open", "--search", f'"{TITLE}" in:title', "--json", "number,title"))
    return next((r["number"] for r in rows if r["title"] == TITLE), None)


def telegram(text: str) -> None:
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_OWNER_CHAT")
    if not (token and chat):
        print(f"[telegram dry run: set TELEGRAM_BOT_TOKEN and TELEGRAM_OWNER_CHAT]\n{text}")
        return
    try:
        httpx.post(f"https://api.telegram.org/bot{token}/sendMessage", timeout=20,
                   json={"chat_id": chat, "text": text, "disable_web_page_preview": True}).raise_for_status()
    except httpx.HTTPError as exc:  # a chat outage must not hide the alarm itself
        print(f"telegram failed: {type(exc).__name__}", file=sys.stderr)


def sync_issue(problems: list[str], body: str) -> str:
    """Open, refresh or close the one alarm issue. Returns what happened."""
    number = open_issue()
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if problems and number is None:
        url = gh("issue", "create", "--title", TITLE, "--body-file", "-", stdin=body).strip()
        telegram("IsItRemote freshness alarm\n" + "\n".join(f"- {p}" for p in problems) + f"\n{url}")
        return f"opened {url}"
    if problems:
        gh("issue", "edit", str(number), "--body-file", "-", stdin=body)
        return f"updated #{number}"
    if number is not None:
        gh("issue", "comment", str(number), "--body-file", "-", stdin="Healthy again.\n\n" + body)
        gh("issue", "close", str(number))
        telegram(f"IsItRemote freshness alarm resolved: data is fresh again. https://github.com/{repo}/issues/{number}")
        return f"closed #{number}"
    return "healthy, no issue"


def redispatch_crawl(now: datetime | None = None) -> str:
    """Start crawl.yml at most once per REDISPATCH_GAP_HOURS: a crawl that keeps failing must not loop."""
    now = now or datetime.now(UTC)
    runs = json.loads(gh("run", "list", "--workflow", "crawl.yml", "--limit", "5", "--json", "status,createdAt"))
    if any(r["status"] != "completed" for r in runs):
        return "crawl already queued or running"
    recent = [r for r in runs if (_hours_since(r["createdAt"], now) or 1e9) < REDISPATCH_GAP_HOURS]
    if recent:
        return f"not started, a crawl ran {_hours_since(recent[0]['createdAt'], now):.0f} h ago (check its log)"
    gh("workflow", "run", "crawl.yml")
    return "started crawl.yml"


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--github", action="store_true", help="open/update/close the Freshness alarm issue via gh")
    ap.add_argument("--redispatch", action="store_true", help="start crawl.yml when the crawl is stale and idle")
    args = ap.parse_args(argv)
    h = fetch_health(load_env())
    problems = evaluate(h)
    body = report(h, problems)
    if args.redispatch and any(p.startswith("No board crawled") for p in problems):
        body += f"\n\nRe-run: {redispatch_crawl()}."
    print(body)
    if args.github:
        print(sync_issue(problems, body))
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
