"""Find Workday career sites (``<tenant>.wd<N>.myworkdayjobs.com/<site>``) and keep the ones that list jobs.

    uv run python -m irw.discover_workday                  # GitHub job lists (+ Common Crawl), check, write seeds
    uv run python -m irw.discover_workday --no-cc --limit 50

No public list of Workday customers exists. Sources: the big public job lists on GitHub (internships, new grad), which
link straight to Workday job pages and name the company, plus Common Crawl's URL index for *.myworkdayjobs.com (slow
and often answers 504, so it is best effort). Each site gets one listing request (limit 1); a site that answers with
at least one job is written to ``seeds/workday.csv`` in the seed CSV's columns, which crawl.py reads with the main
seed list. Sites already in the file keep their row unless they stopped answering. 20 Dec 2026.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import html
import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

import httpx

from irw.crawl import UA

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "seeds" / "workday.csv"
FIELDS = ["ats", "slug", "company_name", "open_jobs", "board_url", "api_url"]
GITHUB_LISTS = ["SimplifyJobs/Summer2026-Internships", "SimplifyJobs/New-Grad-Positions", "vanshb03/Summer2027-Internships",
                "vanshb03/New-Grad-2027", "speedyapply/2026-SWE-College-Jobs", "SimplifyJobs/Summer2025-Internships"]
CC_INDEXES = 2
SITE_URL = re.compile(r"https?://([a-z0-9-]+)\.(wd\d+)\.myworkdayjobs\.com(?::\d+)?/(?:[a-z]{2}(?:-[A-Za-z]{2})?/)?([A-Za-z0-9_-]+)", re.I)
NOT_SITE = {"wday", "job", "jobs", "login", "details", "robots", "sitemap", "en-us", "apply"}
# Sites for current staff, alumni, agencies or job-feed copies: not for the public, or the same jobs again.
NOT_PUBLIC = re.compile(r"internal|alumni|confidential|private|contractor|conversion|employee|referral|equest|non-?workday|"
                        r"test|sandbox|agency|agencies|executive|staffing|vendor|rehire|associates?only", re.I)


def sites_in(text: str) -> list[tuple[str, str, str]]:
    out = []
    for m in SITE_URL.finditer(text):
        if m.group(3).lower() not in NOT_SITE:
            out.append((m.group(1).lower(), m.group(2).lower(), m.group(3)))
    return out


def row_company(line: str) -> str | None:
    """The company cell of a job-list table row (markdown or HTML), if the row has one."""
    cells = [c.strip() for c in re.split(r"\||</?td>", line) if c.strip()]
    for c in cells[:2]:
        if "↳" in c:
            return None
        name = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", re.sub(r"<[^>]+>", "", c))
        name = html.unescape(name.replace("*", "")).strip(" 🔥🎓🛂🇺🇸🔒")
        if 1 < len(name) < 60 and not name.startswith("http") and not re.search(r"intern|engineer|analyst|new grad|\d{4}", name, re.I):
            return name
    return None


def _gh(args: list[str]) -> str:
    return subprocess.run(["gh", *args], capture_output=True, text=True, check=False).stdout


def from_github(sites: Counter, names: dict[str, Counter]) -> None:
    for repo in GITHUB_LISTS:
        files = [f for f in _gh(["api", f"repos/{repo}/git/trees/HEAD?recursive=1", "-q", '.tree[] | select(.type=="blob") | .path']).split()
                 if f.lower().endswith((".md", ".json"))]
        for f in files:
            try:
                text = httpx.get(f"https://raw.githubusercontent.com/{repo}/HEAD/{f}", timeout=60, follow_redirects=True).text
            except httpx.HTTPError:
                continue
            if f.endswith(".json"):
                try:
                    for it in json.loads(text):
                        for u in [it.get("url", ""), *(it.get("urls") or [])]:
                            for s in sites_in(str(u)):
                                sites[s] += 1
                                if it.get("company_name"):
                                    names[s[0]][str(it["company_name"]).strip()] += 3
                except (ValueError, AttributeError, TypeError):
                    pass
                continue
            for line in text.splitlines():
                found = sites_in(line)
                name = row_company(line) if found else None
                for s in found:
                    sites[s] += 1
                    if name:
                        names[s[0]][name] += 1
        print(f"github {repo}: {len(sites)} sites so far", flush=True)


def from_common_crawl(sites: Counter) -> None:
    try:
        indexes = [x["id"] for x in httpx.get("https://index.commoncrawl.org/collinfo.json", timeout=60).json()[:CC_INDEXES]]
    except (httpx.HTTPError, ValueError) as exc:
        print(f"common crawl unavailable: {exc}"[:200], flush=True)
        return
    with httpx.Client(timeout=180, headers={"User-Agent": UA}) as c:
        for ix in indexes:
            base = f"https://index.commoncrawl.org/{ix}-index"
            try:
                pages = int(c.get(base, params={"url": "*.myworkdayjobs.com", "output": "json", "showNumPages": "true"}).json()["pages"])
            except (httpx.HTTPError, ValueError, KeyError):
                continue
            for p in range(pages):
                for _ in range(3):
                    try:
                        r = c.get(base, params={"url": "*.myworkdayjobs.com", "output": "json", "fl": "url", "page": p})
                        if r.status_code == 200:
                            for line in r.text.splitlines():
                                for s in sites_in(line):
                                    sites[s] += 1
                            break
                    except httpx.HTTPError:
                        pass
            print(f"common crawl {ix}: {len(sites)} sites so far", flush=True)


def pretty(tenant: str) -> str:
    return " ".join(w[:1].upper() + w[1:] for w in re.split(r"[-_]+", tenant) if w) or tenant


async def check(sites: list[tuple[str, str, str]], names: dict[str, str], workers: int) -> list[dict[str, str]]:
    """One listing request per site; rows for the sites that list at least one job (one row per tenant + site)."""
    sem = asyncio.Semaphore(workers)
    rows: list[dict[str, str]] = []
    async with httpx.AsyncClient(timeout=30, headers={"User-Agent": UA, "Content-Type": "application/json", "Accept": "application/json"}) as c:
        async def one(tenant: str, wd: str, site: str) -> None:
            host = f"{tenant}.{wd}.myworkdayjobs.com"
            api = f"https://{host}/wday/cxs/{tenant}/{site}/jobs"
            async with sem:
                try:
                    r = await c.post(api, json={"appliedFacets": {}, "limit": 1, "offset": 0, "searchText": ""})
                    total = int(r.json().get("total") or 0) if r.status_code == 200 else 0
                except (httpx.HTTPError, ValueError, AttributeError):
                    return
                await asyncio.sleep(0.2)
            if total > 0 and not NOT_PUBLIC.search(site):
                rows.append({"ats": "workday", "slug": f"{tenant}/{site}", "company_name": names.get(tenant) or pretty(tenant),
                             "open_jobs": str(total), "board_url": f"https://{host}/{site}", "api_url": api})
        await asyncio.gather(*(one(*s) for s in sites))
    return rows


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Find Workday career sites for the crawl")
    ap.add_argument("--no-cc", action="store_true", help="skip Common Crawl (slow)")
    ap.add_argument("--no-github", action="store_true")
    ap.add_argument("--extra", default="", help="JSON file of [tenant, wdN, site, ...] rows found some other way")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=20)
    args = ap.parse_args(argv)
    sites: Counter = Counter()
    names: dict[str, Counter] = defaultdict(Counter)
    if not args.no_github:
        from_github(sites, names)
    if not args.no_cc:
        from_common_crawl(sites)
    if args.extra:
        for r in json.loads(Path(args.extra).read_text()):
            sites[(str(r[0]).lower(), str(r[1]).lower(), str(r[2]))] += 1
    have: dict[str, dict[str, str]] = {}
    if OUT.exists():
        with OUT.open(newline="") as f:
            have = {row["slug"].lower(): row for row in csv.DictReader(f)}
    # one candidate per tenant + site (case-insensitive), most-linked spelling first
    best: dict[tuple[str, str], tuple[str, str, str]] = {}
    for s, _ in sites.most_common():
        best.setdefault((s[0], s[2].lower()), s)
    cands = list(best.values()) + [(r["slug"].split("/")[0], r["board_url"].split(".")[1], r["slug"].split("/", 1)[1])
                                   for k, r in have.items() if (k.split("/")[0], k.split("/", 1)[1]) not in best]
    if args.limit:
        cands = cands[: args.limit]
    named = {t: c.most_common(1)[0][0] for t, c in names.items()}
    for k, r in have.items():  # a name set by hand in the file wins over the job lists
        named.setdefault(k.split("/")[0], r["company_name"])
        if r["company_name"] and r["company_name"] != pretty(k.split("/")[0]):
            named[k.split("/")[0]] = r["company_name"]
    print(f"checking {len(cands)} sites", flush=True)
    rows = asyncio.run(check(cands, named, args.workers))
    rows.sort(key=lambda r: (-int(r["open_jobs"]), r["slug"]))
    # One site per company: a company's other sites mostly list the same jobs (same requisition ids), and the crawl
    # stores jobs per site, so a second site would show every job twice. The biggest public site wins.
    one: dict[str, dict[str, str]] = {}
    for row in rows:
        one.setdefault(row["slug"].split("/")[0], row)
    rows = list(one.values())
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(json.dumps({"candidates": len(cands), "live_sites": len(rows), "jobs": sum(int(r["open_jobs"]) for r in rows)}))


if __name__ == "__main__":
    sys.exit(main())
