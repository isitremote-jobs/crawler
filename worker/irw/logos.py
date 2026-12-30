"""Company logos: read each hiring company's logo from its own careers page and save the link.

    uv run python -m irw.logos --limit 200 --dry-run     # look, save nothing
    uv run python -m irw.logos                           # every company that has no logo yet

The crawl only gets a logo where the job feed carries one (about 1 company in 10). This pass asks the ingest Worker
for companies without a logo (logo_queue), reads one page per company on the job-board system it uses, and saves what
it finds (set_logos). When the board has no logo, or is one we cannot read (Workday, Rippling...), it uses the icon of
the company's own website (irw.logos_site). A company with no logo is marked as checked and asked again after 30 days. We store the link
to the image, never a copy. Env: INGEST_URL, INGEST_SECRET (as irw.crawl).
"""

from __future__ import annotations

import argparse
import asyncio
import html
import json
import re
import sys
from collections import Counter
from typing import Any

import httpx

from irw.crawl import Ingest, load_env

UA = "Mozilla/5.0 (compatible; IsItRemoteBot/0.1; +https://isitremote.com/bot)"

# One page per company. {t} is the board token.
PAGES: dict[str, list[str]] = {
    "greenhouse": ["https://job-boards.greenhouse.io/{t}"],
    "lever": ["https://jobs.lever.co/{t}"],
    "ashby": ["https://jobs.ashbyhq.com/{t}"],
    "bamboohr": ["https://{t}.bamboohr.com/careers/company-info"],
    "workable": ["https://apply.workable.com/api/v1/accounts/{t}"],
    "personio": ["https://{t}.jobs.personio.de/", "https://{t}.jobs.personio.com/"],
    "recruitee": ["https://{t}.recruitee.com/"],
    "teamtailor": ["https://{t}.teamtailor.com/"],
    "breezy": ["https://{t}.breezy.hr/"],
    "pinpoint": ["https://{t}.pinpointhq.com/"],
    "smartrecruiters": ["https://api.smartrecruiters.com/v1/companies/{t}/postings?limit=1"],
}
WIKI_UA = "IsItRemoteBot/0.1 (https://isitremote.com/bot; logo lookup)"
PER_ATS = 4  # requests in flight per job-board system


def _meta(text: str, prop: str) -> str | None:
    m = re.search(rf'<meta[^>]+(?:property|name)=["\']{prop}["\'][^>]*content=["\']([^"\']+)', text, re.I) or re.search(
        rf'<meta[^>]+content=["\']([^"\']+)["\'][^>]*(?:property|name)=["\']{prop}["\']', text, re.I)
    return m.group(1) if m else None


def _links(text: str, rel: str) -> list[str]:
    out = []
    for tag in re.findall(r"<link\b[^>]*>", text, re.I):
        if re.search(rf'rel=["\'][^"\']*{rel}[^"\']*["\']', tag, re.I):
            m = re.search(r'href=["\']([^"\']+)', tag, re.I)
            if m:
                out.append(m.group(1))
    return out


def _clean(url: str | None) -> str | None:
    if not url:
        return None
    url = html.unescape(url).replace("\\/", "/").strip()
    if url.startswith("//"):
        url = "https:" + url
    return url if re.fullmatch(r"https://[^\s\"'<>]{8,600}", url) else None


def extract(ats: str, text: str) -> str | None:
    """The company's own logo link in one page of its job board, or None. Never the job-board system's own icon."""
    if ats == "greenhouse":
        u = _meta(text, "og:image")
        return _clean(u) if u and "/logos/" in u else None
    if ats == "lever":
        u = _meta(text, "og:image")
        return _clean(u) if u and "lever-client-logos" in u else None
    if ats == "ashby":
        for kind in ("org-theme-logo", "org-theme-wordmark"):
            m = re.search(rf"https://app\.ashbyhq\.com/api/images/{kind}/[^\"'\\\s<>]+", text)
            if m:
                return _clean(m.group(0))
        return None
    if ats in ("bamboohr", "workable"):
        try:
            d = json.loads(text)
        except ValueError:
            return None
        u = (d.get("result") or {}).get("logoUrl") if ats == "bamboohr" else d.get("logo")
        return _clean(u) if isinstance(u, str) else None
    if ats == "personio":
        m = re.search(r"https://assets\.cdn\.personio\.de/logos/[^\"'\\\s<>]+", text)
        return _clean(m.group(0)) if m else None
    if ats == "recruitee":
        return next((c for u in _links(text, "icon") if "recruiteecdn.com" in u and "/production/images/" in u and (c := _clean(u))), None)
    if ats == "teamtailor":
        icons = _links(text, "apple-touch-icon") + _links(text, "icon")
        return next((c for u in icons if "image_uploads" in u and (c := _clean(u))), None)
    if ats == "breezy":
        m = re.search(r"https://gallery-cdn\.breezy\.hr/[^\"'\\\s<>]+", text)
        if m:
            return _clean(m.group(0))
        icons = _links(text, "apple-touch-icon") + _links(text, "icon")
        return next((c for u in icons if "breezy" not in u and (c := _clean(u))), None)
    if ats == "pinpoint":
        return next((c for u in _links(text, "icon") if "/uploads/" in u and (c := _clean(u))), None)
    if ats == "smartrecruiters":  # the job page, reached from the first posting
        u = _meta(text, "og:image")
        return _clean(u) if u and "sr-company-" in u and "logo" in u and "/default_" not in u else None  # default_ = no logo uploaded
    return None


