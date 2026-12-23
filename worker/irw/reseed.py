"""Reseed: pull the public board lists again, validate boards we don't crawl yet, record them in ``board_seeds``.

    uv run python -m irw.reseed --dry-run --limit 50     # validate a sample, write nothing
    uv run python -m irw.reseed                          # everything new (resumable: rerun to continue)
    uv run python -m irw.reseed --sources yc --max-minutes 60

Sources: storesignalhq/ats-job-boards (CSV, CC BY 4.0), yc-oss companies/hiring.json (company websites: the
homepage, then one careers page, are searched for a supported ATS link), and /check misses (links users checked
that we don't crawl). Each candidate board gets one listing request through the crawler's own fetcher, paced per
ATS host (2 req/s, Workable 1 req/s, Retry-After respected). Results go to ``board_seeds`` (see supabase/schema.sql):
``ok`` boards are crawled daily from then on (crawl.py merges them with the seed CSV), ``invalid`` ones are not
retried for INVALID_RETRY_DAYS, websites without an ATS link for NO_ATS_RETRY_DAYS, errors on the next run.
Every batch is written as it finishes, so an interrupted run loses at most one batch.

Storage: new boards' jobs are projected at the DB's measured bytes per job; once the DB plus everything imported
this run would pass ``--budget-mb`` (default 425 of the 500 MB free tier), further valid boards are recorded as
``held`` (retried next run). Inside each batch, boards with the most remote jobs go first.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import re
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx

from irw.core.errors import ErrorType, SourceError
from irw.crawl import SEED, UA, load_env
from irw.fetchers import FETCHERS, Board
from irw.sources.http import HttpClient

STORESIGNAL_URL = "https://raw.githubusercontent.com/storesignalhq/ats-job-boards/main/boards.csv"
YC_URL = "https://yc-oss.github.io/api/companies/hiring.json"
INVALID_RETRY_DAYS = 180
NO_ATS_RETRY_DAYS = 90
ERROR_GIVE_UP = 3  # an "error" (timeout, 5xx, 429) on this many runs in a row counts as invalid
BUDGET_MB = 425
FREE_TIER_MB = 500
MIN_BYTES_PER_JOB = 700
BATCH = 200

# ≤2 req/s per ATS host, ≤1 req/s for Workable. Per-subdomain ATSes share one slot per ATS.
HOST_GROUPS = {
    "recruitee.com": "recruitee", "teamtailor.com": "teamtailor", "bamboohr.com": "bamboohr", "breezy.hr": "breezy",
    "pinpointhq.com": "pinpoint", "jobs.personio.de": "personio", "jobs.personio.com": "personio",
}
HOST_INTERVALS = {
    "boards-api.greenhouse.io": 0.5, "api.lever.co": 0.5, "api.eu.lever.co": 0.5, "api.ashbyhq.com": 0.5, "apply.workable.com": 1.1,
    "api.smartrecruiters.com": 0.5, "api.rippling.com": 0.5, "recruitee": 0.5, "teamtailor": 0.5, "bamboohr": 0.5,
    "breezy": 0.5, "pinpoint": 0.5, "personio": 0.5,
}
LANE_WORKERS = 2

# ATS link → (ats, slug). Path-based ATSes first; subdomain ones exclude the ATS's own www/app hosts.
_NOT_SLUG = {"www", "app", "api", "jobs", "careers", "embed", "static", "assets", "cdn", "help", "support", "blog",
             "status", "docs", "admin", "login", "my", "go", "info", "mail", "boards", "job-boards", "ats", "apply"}
_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("greenhouse", re.compile(r"(?:boards|job-boards)\.greenhouse\.io/(?:embed/job_board(?:/js)?\?for=)?([A-Za-z0-9_-]+)", re.I)),
    ("greenhouse", re.compile(r"boards-api\.greenhouse\.io/v1/boards/([A-Za-z0-9_-]+)", re.I)),
    ("lever", re.compile(r"jobs\.(?:eu\.)?lever\.co/([A-Za-z0-9_.-]+)", re.I)),
    ("lever", re.compile(r"api\.(?:eu\.)?lever\.co/v0/postings/([A-Za-z0-9_.-]+)", re.I)),
    ("ashby", re.compile(r"jobs\.ashbyhq\.com/([A-Za-z0-9_.%-]+)", re.I)),
    ("ashby", re.compile(r"api\.ashbyhq\.com/posting-api/job-board/([A-Za-z0-9_.%-]+)", re.I)),
    ("workable", re.compile(r"apply\.workable\.com/(?:api/v\d/widget/accounts/)?([A-Za-z0-9_-]+)", re.I)),
    ("smartrecruiters", re.compile(r"(?:jobs|careers)\.smartrecruiters\.com/([A-Za-z0-9_-]+)", re.I)),
    ("rippling", re.compile(r"ats\.rippling\.com/([A-Za-z0-9_-]+)", re.I)),
    ("recruitee", re.compile(r"(?<![\w.-])([a-z0-9][a-z0-9-]*)\.recruitee\.com", re.I)),
    ("teamtailor", re.compile(r"(?<![\w.-])([a-z0-9][a-z0-9-]*)\.teamtailor\.com", re.I)),
    ("personio", re.compile(r"(?<![\w.-])([a-z0-9][a-z0-9-]*)\.jobs\.personio\.(?:de|com)", re.I)),
    ("bamboohr", re.compile(r"(?<![\w.-])([a-z0-9][a-z0-9-]*)\.bamboohr\.com", re.I)),
    ("breezy", re.compile(r"(?<![\w.-])([a-z0-9][a-z0-9-]*)\.breezy\.hr", re.I)),
    ("pinpoint", re.compile(r"(?<![\w.-])([a-z0-9][a-z0-9-]*)\.pinpointhq\.com", re.I)),
]
_CAREERS_LINK = re.compile(r"""href\s*=\s*["']([^"'#]*(?:career|jobs|join-us|joinus|work-with-us|hiring)[^"'#]*)["']""", re.I)


def board_from_url(url: str) -> tuple[str, str] | None:
    """A supported ATS board in a URL or HTML snippet, as (ats, slug); None if there is none."""
    hits = boards_in_text(url)
    return hits[0] if hits else None


def boards_in_text(text: str) -> list[tuple[str, str]]:
    """Every supported ATS board linked in ``text``, most-linked first."""
    c: Counter[tuple[str, str]] = Counter()
    for ats, pat in _PATTERNS:
        for m in pat.finditer(text or ""):
            slug = m.group(1).strip(".")
            if ats == "ashby":
                slug = slug.replace("%20", " ")
            if not slug or slug.lower() in _NOT_SLUG or slug.lower().startswith(("embed", "api")):
                continue
            if ats in ("recruitee", "teamtailor", "personio", "bamboohr", "breezy", "pinpoint"):
                slug = slug.lower()
            c[(ats, slug)] += 1
    return [k for k, _ in c.most_common()]


def make_board(ats: str, slug: str, company: str = "") -> Board:
    """The crawler's Board (same api_url/board_url shapes as the storesignalhq CSV)."""
    urls = {
        "greenhouse": (f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs", f"https://boards.greenhouse.io/{slug}"),
        "lever": (f"https://api.lever.co/v0/postings/{slug}?mode=json", f"https://jobs.lever.co/{slug}"),
        "ashby": (f"https://api.ashbyhq.com/posting-api/job-board/{slug}", f"https://jobs.ashbyhq.com/{slug}"),
        "workable": (f"https://apply.workable.com/api/v1/widget/accounts/{slug}", f"https://apply.workable.com/{slug}/"),
        "smartrecruiters": (f"https://api.smartrecruiters.com/v1/companies/{slug}/postings",
                            f"https://jobs.smartrecruiters.com/{slug}"),
        "rippling": (f"https://api.rippling.com/platform/api/ats/v1/board/{slug}/jobs", f"https://ats.rippling.com/{slug}/jobs"),
        "recruitee": (f"https://{slug}.recruitee.com/api/offers/", f"https://{slug}.recruitee.com/"),
        "teamtailor": (f"https://{slug}.teamtailor.com/jobs.rss", f"https://{slug}.teamtailor.com/jobs"),
        "personio": (f"https://{slug}.jobs.personio.de/xml", f"https://{slug}.jobs.personio.de/"),
        "bamboohr": (f"https://{slug}.bamboohr.com/careers/list", f"https://{slug}.bamboohr.com/careers"),
        "breezy": (f"https://{slug}.breezy.hr/json", f"https://{slug}.breezy.hr/"),
        "pinpoint": (f"https://{slug}.pinpointhq.com/postings.json", f"https://{slug}.pinpointhq.com/"),
    }
    api, board = urls[ats]
    return Board(ats=ats, slug=slug, company=company or slug, api_url=api, board_url=board, seed_name=company)


def norm(key: str) -> str:
    return key.lower()


@dataclass
class Candidate:
    board: Board
    source: str


@dataclass
class Site:
    domain: str
    url: str
    company: str


@dataclass
class Stats:
    t0: float = field(default_factory=time.monotonic)
    candidates: Counter = field(default_factory=Counter)  # per source
    checked: Counter = field(default_factory=Counter)  # per ats
    status: Counter = field(default_factory=Counter)  # (ats, status)
    sites: Counter = field(default_factory=Counter)  # found / no_ats / error
    new_jobs: int = 0
    new_remote: int = 0


def site_domain(url: str) -> str:
    host = (urlparse(url if "//" in url else "https://" + url).hostname or "").lower()
    return host.removeprefix("www.")


async def fetch_text(client: httpx.AsyncClient, url: str) -> str:
    r = await client.get(url)
    r.raise_for_status()
    return r.text[:600_000]


async def detect_site(client: httpx.AsyncClient, site: Site) -> tuple[list[tuple[str, str]], str | None]:
    """ATS boards linked from a company's homepage, else from its first careers link (or /careers): ≤2 requests."""
    try:
        home = await fetch_text(client, site.url)
    except (httpx.HTTPError, ValueError) as exc:
        return [], f"home: {type(exc).__name__}"
    found = boards_in_text(home)
    if found:
        return found, None
    links = [urljoin(site.url, h) for h in _CAREERS_LINK.findall(home)]
    links = [u for u in links if site_domain(u).endswith(site.domain) or board_from_url(u)]
    nxt = links[0] if links else urljoin(site.url, "/careers")
    try:
        return boards_in_text(nxt + " " + await fetch_text(client, nxt)), None
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code < 500 and exc.response.status_code != 429:
            return [], None  # no careers page there: no ATS link to find
        return [], f"careers: HTTP {exc.response.status_code}"
    except (httpx.HTTPError, ValueError) as exc:
        return [], f"careers: {type(exc).__name__}"


def classify_error(exc: BaseException) -> str:
    """invalid (the board isn't there) or error (try again later)."""
    if isinstance(exc, SourceError):
        s = exc.http_status
        if s in (400, 401, 403, 404, 410) or exc.error_type == ErrorType.PARSER:
            return "invalid"
        msg = str(exc).lower()
        if exc.error_type == ErrorType.NETWORK and any(t in msg for t in ("name or service", "nodename", "getaddrinfo",
                                                                          "name resolution", "ssl", "certificate")):
            return "invalid"
        return "error"
    return "error"


def is_remote(p: Any) -> bool:
    if p.always_remote or p.remote_hint or p.workplace_hint == "remote":
        return True
    return "remote" in f"{p.title} {p.location}".lower()


async def validate(http: HttpClient, c: Candidate) -> dict[str, Any]:
    b = c.board
    row: dict[str, Any] = {"key": b.key, "ats": b.ats, "slug": b.slug, "api_url": b.api_url, "board_url": b.board_url,
                           "company_name": b.seed_name, "source": c.source}
    try:
        res = await FETCHERS[b.ats](http, b)
    except Exception as exc:  # noqa: BLE001 - any failure is recorded, never fatal
        return {**row, "status": classify_error(exc), "error": str(exc)[:300]}
    if not res.complete:
        return {**row, "status": "error", "error": "incomplete listing"}
    if b.ats == "smartrecruiters" and not res.postings:  # its API answers any slug with an empty list
        return {**row, "status": "invalid", "error": "empty listing (SmartRecruiters answers 200 for any slug)"}
    names = [p.company for p in res.postings if p.company and p.company != b.slug]
    if names and not row["company_name"]:
        row["company_name"] = Counter(names).most_common(1)[0][0][:200]
    return {**row, "status": "ok", "jobs": len(res.postings), "remote_jobs": sum(map(is_remote, res.postings))}


class Db:
    def __init__(self, env: dict[str, str], dry: bool) -> None:
        self.dry = dry
        self.secret = env.get("INGEST_SECRET", "")
        self.base = env.get("SUPABASE_URL", "").rstrip("/") + "/rest/v1/rpc/"
        key = env.get("SUPABASE_PUBLISHABLE_KEY", "")
        self.client = httpx.AsyncClient(timeout=120, headers={"apikey": key, "Authorization": f"Bearer {key}",
                                                              "Content-Type": "application/json"})

    async def rpc(self, fn: str, body: dict[str, Any] | None = None) -> Any:
        for attempt in range(4):
            try:
                r = await self.client.post(self.base + fn, content=json.dumps({"p_secret": self.secret, **(body or {})}))
                if r.status_code < 300:
                    return r.json() if r.content else None
                if r.status_code < 500 or attempt == 3:
                    raise RuntimeError(f"{fn} HTTP {r.status_code}: {r.text[:200]}")
            except httpx.HTTPError as exc:
                if attempt == 3:
                    raise RuntimeError(f"{fn}: {exc}") from exc
            await asyncio.sleep(2 ** attempt)
        return None

    async def record(self, rows: list[dict[str, Any]]) -> None:
        if rows and not self.dry:
            for i in range(0, len(rows), 500):
                await self.rpc("seed_record", {"p_rows": rows[i:i + 500]})


def due(seed: dict[str, Any] | None, now: datetime) -> bool:
    """Whether a candidate should be checked now, given its board_seeds row."""
    if seed is None:
        return True
    st = seed["status"]
    age = now - datetime.fromisoformat(seed["checked_at"])
    if seed["key"].startswith("site:") and st != "error":  # company websites: look again for a new ATS now and then
        return age > timedelta(days=NO_ATS_RETRY_DAYS)
    if st == "ok":
        return False
    if st == "invalid":
        return age > timedelta(days=INVALID_RETRY_DAYS)
    if st == "no_ats":
        return age > timedelta(days=NO_ATS_RETRY_DAYS)
    return True  # error, held


def load_storesignal(path: Path) -> list[Candidate]:
    out = []
    with path.open(newline="") as f:
        for r in csv.DictReader(f):
            if r.get("ats") in FETCHERS and r.get("api_url") and r.get("slug"):
                name = (r.get("company_name") or "").strip()
                out.append(Candidate(Board(ats=r["ats"], slug=r["slug"], company=name or r["slug"], api_url=r["api_url"],
                                           board_url=r.get("board_url") or "", open_jobs=int(r.get("open_jobs") or 0),
                                           seed_name=name), "storesignalhq"))
    return out


def load_yc(raw: str) -> list[Site]:
    out, seen = [], set()
    for c in json.loads(raw):
        url = (c.get("website") or "").strip()
        d = site_domain(url)
        if not d or d in seen or c.get("status") not in ("Active", "Public"):
            continue
        seen.add(d)
        out.append(Site(domain=d, url=url if "//" in url else "https://" + url, company=(c.get("name") or "")[:200]))
    return out


async def run(args: argparse.Namespace) -> dict[str, Any]:
    env = load_env()
    if not (env.get("SUPABASE_URL") and env.get("SUPABASE_PUBLISHABLE_KEY") and env.get("INGEST_SECRET")):
        sys.exit("missing SUPABASE_URL / SUPABASE_PUBLISHABLE_KEY / INGEST_SECRET")
    db = Db(env, args.dry_run)
    st = Stats()
    now = datetime.now(UTC)
    deadline = time.monotonic() + args.max_minutes * 60 if args.max_minutes else None
    sources = set(args.sources.split(","))

    known = await db.rpc("seed_known")
    crawled = {norm(k) for k in known["boards"]}
    seeds = {norm(s["key"]): s for s in known["seeds"]}
    db_bytes0 = int(known["db_bytes"])
    per_job = max(MIN_BYTES_PER_JOB, int(known["jobs_bytes"]) // max(1, int(known["jobs"])))
    budget = args.budget_mb * 1048576
    print(f"DB {db_bytes0 / 1048576:.0f} MB, {known['jobs']} jobs, {per_job} B/job, budget {args.budget_mb} MB; "
          f"{len(crawled)} crawled boards, {len(seeds)} seeds", flush=True)

    web = httpx.AsyncClient(timeout=15, follow_redirects=True, headers={"User-Agent": UA, "Accept": "text/html,*/*"},
                            limits=httpx.Limits(max_connections=32))
    queue: dict[str, Candidate] = {}

    def offer(c: Candidate) -> None:
        k = norm(c.board.key)
        if k in crawled or k in queue or not due(seeds.get(k), now):
            return
        queue[k] = c
        st.candidates[c.source] += 1

    if "storesignalhq" in sources:
        for c in args.storesignal_rows:
            offer(c)

    if "misses" in sources:
        for url in known.get("misses") or []:
            if hit := board_from_url(url):
                offer(Candidate(make_board(*hit), "check-miss"))

    if "yc" in sources:
        r = await web.get(args.yc_url)
        r.raise_for_status()
        sites = [s for s in load_yc(r.text) if due(seeds.get(norm("site:" + s.domain)), now)]
        if args.limit:
            sites = sites[: args.limit]
        print(f"yc-oss: {len(sites)} company sites to check", flush=True)
        sem = asyncio.Semaphore(16)
        site_rows: list[dict[str, Any]] = []

        async def one(s: Site) -> None:
            async with sem:
                found, err = await detect_site(web, s)
            supported = [(a, sl) for a, sl in found if a in FETCHERS]
            status = "ok" if supported else ("error" if err else "no_ats")
            st.sites["found" if supported else status] += 1
            first = supported[0] if supported else None
            site_rows.append({"key": "site:" + s.domain, "ats": "site", "slug": s.domain, "board_url": s.url,
                              "company_name": s.company, "source": "yc-oss", "status": status, "error": err,
                              "api_url": f"{first[0]}:{first[1]}" if first else ""})
            for a, sl in supported[:2]:
                offer(Candidate(make_board(a, sl, s.company), "yc-oss"))
        await asyncio.gather(*(one(s) for s in sites))
        # site rows: a found site is recorded as 'ok' only to mark it checked; boards themselves are validated below
        await db.record(site_rows)

    cands = list(queue.values())
    if args.limit:
        cands = cands[: args.limit] if "yc" not in sources else cands
    print(f"{len(cands)} candidate boards to validate: {dict(st.candidates)}", flush=True)

    http = HttpClient(timeout=20, retries=2, user_agent=UA, min_interval_seconds=0.5, host_intervals=dict(HOST_INTERVALS),
                      host_groups=HOST_GROUPS, max_connections=64)
    spent = 0
    stop = False
    try:
        for i in range(0, len(cands), args.batch):
            if deadline and time.monotonic() > deadline:
                print("time limit reached; rerun to continue", flush=True)
                stop = True
                break
            batch = cands[i:i + args.batch]
            lanes: dict[str, list[Candidate]] = {}
            for c in batch:
                lanes.setdefault(c.board.ats, []).append(c)
            rows: list[dict[str, Any]] = []

            async def lane(items: list[Candidate], rows: list[dict[str, Any]] = rows) -> None:
                sem = asyncio.Semaphore(LANE_WORKERS)

                async def go(c: Candidate) -> None:
                    async with sem:
                        rows.append(await validate(http, c))
                await asyncio.gather(*(go(c) for c in items))
            await asyncio.gather(*(lane(v) for v in lanes.values()))

            # storage budget: most remote jobs first inside the batch
            rows.sort(key=lambda r: (r["status"] != "ok", -(r.get("remote_jobs") or 0), -(r.get("jobs") or 0)))
            for r in rows:
                prev = seeds.get(norm(r["key"]))
                if r["status"] == "error" and prev and prev["status"] == "error" and prev.get("checks", 0) + 1 >= ERROR_GIVE_UP:
                    r["status"] = "invalid"
                if r["status"] == "ok":
                    cost = (r.get("jobs") or 0) * per_job
                    if db_bytes0 + spent + cost > budget:
                        r["status"] = "held"
                    else:
                        spent += cost
                        st.new_jobs += r.get("jobs") or 0
                        st.new_remote += r.get("remote_jobs") or 0
                st.checked[r["ats"]] += 1
                st.status[(r["ats"], r["status"])] += 1
            await db.record(rows)
            print(f"[{round(time.monotonic() - st.t0)}s] {min(i + args.batch, len(cands))}/{len(cands)} · "
                  f"{sum(v for (a, s), v in st.status.items() if s == 'ok')} ok · {http.request_count} req", flush=True)
    finally:
        await http.close()
        await web.aclose()
        await db.client.aclose()

    after = db_bytes0 if args.dry_run else int((await Db(env, False).rpc("seed_known"))["db_bytes"])
    by_ats: dict[str, dict[str, int]] = {}
    for (a, s), v in sorted(st.status.items()):
        by_ats.setdefault(a, {})[s] = v
    return {
        "dry_run": args.dry_run, "finished": not stop, "minutes": round((time.monotonic() - st.t0) / 60, 1),
        "candidates": dict(st.candidates), "sites": dict(st.sites), "by_ats": by_ats,
        "new_boards_jobs": st.new_jobs, "new_boards_remote_jobs": st.new_remote,
        "db_mb_before": round(db_bytes0 / 1048576, 1), "db_mb_after": round(after / 1048576, 1),
        "projected_db_mb": round((after + spent) / 1048576, 1), "budget_mb": args.budget_mb, "free_tier_mb": FREE_TIER_MB,
        "bytes_per_job": per_job,
    }


def markdown(s: dict[str, Any]) -> str:
    lines = ["## Reseed", "", f"Candidates: {s['candidates']} · company sites: {s['sites']}", "",
             "| ATS | ok | invalid | error | held |", "|---|---|---|---|---|"]
    for a, c in s["by_ats"].items():
        lines.append(f"| {a} | {c.get('ok', 0)} | {c.get('invalid', 0)} | {c.get('error', 0)} | {c.get('held', 0)} |")
    lines += ["", f"New boards list {s['new_boards_jobs']} jobs ({s['new_boards_remote_jobs']} remote).",
              f"DB {s['db_mb_before']} → {s['db_mb_after']} MB; projected after crawling the new boards "
              f"{s['projected_db_mb']} MB (budget {s['budget_mb']} of {s['free_tier_mb']} MB).",
              "" if s["finished"] else "Stopped at the time limit: the next run continues."]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Validate new seed boards into board_seeds")
    ap.add_argument("--sources", default="storesignalhq,yc,misses", help="comma list: storesignalhq,yc,misses")
    ap.add_argument("--storesignal", default=str(SEED), help="storesignalhq CSV (downloaded when missing)")
    ap.add_argument("--yc-url", default=YC_URL)
    ap.add_argument("--limit", type=int, default=0, help="only the first N candidates (yc: N company sites)")
    ap.add_argument("--batch", type=int, default=BATCH)
    ap.add_argument("--budget-mb", type=int, default=BUDGET_MB)
    ap.add_argument("--max-minutes", type=float, default=0, help="stop starting new batches after this long")
    ap.add_argument("--dry-run", action="store_true", help="validate, write nothing")
    args = ap.parse_args(argv)
    args.storesignal_rows = []
    if "storesignalhq" in args.sources.split(","):
        path = Path(args.storesignal)
        if not path.exists():
            r = httpx.get(STORESIGNAL_URL, timeout=60, follow_redirects=True)
            r.raise_for_status()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(r.content)
        args.storesignal_rows = load_storesignal(path)
    summary = asyncio.run(run(args))
    print(json.dumps(summary, indent=2))
    out = os.environ.get("GITHUB_STEP_SUMMARY")
    if out:
        with open(out, "a") as f:
            f.write(markdown(summary))


if __name__ == "__main__":
    main()
