"""Crawl a random sample of seed boards and report what IsItRemote would show.

    uv run python -m irw.sample --boards 120 --country IN

Seed: data/seed/boards.csv from github.com/storesignalhq/ats-job-boards (CC BY 4.0).
Only reads public posting APIs; 2 concurrent requests per host via HttpClient pacing.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import random
import re
import time
from collections import Counter
from pathlib import Path

from irw.core.models import SourceInstance
from irw.eligibility import classify
from irw.sources.http import HttpClient
from irw.sources.registry import build_adapters

SEED = Path(__file__).resolve().parent.parent / "data" / "seed" / "boards.csv"
SUPPORTED = {"greenhouse", "ashby", "lever", "workable", "recruitee", "smartrecruiters"}
UA = "IsItRemoteBot/0.1 (+https://isitremote.com/bot; job board indexing public posting APIs)"
TAG = re.compile(r"<[^>]+>")


def strip_html(s: str) -> str:
    return re.sub(r"\s+", " ", TAG.sub(" ", s or "")).strip()


def structured_hints(ats: str, raw: dict) -> tuple[str | None, bool | None]:
    if ats in {"ashby", "lever"}:
        hint = raw.get("workplaceType")
        if ats == "ashby" and raw.get("isRemote") is True and not hint:
            return "remote", True
        return (str(hint) if hint else None), None
    if ats == "workable":
        t = raw.get("telecommuting")
        return None, (bool(t) if t is not None else None)
    if ats == "recruitee":
        r = raw.get("remote")
        return None, (bool(r) if r is not None else None)
    return None, None


async def crawl_board(adapters, row, sem) -> list[dict]:
    ats, slug = row["ats"], row["slug"]
    inst = SourceInstance(id=f"{ats}:{slug}", name=row["company_name"], adapter=ats, company=row["company_name"], max_pages=10)
    adapter = adapters[ats]
    async with sem:
        try:
            discovered = await asyncio.wait_for(adapter.discover_jobs(inst), timeout=60)
        except Exception as exc:  # noqa: BLE001 — sample run: count and move on
            return [{"_error": f"{ats}:{type(exc).__name__}"}]
    out = []
    for d in discovered:
        try:
            job = await adapter.fetch_job_details(inst, d)
        except Exception:  # noqa: BLE001
            job = None
        desc = strip_html(job.description if job else "")
        hint, remote_flag = structured_hints(ats, d.raw or {})
        e = classify(title=d.title, location=d.location, description=desc, workplace_hint=hint, remote_hint=remote_flag)
        out.append({
            "ats": ats, "company": row["company_name"], "title": d.title, "location": d.location, "url": d.url,
            "workplace": e.workplace, "worldwide": e.worldwide, "countries": sorted(e.countries),
            "regions": sorted(e.regions), "timezone": e.timezone, "confidence": e.confidence, "visa": e.visa,
            "_e": e,
        })
    return out


def write_jsonl(path: Path, jobs: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps({k: v for k, v in j.items() if k != "_e"}) + "\n" for j in jobs))


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--boards", type=int, default=120)
    ap.add_argument("--country", default="IN")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", default="data/sample_jobs.jsonl")
    args = ap.parse_args()

    rows = [r for r in csv.DictReader(SEED.open()) if r["ats"] in SUPPORTED and int(r["open_jobs"] or 0) > 0]
    random.Random(args.seed).shuffle(rows)
    # Proportional to boards per ATS, skip the giant 1k+ boards so one company can't dominate.
    sample = [r for r in rows if int(r["open_jobs"]) <= 400][: args.boards]

    http = HttpClient(user_agent=UA, min_interval_seconds=0.5, timeout=30, retries=1)
    adapters = build_adapters(http)
    sem = asyncio.Semaphore(12)
    t0 = time.time()
    results = await asyncio.gather(*(crawl_board(adapters, r, sem) for r in sample))
    await http.close()

    jobs = [j for batch in results for j in batch if "_error" not in j]
    errors = Counter(j["_error"] for batch in results for j in batch if "_error" in j)
    c = args.country.upper()
    wp = Counter(j["workplace"] for j in jobs)
    remote = [j for j in jobs if j["workplace"] == "remote"]
    elig = Counter({True: "eligible", False: "not eligible", None: "unclear"}[j["_e"].eligible(c)] for j in remote)
    restrict = Counter()
    for j in remote:
        e = j["_e"]
        key = "worldwide" if e.worldwide else ("+".join(sorted(e.countries | e.regions)) or (f"tz:{e.timezone}" if e.timezone else "unstated"))
        restrict[key] += 1

    write_jsonl(Path(args.out), jobs)

    n = len(jobs) or 1
    print(f"boards crawled: {len(sample)}  ok: {len(sample) - sum(errors.values())}  errors: {dict(errors)}")
    print(f"jobs: {len(jobs)}  time: {time.time() - t0:.0f}s  http requests: {http.request_count}")
    print("workplace:", {k: f"{v} ({100 * v / n:.0f}%)" for k, v in wp.most_common()})
    r = len(remote) or 1
    print(f"remote jobs eligibility for {c}:", {k: f"{v} ({100 * v / r:.0f}%)" for k, v in elig.most_common()})
    print("remote restriction mix (top 12):", restrict.most_common(12))
    print("confidence (remote):", Counter(j["confidence"] for j in remote).most_common())
    print(f"wrote {args.out}")


if __name__ == "__main__":
    asyncio.run(main())
