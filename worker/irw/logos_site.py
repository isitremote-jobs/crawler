"""Company logos from the company's own website, for companies whose job board shows none (Workday, Rippling...).

Used by irw.logos when the board has no logo. The website must be plainly this company's, one of:
  0. it is on our own checked list of large companies (logo_domains.txt);
  1. the job posting itself links to it (or is hosted on it), and the domain matches the company name;
  2. Wikidata names it as the official website, and the domain matches the company name;
  3. the domain is the company name + .com, and that site's own title says the company name.
The logo is the site's icon through Google's icon service, else the site's own app icon. Both load fast and take many
requests at once; Workday and Wikimedia answer 429 when a page asks for many logos, so we never link to those.
27 Dec 2026.
"""

from __future__ import annotations

import hashlib
import html
import re
import struct
from collections import Counter
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx

from irw.logos_wiki import compact, lookup, matches, png_size

# Hosts that are never the hiring company: job boards, their CDNs, social sites, link shorteners, analytics.
NOT_COMPANY = re.compile(
    r"(^|\.)(greenhouse\.io|lever\.co|ashbyhq\.com|bamboohr\.com|workable\.com|personio\.(de|com)|recruitee\.com|recruiteecdn\.com|"
    r"teamtailor(-cdn)?\.com|breezy\.hr|pinpointhq\.com|smartrecruiters\.com|rippling(-ats)?\.com|myworkday(jobs|site)?\.com|workday\.com|"
    r"himalayas\.app|google(apis|tagmanager|-analytics)?\.com|gstatic\.com|linkedin\.com|facebook\.(com|net)|instagram\.com|twitter\.com|"
    r"x\.com|youtube\.com|tiktok\.com|glassdoor\.com|indeed\.com|cloudfront\.net|amazonaws\.com|w3\.org|schema\.org|cookielaw\.org|"
    r"onetrust\.com|bit\.ly|vimeo\.com|cloudflare\.com|jsdelivr\.net|unpkg\.com|wikipedia\.org|gmail\.com)$", re.I)
HOSTS = re.compile(r"(?:https?:(?:\\?/){2}|\bwww\.|@)((?:[a-z0-9-]+\.)+[a-z]{2,12})\b", re.I)


KNOWN = dict(line.split() for line in (Path(__file__).parent / "logo_domains.txt").read_text().splitlines() if line and line[0] != "#")
LEGAL = re.compile(r"\b(inc|incorporated|llc|l\.l\.c|ltd|limited|corp|corporation|plc|gmbh|ag|b\.v|bv|s\.a|careers?|jobs)\b\.?", re.I)


FOR_SALE = re.compile(r"(\bis|\.[a-z]{2,}) for sale|domain name for sale|buy this domain|domain (name|is|for)|parked|coming soon|under construction|hugedomains|godaddy|afternic|sedo\b", re.I)
# Icons that hosts and site builders give every new site (WordPress, GoDaddy...): sha1 of Google's 128 px copy. Seen on
# many unrelated companies in the 27 Dec 2026 run.
DEFAULT_ICONS = {
    "bb403c48eae1f7df5c4cbd721a2227bb26a2fbf4", "48af32a99eee0f67f07897bad75567e1ffa3fb78", "80dcf26cf6a6d55bea68b1415e54611ded505381",
    "33d5f6de8417b4cc1de1936208111787a3a99c36", "e7a56e70135bf4d2cdcf24415563b853cc0d1500", "56692178cd4f6a08d14642123fd52651f0e8a53e",
    "19ce073b22e247e3ad24a9bcf7bc4e8c22c20a7b", "a93a42cfd4cbdf97a533ca100bee873324aa41ea",
}


def image_size(b: bytes) -> int:
    """Shorter side in pixels of a PNG or JPEG, 0 for anything else."""
    if b[:2] != b"\xff\xd8":
        return png_size(b)
    i = 2
    while i + 9 < len(b) and b[i] == 0xFF:
        if b[i + 1] in (0xC0, 0xC1, 0xC2):
            return min(struct.unpack(">HH", b[i + 5 : i + 9]))
        i += 2 + struct.unpack(">H", b[i + 2 : i + 4])[0]
    return 0


def root(host: str) -> str:
    """careers.bayada.com -> bayada.com, jobs.example.co.uk -> example.co.uk"""
    p = host.lower().strip(".").split(".")
    n = 3 if len(p) >= 3 and len(p[-1]) == 2 and p[-2] in ("co", "com", "org", "net", "ac", "gov", "edu") else 2
    return ".".join(p[-n:])