async def find_logo(client: httpx.AsyncClient, ats: str, token: str) -> tuple[str | None, bool]:
    """(logo link or None, checked). checked is False when the site was busy, so the company is asked again next run."""
    for page in PAGES[ats]:
        try:
            r = await client.get(page.format(t=token))
            if r.status_code == 429 or r.status_code >= 500:
                return None, False
            if r.status_code != 200:
                continue
            text = r.text
            if ats == "smartrecruiters":
                first = ((r.json().get("content") or [None])[0]) or {}
                if not first.get("id"):
                    return None, True
                r = await client.get(f"https://jobs.smartrecruiters.com/{token}/{first['id']}")
                if r.status_code != 200:
                    return None, r.status_code < 500 and r.status_code != 429
                text = r.text
            logo = extract(ats, text)
            if logo:
                return logo, True
        except (httpx.HTTPError, ValueError):
            return None, False
    return None, True


async def patient(ing: Ingest, fn: str, body: dict[str, Any]) -> Any:
    """ing.rpc, waiting out a busy database (D1 answers 500 "overloaded" for a while) instead of ending the run."""
    for wait in (20, 40, 80, 160, 0):
        try:
            return await ing.rpc(fn, body)
        except RuntimeError:
            if not wait:
                raise
            await asyncio.sleep(wait)
    return None


async def run(args: argparse.Namespace) -> dict[str, Any]:
    from irw.logos_site import site_logo  # here: logos_site imports logos_wiki, which imports this module

    env = load_env()
    ing = Ingest(env, dry_run=False)
    ats = [a for a in (args.ats.split(",") if args.ats else PAGES) if a in PAGES]
    sems = {a: asyncio.Semaphore(PER_ATS) for a in ats}
    sites = asyncio.Semaphore(24)
    stats: Counter[str] = Counter()
    found: Counter[str] = Counter()
    after, left = 0, args.limit or 10**9
    async with (httpx.AsyncClient(timeout=20, follow_redirects=True, headers={"User-Agent": UA, "Accept-Language": "en"}) as client,
                httpx.AsyncClient(timeout=20, headers={"User-Agent": WIKI_UA}) as wiki):

        async def one(row: dict[str, Any]) -> dict[str, Any] | None:
            logo, checked, src = None, True, row["ats"] or "site"
            if row["ats"]:
                async with sems[row["ats"]]:
                    logo, checked = await find_logo(client, row["ats"], row["token"])
                    await asyncio.sleep(0.2)
            if not logo and checked and row.get("name"):
                async with sites:
                    try:
                        logo, how = await asyncio.wait_for(site_logo(client, wiki, row["slug"], row["name"], row.get("url")), 60)
                    except TimeoutError:
                        checked, how = False, ""
                    except Exception as e:  # noqa: BLE001 one company's odd site must not stop the whole run (30 Dec)
                        print(f"  {row['slug']}: {type(e).__name__}")
                        checked, how = False, ""
                src = "site" if logo else src
                if logo and args.show:
                    print(f"  {how}")
            stats["asked"] += 1
            stats[f"asked_{row['ats'] or 'site'}"] += 1
            if logo:
                found[src] += 1
                if args.show:
                    print(f"  {src:<16}{row['slug']:<40}{logo[:110]}")
            elif not checked:
                stats["busy"] += 1
            return {"slug": row["slug"], "logo_url": logo} if checked else None

        while left > 0:
            queue = await patient(ing, "logo_queue", {"p_ats": ats, "p_after": after, "p_limit": min(200, left), "p_sites": not args.ats}) or []
            if not queue:
                break
            after, left = queue[-1]["id"], left - len(queue)
            done = [r for r in await asyncio.gather(*(one(q) for q in queue)) if r]
            if done and not args.dry_run:
                await patient(ing, "set_logos", {"p_logos": done})
            await asyncio.sleep(2)  # the site reads the same database: leave it room between batches
            print(f"asked {stats['asked']}, logos {sum(found.values())}, busy {stats['busy']}", flush=True)
    await ing.close()
    return {"asked": stats["asked"], "logos": sum(found.values()), "busy": stats["busy"],
            "by_ats": {a: f"{found[a]}/{stats[f'asked_{a}']}" for a in [*ats, "site"] if stats[f"asked_{a}"]}}


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--limit", type=int, default=0, help="at most N companies (0 = all without a logo)")
    ap.add_argument("--ats", default="", help="only these systems, comma separated")
    ap.add_argument("--dry-run", action="store_true", help="look, save nothing")
    ap.add_argument("--show", action="store_true", help="print each logo found")
    out = asyncio.run(run(ap.parse_args(argv)))
    print(json.dumps(out))
    if not out["asked"]:
        print("nothing to do", file=sys.stderr)


if __name__ == "__main__":
    main()
