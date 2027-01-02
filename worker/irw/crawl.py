"""Full crawl: every seed board + aggregators → Supabase via the ingest RPCs.

    uv run python -m irw.crawl --limit 300          # quick validation
    uv run python -m irw.crawl                      # everything
    uv run python -m irw.crawl --ats greenhouse,lever --dry-run

Env: INGEST_URL (Cloudflare D1 ingest Worker, ingest/worker.js) or SUPABASE_URL + SUPABASE_PUBLISHABLE_KEY, and
INGEST_SECRET (falls back to worker/.env). INGEST_URL wins: since 18 Dec 2026 the job catalog lives in D1.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import random
import re
import sys
import time
import zlib
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime, timedelta
from itertools import islice
from pathlib import Path
from typing import Any

import httpx

from irw.core.errors import SourceError
from irw.eligibility import COUNTRIES, classify
from irw.facts import country_of, employment_in_text, employment_of, level_of, parse_salary_text, role_of, slugify
from irw.fetchers import AGGREGATORS, FETCHERS, Board, BoardResult, Posting, himalayas, own_apply_link
from irw.sources.http import HttpClient
from irw.us_states import us_states

ROOT = Path(__file__).resolve().parent.parent
SEED = ROOT / "data" / "seed" / "boards.csv"
# Our own seed lists (tracked in the repo), read with the downloaded one: Workday sites found by irw.discover_workday,
# and Amazon (20 Dec 2026). Same columns as boards.csv.
OWN_SEEDS = ROOT / "seeds"
UA = "IsItRemoteBot/0.1 (+https://isitremote.com/bot)"
WP_CODE = {"unknown": 0, "onsite": 1, "hybrid": 2, "remote": 3}
CHUNK = 500  # jobs per RPC call: keeps each call well under PostgREST's statement timeout
# Boards on one shared API host get a few workers; per-subdomain ATSes get more (pacing is per host anyway).
SHARED_HOST = {"greenhouse": 6, "lever": 3, "ashby": 6, "workable": 6, "smartrecruiters": 4, "rippling": 4,
               "amazon": 1}
PER_SUBDOMAIN = 10
# Measured: Workable and Personio answer 429 at ~4 req/s; Personio limits across all *.jobs.personio.de boards.
HOST_GROUPS = {"jobs.personio.de": "personio", "jobs.personio.com": "personio"}
# 20 Dec 2026: Workday rate-limits per data center (wd1, wd5, ...), not per company: on the first crawl from GitHub
# Actions, 20 companies at once got 144 sites refused with 429. Each data center is paced as one host.
WORKDAY_DCS = [f"wd{n}" for n in (*range(1, 13), *range(100, 121), *range(500, 511))]
HOST_GROUPS.update({f"{dc}.myworkdayjobs.com": f"workday-{dc}" for dc in WORKDAY_DCS})
HOST_INTERVALS = {
    "personio": 0.5,
    "boards-api.greenhouse.io": 0.12, "api.ashbyhq.com": 0.15, "apply.workable.com": 1.1, "api.lever.co": 0.25, "api.eu.lever.co": 0.25,
    "api.smartrecruiters.com": 0.2, "api.rippling.com": 0.2, "himalayas.app": 1.0, "remoteok.com": 1.0,
    "www.amazon.jobs": 0.5,
    # 2 Jan 2027: 2 s, was 0.6-1.0. At the old pace wd1 alone refused 706 times in one crawl, and each refusal pauses it.
    **{f"workday-{dc}": 2.0 for dc in WORKDAY_DCS},
}
# Workable's widget API rate-limits hard (429 even at ~1.6 req/s), so its ~3.4k boards are split into slices
# and one slice is crawled per day: every Workable board is refreshed every ROTATE["workable"] days.
ROTATE = {"workable": 3, "workday": 2}
# 20 Dec 2026: Workday sites (1,131 companies, ~430k jobs) are checked every other day: every job seen is written to
# D1 again, and a daily pass would add ~1M rows written a day on top of the ~1.6M today (50M a month are included).
# They also stay out of the quick --hot runs, where their size would crowd out everything else. Amazon is one board.
NOT_HOT = frozenset({"workday", "amazon"})
# Paced per data center, the Workday lane is the slowest; after this many minutes it starts no new site, so the whole
# crawl stays inside the job's 300 minutes. Sites not reached wait for their next turn (every other day).
LANE_MINUTES = {"workday": 150}
# 2 Jan 2027: every Workday data center is its own lane, reading this many sites at once. In one shared lane the sites
# waiting for a paused data center held all the slots, and the others stood still for hours.
PER_DATA_CENTER = 2
# A site already being read when the lane's time is up may take this much longer, then it is dropped until its next turn
# (2 Jan 2027: one site took 45 minutes more on a data center that kept refusing; the whole job must end in 300).
OVERTIME_MINUTES = 45
# Big US employers on Workday, crawled first: FIRST_TURNS of every FIRST_TURNS + 1 turns in a data center are theirs.
WORKDAY_FIRST = frozenset(
    f"workday:{line.strip()}" for line in (Path(__file__).parent / "workday_first.txt").read_text().splitlines()
    if line.strip() and not line.startswith("#"))
FIRST_TURNS = 3
# Hosts where a 429 is not retried on the spot (that burned 4 attempts + ~30 s of backoff per board): the host
# pauses, slows down (sources/http.py), and the board goes to the back of its lane for one more try. A board still
# refused is recorded as busy ("HTTP 429", never counted as dead) and crawled first tomorrow, whatever its slice.
# Workday is not fail-fast: a 429 pauses the data center and the same page is retried, so a big site read halfway
# isn't thrown away; a site still refused goes to the back of its lane (REQUEUE_ATS) and then to tomorrow.
FAIL_FAST_429 = frozenset({"apply.workable.com"})
REQUEUE_ATS = frozenset({"workable", "workday"})
NAME_TO_ISO = {n: c for c, names in COUNTRIES.items() for n in names}
# Dead boards: after SKIP_AFTER straight failures with a "gone" error (404/410/403, bad feed), or SKIP_AFTER_ANY
# straight failures of any other kind, a board is skipped except on Sundays (UTC), when it gets one retry; a success
# resets boards.fail_count. Rate limits (429) and 5xx never count: those boards are alive, just busy.
DEAD_ERROR = re.compile(r"HTTP (?:400|401|403|404|410)\b|bad (?:xml|rss)")
BUSY_ERROR = re.compile(r"HTTP (?:429|5\d\d)\b")
# A Lever 404 recorded on the US host predates the EU fallback (20 Dec 2026): since then a board missing on both hosts
# records the api.eu.lever.co URL, so these are retried until they either work or fail on the EU host too.
LEVER_US_404 = re.compile(r"HTTP 404 for https://api\.lever\.co/")
SKIP_AFTER = 3
SKIP_AFTER_ANY = 7
RETRY_WEEKDAY = 6  # Sunday


def load_env() -> dict[str, str]:
    env = {}
    f = ROOT / ".env"
    if f.exists():
        for line in f.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    for k in ("INGEST_URL", "SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY", "INGEST_SECRET"):
        if os.environ.get(k):
            env[k] = os.environ[k]
    return env


def load_boards(path: Path, own: Path | None = OWN_SEEDS) -> list[Board]:
    """The seed CSV plus our own seed lists (``own``/*.csv); a board key listed twice is crawled once."""
    out = _load_csv(path)
    have = {b.key.lower() for b in out}
    for extra in sorted(own.glob("*.csv")) if own and own.is_dir() else []:
        for b in _load_csv(extra):
            if b.key.lower() not in have:
                have.add(b.key.lower())
                out.append(b)
    return out


def _load_csv(path: Path) -> list[Board]:
    if not path.exists():
        return []
    with path.open(newline="") as f:
        return [
            Board(ats=r["ats"], slug=r["slug"], company=r.get("company_name") or r["slug"], api_url=r.get("api_url") or "",
                  board_url=r.get("board_url") or "", open_jobs=int(r.get("open_jobs") or 0),
                  seed_name=(r.get("company_name") or "").strip())
            for r in csv.DictReader(f) if r.get("ats") in FETCHERS and r.get("api_url")
        ]


def merge_seeds(boards: list[Board], seeds: dict[str, Any]) -> list[Board]:
    """Seed CSV + boards validated by irw.reseed (board_seeds 'ok'), minus seeds it found invalid. Keys compare
    case-insensitively; the CSV row wins."""
    invalid = {k.lower() for k in seeds.get("invalid") or []}
    out = [b for b in boards if b.key.lower() not in invalid]
    have = {b.key.lower() for b in out}
    for r in seeds.get("ok") or []:
        if r.get("ats") not in FETCHERS or not r.get("api_url"):
            continue
        b = Board(ats=r["ats"], slug=r["slug"], company=r.get("company_name") or r["slug"], api_url=r["api_url"],
                  board_url=r.get("board_url") or "", open_jobs=int(r.get("open_jobs") or 0),
                  seed_name=(r.get("company_name") or "").strip())
        if b.key.lower() not in have:
            have.add(b.key.lower())
            out.append(b)
    return out


async def ing_seeds(env: dict[str, str]) -> dict[str, Any]:
    if env.get("INGEST_URL"):
        return {}  # board_seeds stays in Supabase; the D1 crawl uses the seed CSV only
    """board_seeds via the secret-gated seed_boards RPC. Best effort: {} (CSV only) if it can't be read."""
    key = env.get("SUPABASE_PUBLISHABLE_KEY", "")
    try:
        async with httpx.AsyncClient(timeout=60, headers={"apikey": key, "Authorization": f"Bearer {key}"}) as c:
            r = await c.post(env.get("SUPABASE_URL", "").rstrip("/") + "/rest/v1/rpc/seed_boards",
                             json={"p_secret": env.get("INGEST_SECRET", "")})
            r.raise_for_status()
            out = r.json() or {}
            print(f"board_seeds: +{len(out.get('ok') or [])} boards, -{len(out.get('invalid') or [])} invalid", flush=True)
            return out
    except (httpx.HTTPError, ValueError) as exc:
        print(f"could not read board_seeds, seed CSV only: {exc}"[:200], flush=True)
        return {}


def pretty_slug(slug: str) -> str:
    """'bradyplc' → 'Bradyplc', 'acme-corp_uk' → 'Acme Corp Uk' (only when nothing better is known)."""
    words = re.sub(r"[-_]+", " ", slug or "").split()
    return " ".join(w if w.isupper() else w[:1].upper() + w[1:] for w in words) or slug


def company_name(p: Posting, b: Board) -> str:
    """Display name: the ATS payload's name, else the seed's, else the feed title, else the prettified slug."""
    raw = (p.company or "").strip()
    if raw and raw != b.slug:
        return raw[:200]
    return (b.seed_name or p.display_company or pretty_slug(b.slug))[:200]


# Middlemen and reposters (20 Dec 2026). The site promises "the real link, on the company's own site. No reposts,
# no middlemen", so these boards are never fetched: each crawl sends them as an empty, complete listing, and the
# two-miss rule closes the jobs already stored. Himalayas and Remote OK link to their own pages, not the employer's;
# Jobgether, Jobs for Humanity and Weekday repost other companies' jobs under their own name.
RETIRED = {
    "himalayas:all": "apply link goes to himalayas.app",
    "remoteok:all": "apply link goes to remoteok.com",
    "lever:jobgether": "reposts other companies' jobs",
    "smartrecruiters:JobsForHumanity": "reposts other companies' jobs",
    "workable:weekday-1": "posts other companies' jobs as Weekday's clients",
}
# The same reposters under any other board or spelling: company names, compared lowercased without punctuation.
REPOSTERS = frozenset({"jobgether", "jobs for humanity", "jobsforhumanity", "weekday ai"})


def _norm_company(name: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", name.lower()).split())


def retired(b: Board) -> str | None:
    """Why this board is never fetched, or None."""
    if b.key in RETIRED:
        return RETIRED[b.key]
    if _norm_company(b.company) in REPOSTERS or _norm_company(b.seed_name) in REPOSTERS:
        return "reposts other companies' jobs"
    return None


def to_row(p: Posting, b: Board) -> dict[str, Any] | None:
    if not p.ext_id or not p.title or not p.url:
        return None
    if not own_apply_link(p.url) or _norm_company(p.company or "") in REPOSTERS:
        return None
    p.location = str(p.location or "")
    p.description = str(p.description or "")
    p.employment_text = str(p.employment_text or "")
    title = str(p.title).strip()
    e = classify(title=title, location=p.location, description=p.description,
                 workplace_hint="remote" if p.always_remote else p.workplace_hint, remote_hint=p.remote_hint,
                 country_hint=country_of("", p.country_hint))
    allowed: set[str] = set()
    worldwide = e.worldwide
    if p.allowed_hint is not None:  # aggregator lists countries explicitly
        for name in p.allowed_hint:
            code = NAME_TO_ISO.get(name.lower())
            if code:
                allowed.add(code)
        worldwide = not p.allowed_hint
    if e.workplace == "remote" and not allowed and not worldwide:
        allowed = e.allowed()
    # Pay ranges are often the last paragraph (US pay-transparency notes): read the start and the end.
    sal = p.salary or parse_salary_text(p.location) or parse_salary_text(p.description[:4000]) \
        or parse_salary_text(p.description[-6000:] if len(p.description) > 4000 else "")
    if sal and not (0 < (sal.get("salary_min") or 0) <= (sal.get("salary_max") or 0) <= 20_000_000):
        sal = None
    company = (p.company or b.company or "").strip()[:200]  # slug source: unchanged so company slugs stay stable
    name = company_name(p, b)
    return {
        "ext_id": str(p.ext_id)[:200], "title": title[:300], "url": p.url, "location": (p.location or "")[:200],
        "country": country_of(p.location, p.country_hint), "workplace": WP_CODE[e.workplace], "worldwide": worldwide,
        "allowed": sorted(allowed) if e.workplace == "remote" else None,
        "states": us_states(p.location, p.description, allowed) if e.workplace == "remote" and not worldwide else None,
        "level": level_of(title), "role": role_of(title),
        "employment": employment_of(p.employment_text) or employment_of(title) or employment_in_text(p.description),
        **({k: sal.get(k) for k in ("salary_min", "salary_max", "salary_cur", "salary_period")} if sal else {}),
        "visa": e.visa, "posted_at": p.posted_at,
        "company": {"slug": slugify(company) or slugify(b.slug), "name": name, "logo_url": p.company_logo or "",
                    "website": p.company_website or ""},
    }


def append_jsonl(path: str, rows: list[dict[str, Any]]) -> None:
    with open(path, "a") as f:
        f.writelines(json.dumps(r, default=str) + "\n" for r in rows)


def dead_boards(rows: list[dict[str, Any]], today: datetime) -> set[str]:
    """Board keys to skip today, from ``boards`` rows (key, fail_count, last_error)."""
    if today.weekday() == RETRY_WEEKDAY:
        return set()
    out = set()
    for r in rows:
        n, err = int(r.get("fail_count") or 0), str(r.get("last_error") or "")
        if BUSY_ERROR.search(err) or LEVER_US_404.search(err):
            continue
        if (n >= SKIP_AFTER and DEAD_ERROR.search(err)) or n >= SKIP_AFTER_ANY:
            out.add(r["key"])
    return out


def rotate(boards: list[Board], day: int, busy: set[str] | frozenset[str] = frozenset()) -> list[Board]:
    """Today's slice of each ROTATE ats, plus boards refused with a 429 last time (``busy``), those first."""
    def today(b: Board) -> bool:
        return b.ats not in ROTATE or zlib.crc32(b.key.encode()) % ROTATE[b.ats] == day % ROTATE[b.ats]
    carried = [b for b in boards if b.key in busy and b.ats in ROTATE]
    keys = {b.key for b in carried}
    return carried + [b for b in boards if today(b) and b.key not in keys]


def data_center(b: Board) -> str:
    """The Workday data center a board is paced under ("wd5"); "" for any other ats."""
    m = re.search(r"\.(wd\d+)\.myworkdayjobs\.com", b.api_url) if b.ats == "workday" else None
    return m.group(1) if m else ""


def take_turns(first: list[Board], rest: list[Board]) -> list[Board]:
    """FIRST_TURNS of ``first``, then one of ``rest``, and so on, so neither list can keep the other from being read."""
    out: list[Board] = []
    a, b = iter(first), iter(rest)
    while True:
        part = [*islice(a, FIRST_TURNS), *islice(b, 1)]
        if not part:
            return out
        out += part


def oldest_first(boards: list[Board], day: int, last_read: dict[str, str]) -> list[Board]:
    """Like ``rotate``, but an ats with a time limit (LANE_MINUTES) takes its longest-unread boards instead of a fixed
    slice, never-read ones first. 24 Dec 2026: the Workday lane ran out of time every day and its fixed order meant the
    same sites were always the ones left out. 2 Jan 2027: longest-unread alone gave a site with 100 jobs the same turn
    as CVS or Target, so the WORKDAY_FIRST sites are all in every day's list and take turns with 1/ROTATE of the rest,
    data center by data center."""
    timed = [a for a in LANE_MINUTES if a in ROTATE]
    out = [b for b in rotate(boards, day) if b.ats not in timed]
    for ats in timed:
        mine = sorted((b for b in boards if b.ats == ats), key=lambda b: last_read.get(b.key, ""))
        for dc in sorted({data_center(b) for b in mine}):
            here = [b for b in mine if data_center(b) == dc]
            rest = [b for b in here if b.key not in WORKDAY_FIRST]
            out += take_turns([b for b in here if b.key in WORKDAY_FIRST], rest[: -(-len(rest) // ROTATE[ats])])
    return out


async def run_lane(items: list[Board], crawl: Any, concurrency: int, *, requeue: bool) -> None:
    """Crawl one ats's boards ``concurrency`` at a time. With ``requeue``, boards that hit a 429 are tried once more
    after everything else (by then the host has cooled down); a second 429 is recorded as a failure."""
    sem = asyncio.Semaphore(concurrency)
    deferred: list[Board] = []

    async def one(b: Board, defer: list[Board] | None) -> None:
        async with sem:
            await crawl(b, defer)
    await asyncio.gather(*(one(b, deferred if requeue else None) for b in items))
    if deferred:
        await asyncio.gather(*(one(b, None) for b in deferred))


class Ingest:
    def __init__(self, env: dict[str, str], dry_run: bool, concurrency: int = 8) -> None:
        self.dry = dry_run
        self.dump: str | None = None
        self.secret = env.get("INGEST_SECRET", "")
        self.d1 = bool(env.get("INGEST_URL"))
        if self.d1:  # Cloudflare D1 through the ingest Worker: same RPC names and bodies
            self.base = env["INGEST_URL"].rstrip("/") + "/rpc/"
            headers = {"Content-Type": "application/json", "User-Agent": UA}
        else:
            self.base = env.get("SUPABASE_URL", "").rstrip("/") + "/rest/v1/rpc/"
            key = env.get("SUPABASE_PUBLISHABLE_KEY", "")
            headers = {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        self.client = httpx.AsyncClient(timeout=60, headers=headers)
        self.sem = asyncio.Semaphore(concurrency)
        self.errors = 0

    async def rpc(self, fn: str, body: dict[str, Any]) -> Any:
        if self.dry:
            if fn != "ingest_batch":
                return 0
            if self.dump:
                append_jsonl(self.dump, [{"board": body["p_board"]["key"], **j} for j in body.get("p_jobs", [])])
            return {"seen": len(body.get("p_jobs", [])), "new": 0, "closed": 0, "skipped_dupes": 0}
        body = {"p_secret": self.secret, **body}
        async with self.sem:
            for attempt in range(4):
                try:
                    r = await self.client.post(self.base + fn, content=json.dumps(body, default=str))
                    if r.status_code < 300:
                        return r.json() if r.content else None
                    retry = r.status_code >= 500 or r.status_code == 429 or "timeout" in r.text.lower()
                    if not retry or attempt == 3:
                        raise RuntimeError(f"{fn} HTTP {r.status_code}: {r.text[:200]}")
                except httpx.HTTPError as exc:
                    if attempt == 3:
                        raise RuntimeError(f"{fn}: {exc}") from exc
                await asyncio.sleep(2 ** attempt + random.random())
        return None

    async def failing_boards(self) -> list[dict[str, Any]]:
        """boards rows with fail_count >= SKIP_AFTER (public read). Best effort: [] if the table can't be read."""
        if self.d1:
            try:
                return await self.rpc("failing_boards", {"p_min": SKIP_AFTER}) or []
            except RuntimeError as exc:
                print(f"could not read failing boards, crawling all: {exc}"[:200], flush=True)
                return []
        rest = self.base.removesuffix("rpc/") + "boards"
        rows: list[dict[str, Any]] = []
        try:
            while True:
                r = await self.client.get(rest, params={"select": "key,fail_count,last_error", "fail_count": f"gte.{SKIP_AFTER}",
                                                        "order": "id", "offset": len(rows), "limit": 1000})
                r.raise_for_status()
                page = r.json()
                rows += page
                if len(page) < 1000:
                    return rows
        except (httpx.HTTPError, ValueError) as exc:
            print(f"could not read failing boards, crawling all: {exc}"[:200], flush=True)
            return []

    async def last_read(self, ats: set[str]) -> dict[str, str] | None:
        """When each board of ``ats`` was last read successfully (D1 only). None when it cannot be told."""
        if not ats or not self.d1 or self.dry:
            return None
        try:
            got = await self.rpc("last_read", {"p_ats": sorted(ats)})
            return got if isinstance(got, dict) else None
        except RuntimeError as exc:
            print(f"could not read when boards were last read: {exc}"[:200], flush=True)
            return None

    async def busy_boards(self, ats: set[str]) -> set[str]:
        """Keys of boards whose last crawl ended in a 429: crawled today whatever their slice. Best effort."""
        if not ats:
            return set()
        if self.d1:
            try:
                return set(await self.rpc("busy_boards", {"p_ats": sorted(ats)}) or [])
            except RuntimeError as exc:
                print(f"could not read rate-limited boards: {exc}"[:200], flush=True)
                return set()
        rest = self.base.removesuffix("rpc/") + "boards"
        keys: set[str] = set()
        try:
            while True:
                r = await self.client.get(rest, params={"select": "key", "ats": f"in.({','.join(sorted(ats))})",
                                                        "last_error": "like.*HTTP 429*", "order": "id",
                                                        "offset": len(keys), "limit": 1000})
                r.raise_for_status()
                page = [x["key"] for x in r.json()]
                keys.update(page)
                if len(page) < 1000:
                    return keys
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            print(f"could not read rate-limited boards: {exc}"[:200], flush=True)
            return keys

    async def close(self) -> None:
        await self.client.aclose()


def is_rate_limited(exc: BaseException) -> bool:
    return isinstance(exc, SourceError) and exc.http_status == 429


class Stats:
    def __init__(self) -> None:
        self.ok: Counter[str] = Counter()
        self.failed: Counter[str] = Counter()
        self.jobs: Counter[str] = Counter()
        self.remote: Counter[str] = Counter()
        self.new = self.closed = self.dupes = self.stored = self.skipped_onsite = self.dropped = 0
        self.skipped_dead = 0
        self.skipped_time: Counter[str] = Counter()
        self.requeued = 0
        self.carried_over = 0
        self.errors: dict[str, Counter[str]] = defaultdict(Counter)
        self.done = 0

    def summary(self, started: float, http: HttpClient) -> dict[str, Any]:
        return {
            "boards_ok": sum(self.ok.values()), "boards_failed": sum(self.failed.values()), "boards_skipped": self.skipped_dead,
            "requeued_429": self.requeued, "carried_over_429": self.carried_over,
            "not_reached_in_time": dict(self.skipped_time),
            "http_429": dict(http.rate_limited),
            "workday_first_refusal": {h: v for h, v in sorted(http.first_refusal.items()) if h.startswith("workday-")},
            "workday_answers": {h: n for h, n in sorted(http.answered.items()) if h.startswith("workday-")},
            "crawled": sum(self.jobs.values()), "remote": sum(self.remote.values()), "stored": self.stored,
            "not_sent": self.skipped_onsite, "dropped_by_db": self.dropped, "new": self.new,
            "closed": self.closed, "skipped_dupes": self.dupes, "requests": http.request_count,
            "wall_s": round(time.monotonic() - started), "by_ats": {
                a: {"ok": self.ok[a], "failed": self.failed[a], "jobs": self.jobs[a], "remote": self.remote[a]}
                for a in sorted(set(self.ok) | set(self.failed))},
        }


# 18 Dec 2026: the free database (Nano) ran out of CPU holding 122k jobs. 19 Dec: on paid D1 every kind is stored again, still only fresh ones.
# A posting older than this is usually a stale or ghost listing; one with no date is kept.
MAX_AGE_DAYS = 180


def fresh(row: dict[str, Any], now: datetime | None = None) -> bool:
    posted = row.get("posted_at")
    if not posted or not MAX_AGE_DAYS:
        return True
    try:
        when = datetime.fromisoformat(str(posted).replace("Z", "+00:00"))
    except ValueError:
        return True
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return when >= (now or datetime.now(UTC)) - timedelta(days=MAX_AGE_DAYS)


def build_rows(postings: list[Posting], b: Board) -> list[dict[str, Any]]:
    """CPU-bound part (regex classification); runs in a worker process."""
    return [r for r in (to_row(p, b) for p in merge_duplicates(postings)) if r]


POOL: ProcessPoolExecutor | None = None


def merge_duplicates(postings: list[Posting]) -> list[Posting]:
    """Some boards list one posting once per location (Workable): keep one, merge the locations."""
    seen: dict[str, Posting] = {}
    for p in postings:
        key = str(p.ext_id)
        if key in seen:
            if p.location and p.location not in seen[key].location:
                seen[key].location = f"{seen[key].location}; {p.location}".strip("; ")
            continue
        seen[key] = p
    return list(seen.values())


async def crawl_board(b: Board, http: HttpClient, ing: Ingest, st: Stats, agg_pages: int | None,
                      keep: frozenset[int], defer: list[Board] | None = None) -> None:
    """Crawl one board and ingest it. With ``defer``, a 429 parks the board there (no failure recorded)."""
    started = datetime.now(UTC).isoformat()
    try:
        if retired(b):
            res = BoardResult([], complete=True)  # an empty complete listing: its stored jobs close on the second miss
        elif b.ats == "himalayas":
            res = await himalayas(http, b, max_pages=agg_pages)
        else:
            res = await FETCHERS[b.ats](http, b)
        rows = await asyncio.get_running_loop().run_in_executor(POOL, build_rows, res.postings, b)
        kept = [r for r in rows if r["workplace"] in keep and fresh(r)]
        st.skipped_onsite += len(rows) - len(kept)
        st.remote[b.ats] += sum(1 for r in rows if r["workplace"] == 3)
        st.jobs[b.ats] += len(rows)
        rows = kept
    except Exception as exc:  # noqa: BLE001 - one bad board must never stop the crawl
        if defer is not None and is_rate_limited(exc):
            defer.append(b)
            st.requeued += 1
            st.done -= 1  # counted again when it is retried
            return
        st.failed[b.ats] += 1
        st.errors[b.ats][type(exc).__name__ + ":" + str(exc)[:60]] += 1
        try:
            await ing.rpc("board_failed", {"p_key": b.key, "p_ats": b.ats, "p_token": b.slug, "p_error": f"{type(exc).__name__}: {exc}"})
        except Exception:  # noqa: BLE001, S110 - recording the failure is best-effort
            pass
        return
    finally:
        st.done += 1

    chunks = [rows[i:i + CHUNK] for i in range(0, len(rows), CHUNK)] or [[]]
    single = len(chunks) == 1
    board = {"key": b.key, "ats": b.ats, "token": b.slug}
    try:
        for chunk in chunks:
            # A complete listing never rewrites unchanged jobs (D1 bills written rows): a single batch closes the
            # missing ones itself, a big board in several batches closes them below from the full id list.
            out = await ing.rpc("ingest_batch", {"p_board": board, "p_complete": single and res.complete,
                                                 "p_skip_same": res.complete, "p_jobs": chunk})
            if out:
                st.stored += out.get("seen", 0)
                st.dropped += out.get("dropped_onsite", 0)
                st.new += out.get("new", 0)
                st.closed += out.get("closed", 0)
                st.dupes += out.get("skipped_dupes", 0)
        if not single and res.complete:
            ids = [str(r["ext_id"]) for r in rows]
            st.closed += await ing.rpc("finish_board", {"p_key": b.key, "p_since": started, "p_ids": ids}) or 0
    except Exception as exc:  # noqa: BLE001
        st.failed[b.ats] += 1
        st.errors[b.ats]["ingest:" + str(exc)[:80]] += 1
        return
    st.ok[b.ats] += 1


async def run(args: argparse.Namespace) -> dict[str, Any]:
    env = load_env()
    target = env.get("INGEST_URL") or (env.get("SUPABASE_URL") and env.get("SUPABASE_PUBLISHABLE_KEY"))
    if not args.dry_run and not (target and env.get("INGEST_SECRET")):
        sys.exit("missing INGEST_URL (or SUPABASE_URL + SUPABASE_PUBLISHABLE_KEY) / INGEST_SECRET")
    boards: list[Board] = [] if args.only_aggregators else load_boards(Path(args.seed))
    if boards and not args.no_db_seeds and env.get("INGEST_SECRET"):
        boards = merge_seeds(boards, await ing_seeds(env))
    if args.ats:
        wanted = set(args.ats.split(","))
        boards = [b for b in boards if b.ats in wanted]
    if args.max_board_jobs:
        boards = [b for b in boards if b.open_jobs <= args.max_board_jobs]
    if args.hot:
        # Quick run between daily crawls: only the biggest boards (the top 1,000 hold over half of all jobs), so new
        # postings show up within hours and members' instant alerts go out while a job is still fresh.
        boards = sorted((b for b in boards if b.ats not in NOT_HOT), key=lambda b: b.open_jobs, reverse=True)[: args.hot]
    ing = Ingest(env, args.dry_run, concurrency=args.write_concurrency)
    ing.dump = args.dump
    st = Stats()
    if not args.no_rotate and not args.limit and not args.hot:
        busy = await ing.busy_boards({b.ats for b in boards} & set(ROTATE)) if target else set()
        day = datetime.now(UTC).timetuple().tm_yday
        timed = {b.ats for b in boards} & set(ROTATE) & set(LANE_MINUTES)
        last = await ing.last_read(timed) if target else None
        # Without the last-read times (dry run, lookup failed) the fixed slices still apply to every ats.
        boards = rotate(boards, day, busy) if last is None else [
            *(b for b in rotate(boards, day, busy) if b.ats not in timed), *(b for b in oldest_first(boards, day, last) if b.ats in timed)]
        st.carried_over = sum(1 for b in boards if b.key in busy)
    if args.limit:
        random.Random(args.seed_rng).shuffle(boards)
        boards = boards[: args.limit]
    if not args.no_skip and target:
        dead = dead_boards(await ing.failing_boards(), datetime.now(UTC))
        before = len(boards)
        boards = [b for b in boards if b.key not in dead]
        st.skipped_dead = before - len(boards)
        if st.skipped_dead:
            print(f"skipping {st.skipped_dead} dead boards (retried on Sundays; --no-skip to crawl them)", flush=True)
    aggs = [] if args.no_aggregators else [
        Board(ats=a, slug="all", company="", api_url="", board_url="") for a in AGGREGATORS
        if not args.ats or a in args.ats.split(",")
    ]

    http = HttpClient(timeout=30, retries=3, user_agent=UA, min_interval_seconds=0.3, host_intervals=dict(HOST_INTERVALS),
                      host_groups=HOST_GROUPS, max_connections=200, fail_fast_429=FAIL_FAST_429)
    started_at = datetime.now(UTC).isoformat()
    t0 = time.monotonic()
    total = len(boards) + len(aggs)

    async def progress() -> None:
        last = -1
        while True:
            await asyncio.sleep(30)
            if st.done != last:
                last = st.done
                print(f"[{round(time.monotonic() - t0)}s] {st.done}/{total} boards · {sum(st.jobs.values())} jobs · "
                      f"{sum(st.failed.values())} failed · {http.request_count} req", flush=True)

    keep = frozenset(WP_CODE[w] for w in args.keep.split(","))
    by_ats: dict[str, list[Board]] = defaultdict(list)
    for b in boards:
        by_ats[b.ats].append(b)

    async def lane(ats: str, items: list[Board]) -> None:
        budget = (args.lane_minutes or LANE_MINUTES[ats]) if ats in LANE_MINUTES else None

        async def crawl(b: Board, defer: list[Board] | None) -> None:
            if budget and time.monotonic() - t0 > budget * 60:
                st.skipped_time[ats] += 1
                return
            work = crawl_board(b, http, ing, st, args.aggregator_pages, keep, defer)
            if not budget:
                await work
                return
            try:
                await asyncio.wait_for(work, (budget + OVERTIME_MINUTES) * 60 - (time.monotonic() - t0))
            except TimeoutError:
                st.skipped_time[ats] += 1
        if ats == "workday":
            centers: dict[str, list[Board]] = defaultdict(list)
            for b in items:
                centers[data_center(b)].append(b)
            await asyncio.gather(*(run_lane(part, crawl, PER_DATA_CENTER, requeue=True) for part in centers.values()))
            return
        await run_lane(items, crawl, SHARED_HOST.get(ats, PER_SUBDOMAIN), requeue=ats in REQUEUE_ATS)

    ticker = asyncio.create_task(progress())
    try:
        await asyncio.gather(*(lane(a, items) for a, items in by_ats.items()))
        # aggregators last, so their jobs dedupe against what the companies' own boards already gave us
        for b in aggs:
            await crawl_board(b, http, ing, st, args.aggregator_pages, keep)
    finally:
        ticker.cancel()

    summary = st.summary(t0, http)
    summary["errors"] = {a: dict(c.most_common(5)) for a, c in st.errors.items()}
    if not args.dry_run:
        # Log the run first: refresh_facets (purge + view refresh) can hit the statement timeout on a big table, and
        # the facet views are also refreshed hourly by pg_cron, so its failure must not lose the run log.
        try:
            await ing.rpc("log_run", {"p_started": started_at, "p_stats": {k: v for k, v in summary.items() if k != "errors"}})
        except Exception as exc:  # noqa: BLE001
            summary["log_error"] = str(exc)[:200]
        try:
            if not args.hot:  # pg_cron refreshes the counts every 6 h; a quick run doesn't need the heavy purge
                await ing.rpc("refresh_facets", {})
        except Exception as exc:  # noqa: BLE001
            summary["finalize_error"] = str(exc)[:200]
    await http.close()
    await ing.close()
    return summary


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="IsItRemote crawler")
    ap.add_argument("--seed", default=str(SEED))
    ap.add_argument("--limit", type=int, default=0, help="random sample of N seed boards")
    ap.add_argument("--seed-rng", type=int, default=7)
    ap.add_argument("--ats", default="", help="comma list, e.g. greenhouse,lever,himalayas")
    ap.add_argument("--only-aggregators", action="store_true")
    ap.add_argument("--no-aggregators", action="store_true")
    ap.add_argument("--aggregator-pages", type=int, default=0, help="cap Himalayas pages (0 = all)")
    ap.add_argument("--no-rotate", action="store_true", help="crawl every Workable board today instead of one slice")
    ap.add_argument("--no-db-seeds", action="store_true", help="crawl only the seed CSV, not board_seeds")
    ap.add_argument("--no-skip", action="store_true", help="also crawl boards that keep failing (404 etc.)")
    ap.add_argument("--hot", type=int, default=0, help="quick run: only the N boards with the most jobs, no rotation")
    ap.add_argument("--lane-minutes", type=int, default=0, help="short trial: the timed lanes (Workday) start no new site after this many minutes")
    ap.add_argument("--max-board-jobs", type=int, default=0, help="skip seed boards listing more jobs than this")
    ap.add_argument("--keep", default="remote,hybrid,onsite",  # 19 Dec: all three back on paid D1 (dropped 15/18 Dec on free Supabase)
                    help="workplaces to send (comma list of remote,hybrid,onsite,unknown). ingest_batch itself decides "
                         "what to store (on-site/unknown only when private.settings store_onsite='true')")
    # 18 Dec 2026: 60 → 180 days. D1 has the room, and a 4-month-old posting still on the careers page is a real job;
    # job pages show the posting age and the ghost-job risk.
    ap.add_argument("--max-age-days", type=int, default=180, help="skip jobs posted longer ago (0 = keep all)")
    ap.add_argument("--workers", type=int, default=0, help="classification processes (0 = cpu count - 1)")
    ap.add_argument("--write-concurrency", type=int, default=4)  # 8 swamped the free database during peak traffic (14 Dec)
    ap.add_argument("--dry-run", action="store_true", help="fetch and classify, write nothing")
    ap.add_argument("--dump", default=None, help="with --dry-run: append the rows to this JSONL file")
    args = ap.parse_args(argv)
    args.aggregator_pages = args.aggregator_pages or None
    global POOL, MAX_AGE_DAYS
    MAX_AGE_DAYS = args.max_age_days
    POOL = ProcessPoolExecutor(max_workers=args.workers or max(1, (os.cpu_count() or 2) - 1))
    try:
        summary = asyncio.run(run(args))
    finally:
        POOL.shutdown(cancel_futures=True)
    print(json.dumps(summary, indent=2))
    out = os.environ.get("GITHUB_STEP_SUMMARY")
    if out:
        with open(out, "a") as f:
            f.write("## Crawl\n\n```json\n" + json.dumps(summary, indent=2) + "\n```\n")


if __name__ == "__main__":
    main()