def from_posting(name: str, url: str, text: str) -> str | None:
    """The company's website as named in its own job posting, or None when no linked domain matches the name."""
    hosts = [urlparse(url).hostname or ""] + HOSTS.findall(html.unescape(text))
    seen = Counter(root(h) for h in hosts if h and not NOT_COMPANY.search(h.lower()))
    return next((d for d, _ in seen.most_common() if matches(name, d)), None)


def title_says(name: str, page: str) -> bool:
    """The site's own title or site name contains the company's name, and the domain is not parked or for sale."""
    said = " ".join(re.findall(r"<title[^>]*>([^<]{1,300})", page, re.I)[:1]
                    + re.findall(r'<meta[^>]+og:site_name["\'][^>]*content=["\']([^"\']+)', page, re.I)[:1])
    if FOR_SALE.search(said):
        return False
    return re.sub(r"[^a-z0-9]", "", LEGAL.sub(" ", name.lower())) in re.sub(r"[^a-z0-9]", "", html.unescape(said).lower())


def guess(name: str) -> str | None:
    """boozallen.com for "Booz Allen". Only legal endings are dropped ("Global Partners" is not partners.com), and short
    names are skipped: too many companies share them."""
    c = re.sub(r"[^a-z0-9]", "", LEGAL.sub(" ", name.lower()))
    return f"{c}.com" if 8 <= len(c) <= 40 and name.isascii() else None


async def icon(client: httpx.AsyncClient, domain: str, page: str = "") -> str | None:
    """Google's copy of the site's icon when it is sharp, else the site's own app or SVG icon, else Google's small copy."""
    fav = f"https://www.google.com/s2/favicons?domain={domain}&sz=128"
    best = 0
    try:
        r = await client.get(fav)
        known = hashlib.sha1(r.content, usedforsecurity=False).hexdigest() in DEFAULT_ICONS
        best = image_size(r.content) if r.status_code == 200 and not known else 0
        if best >= 96:
            return fav
    except httpx.HTTPError:
        pass
    tags = re.findall(r"<link\b[^>]*>", page, re.I)
    want = [t for t in tags if re.search(r"apple-touch-icon", t, re.I)] + [t for t in tags if re.search(r"rel=[\"']?[^\"'>]*icon", t, re.I) and ".svg" in t]
    links = [html.unescape(m.group(1)) for t in want if (m := re.search(r'href=["\']([^"\']+)', t, re.I))]
    for u in [urljoin(f"https://www.{domain}/", x) for x in links[:3]] + [f"https://www.{domain}/apple-touch-icon.png"]:
        try:
            r = await client.get(u, timeout=8)
            sharp = image_size(r.content) >= 96 or b"<svg" in r.content[:1000] and "svg" in r.headers.get("content-type", "")
            if r.status_code == 200 and sharp and re.fullmatch(r"https://[^\s\"'<>]{8,600}", str(r.url)):
                return str(r.url)
        except (httpx.HTTPError, httpx.InvalidURL, ValueError):  # ValueError: a link that is no web address ("data:", "://")
            pass
    return fav if best >= 32 else None


async def _page(client: httpx.AsyncClient, url: str) -> str:
    try:
        r = await client.get(url, timeout=12)
        return r.text[:1_500_000] if r.status_code == 200 else ""
    except (httpx.HTTPError, httpx.InvalidURL, ValueError):
        return ""


async def site_logo(client: httpx.AsyncClient, wiki: httpx.AsyncClient, slug: str, name: str, url: str | None) -> tuple[str | None, str]:
    """(logo link or None, how the website was found)."""
    if d := KNOWN.get(slug):
        if d == "-":
            return None, "none"
        return await icon(client, d, await _page(client, f"https://www.{d}")), f"list {d}"
    if url:
        host = urlparse(url).hostname or ""
        own = not NOT_COMPANY.search(host) and matches(name, url)
        if d := from_posting(name, url, "" if own else await _page(client, url)):
            if logo := await icon(client, d):
                return logo, f"posting {d}"
    if g := guess(name):
        page = await _page(client, f"https://{g}") or await _page(client, f"https://www.{g}")
        if page and title_says(name, page) and (logo := await icon(client, g, page)):
            return logo, f"name {g}"
    if len(compact(name)) >= 5:  # shorter names mean many things on Wikidata (ODL, SBT)
        try:
            site, _file = await lookup(wiki, name)
        except (httpx.HTTPError, ValueError, KeyError):
            site = None
        d = root(urlparse(site).hostname or "") if site else ""
        if d and (logo := await icon(client, d)):
            return logo, f"wikidata {d}"
    return None, "none"
