"""Company logos, second pass: companies whose job board shows no logo (Workday, Amazon, own systems...).

    uv run python -m irw.logos_wiki companies.json --dry-run --show   # look, save nothing
    uv run python -m irw.logos_wiki companies.json                    # save what it finds

companies.json is a list of {"slug", "name"} for hiring companies with no logo (from D1). For each name we look the
company up on Wikidata (free, open data), take its official website (P856) and keep it only when the site's domain
matches the company name (so "Tapestry" the energy firm never gets Tapestry Inc.'s logo by accident). The logo is the
site's own icon at 128 px through Google's favicon service, or the Wikidata logo file (Wikimedia Commons) when the
icon is missing or tiny. Found logos are saved with set_logos (never replaces a logo a company already has); misses
are not marked, so the job-board pass (irw.logos) still tries them. 21 Dec 2026.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import struct
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

import httpx

from irw.crawl import Ingest, load_env
from irw.logos import patient

UA = "IsItRemoteBot/0.1 (https://isitremote.com/bot; logo lookup)"
WD = "https://www.wikidata.org/w/api.php"
SUFFIX = re.compile(
    r"\b(inc|incorporated|llc|l\.l\.c|ltd|limited|corp|corporation|co|company|group|holdings?|plc|gmbh|ag|sa|s\.a|bv|nv|"
    r"the|careers?|jobs|usa|us|international|global)\b\.?",
    re.I,
)


def compact(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", SUFFIX.sub(" ", name.lower()))


def domain_label(url: str) -> str:
    host = (urlparse(url if "//" in url else "https://" + url).hostname or "").lower()
    host = re.sub(r"^(www|careers|jobs|corporate|about)\.", "", host)
    parts = host.split(".")
    # example.co.uk -> example; example.com -> example
    if len(parts) >= 3 and len(parts[-1]) == 2 and parts[-2] in ("co", "com", "org", "net", "ac", "gov"):
        return parts[-3]
    return parts[-2] if len(parts) >= 2 else host


def matches(name: str, url: str) -> bool:
    """The website's domain is plainly this company's: amazon.com for Amazon, bayada.com for BAYADA Home Health Care."""
    c, d = compact(name), re.sub(r"[^a-z0-9]", "", domain_label(url))
    if len(c) < 3 or len(d) < 3:
        return False
    first = re.sub(r"[^a-z0-9]", "", SUFFIX.sub(" ", name.lower()).split()[0]) if SUFFIX.sub(" ", name.lower()).split() else ""
    return d == c or (len(d) >= 4 and c.startswith(d)) or (len(first) >= 4 and d.startswith(first)) or (len(c) >= 5 and d.startswith(c))


def png_size(b: bytes) -> int:
    if b[:8] == b"\x89PNG\r\n\x1a\n" and len(b) >= 24:
        w, h = struct.unpack(">II", b[16:24])
        return min(w, h)
    return 0


async def wd(client: httpx.AsyncClient, params: dict[str, Any]) -> dict[str, Any]:
    """A Wikidata API call that waits out rate limits (429 / 5xx, Retry-After) instead of counting them as misses."""
    for wait in (5, 15, 45, 120, 0):
        r = await client.get(WD, params={**params, "format": "json"})
        if r.status_code == 200 and "error" not in r.json():
            return r.json()
        if not wait:
            r.raise_for_status()
            raise ValueError("wikidata busy")
        await asyncio.sleep(max(wait, float(r.headers.get("retry-after") or 0)))
    return {}


async def lookup(client: httpx.AsyncClient, name: str) -> tuple[str | None, str | None]:
    """(website, commons logo file) for the Wikidata item whose label or alias is this name, or (None, None)."""
    found = await wd(client, {"action": "wbsearchentities", "search": name, "language": "en", "type": "item", "limit": 5})
    want = compact(name)
    ids = [h["id"] for h in found.get("search", []) if compact(h.get("label", "")) == want or compact((h.get("match") or {}).get("text", "")) == want]
    if not ids:
        return None, None
    ents = (await wd(client, {"action": "wbgetentities", "ids": "|".join(ids[:5]), "props": "claims"})).get("entities", {})
    for i in ids:
        claims = ents.get(i, {}).get("claims", {})

        def val(p: str, claims: dict[str, Any] = claims) -> str | None:
            for c in claims.get(p, []):
                v = ((c.get("mainsnak") or {}).get("datavalue") or {}).get("value")
                if isinstance(v, str):
                    return v
            return None

        site = val("P856")
        if site and matches(name, site):
            return site, val("P154")
    return None, None


async def logo_for(client: httpx.AsyncClient, site: str, file: str | None) -> str | None:
    host = urlparse(site).hostname
    if host:
        # 21 Dec: the site's own app icon first (square, usually 180 px): wordmarks shrink to a sliver in a square tile.
        bare = re.sub(r"^www\.", "", host)
        for touch in (f"https://www.{bare}/apple-touch-icon.png", f"https://{bare}/apple-touch-icon.png"):
            try:
                r = await client.get(touch, timeout=8)
                if r.status_code == 200 and png_size(r.content) >= 120 and str(r.url).startswith("https://"):
                    return str(r.url)
            except httpx.HTTPError:
                pass
        fav = f"https://www.google.com/s2/favicons?domain={host}&sz=128"
        try:
            r = await client.get(fav)
            if r.status_code == 200 and png_size(r.content) >= 64:
                return fav
        except httpx.HTTPError:
            pass
    if file:
        return f"https://commons.wikimedia.org/wiki/Special:FilePath/{quote(file.replace(' ', '_'))}?width=160"
    return None


async def run(args: argparse.Namespace, rows: list[dict[str, Any]]) -> dict[str, Any]:
    if args.limit:
        rows = rows[: args.limit]
    ing = None if args.dry_run else Ingest(load_env(), dry_run=False)
    sem = asyncio.Semaphore(2)
    found: list[dict[str, str]] = []
    stats = {"asked": 0, "logos": 0, "errors": 0}
    async with httpx.AsyncClient(timeout=20, follow_redirects=True, headers={"User-Agent": UA}) as client:

        async def one(row: dict[str, Any]) -> None:
            async with sem:
                try:
                    site, file = await lookup(client, row["name"])
                    logo = await logo_for(client, site, file) if site else None
                except (httpx.HTTPError, ValueError, KeyError):
                    stats["errors"] += 1
                    logo = None
                await asyncio.sleep(0.5)
            stats["asked"] += 1
            if logo:
                stats["logos"] += 1
                found.append({"slug": row["slug"], "logo_url": logo})
                if args.show:
                    print(f"  {row['name'][:38]:<40}{site}  {logo[:80]}", flush=True)

        for i in range(0, len(rows), 100):
            await asyncio.gather(*(one(r) for r in rows[i : i + 100]))
            if ing and found:
                await patient(ing, "set_logos", {"p_logos": found})
                found.clear()
            print(f"asked {stats['asked']}, logos {stats['logos']}, errors {stats['errors']}", flush=True)
    if ing:
        await ing.close()
    return stats


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("input", help="JSON list of {slug, name}")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--show", action="store_true")
    args = ap.parse_args(argv)
    out = asyncio.run(run(args, json.loads(Path(args.input).read_text())))
    print(json.dumps(out))
    if not out["asked"]:
        print("nothing to do", file=sys.stderr)


if __name__ == "__main__":
    main()
