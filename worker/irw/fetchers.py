"""One fetcher per public job-board API. Each returns the board's open postings in one uniform shape.

Driven by the seed CSV (``api_url`` / ``board_url`` / ``slug``). Public posting endpoints only.
"""

from __future__ import annotations

import asyncio
import html
import re
import xml.etree.ElementTree as ET
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlparse

from irw.core.errors import ErrorType, SourceError
from irw.facts import country_of, parse_salary_text, plain_text, structured_salary
from irw.sources.http import HttpClient

SMARTRECRUITERS_MAX_PAGES = 100  # 10k postings per company is plenty
HIMALAYAS_PAGE = 20  # the API caps limit at 20
# Deep (uncached) Himalayas pages answer 429 after a while. On a 429 we pause and resume from the same cursor,
# and if it keeps refusing we keep what we have as a partial (incomplete) result instead of losing every page.
HIMALAYAS_PAUSES_S = (60.0, 120.0, 300.0)
# Workday's list API pages 20 at a time and stops at 2,000 results per query, so big sites are read one country (or
# other location facet value) at a time. One detail call per job would be millions a day, so details are fetched only
# for jobs that look remote or hybrid (their country rules need the full location and text), at most
# WORKDAY_DETAILS per site per crawl. Everything else uses the list fields.
WORKDAY_PAGE = 20
WORKDAY_CAP = 2000
WORKDAY_DETAILS = 60  # 150 until the first live crawl (20 Dec): fewer requests per data center
# amazon.jobs search stops at 10,000 results: read it one country at a time, and big countries one business at a time.
AMAZON_PAGE = 100
AMAZON_CAP = 10000


@dataclass
class Posting:
    ext_id: str
    title: str
    url: str
    location: str = ""
    country_hint: str | None = None
    workplace_hint: str | None = None  # remote | hybrid | onsite
    remote_hint: bool | None = None
    employment_text: str = ""
    salary: dict | None = None
    posted_at: str | None = None  # ISO-8601
    description: str = ""  # used for classification only, never stored
    company: str = ""
    company_logo: str | None = None
    company_website: str | None = None
    allowed_hint: list[str] | None = None  # aggregator: explicit country names allowed
    display_company: str | None = None  # a nicer name than the slug, when the feed has one (Teamtailor channel title)
    always_remote: bool = False


@dataclass
class BoardResult:
    postings: list[Posting] = field(default_factory=list)
    complete: bool = True


@dataclass
class Board:
    ats: str
    slug: str
    company: str
    api_url: str
    board_url: str
    open_jobs: int = 0
    seed_name: str = ""  # company_name from the seed CSV (often empty)

    @property
    def key(self) -> str:
        return f"{self.ats}:{self.slug}"


def _iso(value: Any) -> str | None:
    """Epoch seconds/ms, ISO strings, RFC-822 dates → ISO-8601 (UTC) or None."""
    if value in (None, "", 0):
        return None
    try:
        if isinstance(value, (int, float)) or (isinstance(value, str) and value.isdigit()):
            n = float(value)
            if n > 1e12:
                n /= 1000
            return datetime.fromtimestamp(n, UTC).isoformat()
        s = str(value).strip()
        if "," in s[:5]:  # RFC 822 (RSS)
            from email.utils import parsedate_to_datetime

            return parsedate_to_datetime(s).astimezone(UTC).isoformat()
        s = s.replace(" UTC", "+00:00").replace("Z", "+00:00")
        if " " in s and "T" not in s:
            s = s.replace(" ", "T", 1)
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC).isoformat()
    except (ValueError, TypeError, OverflowError):
        return None


def _join(*parts: Any) -> str:
    seen: list[str] = []
    for p in parts:
        p = str(p or "").strip()
        if p and p.lower() not in (s.lower() for s in seen):
            seen.append(p)
    return ", ".join(seen)


def _d(x: Any) -> dict:
    return x if isinstance(x, dict) else {}


def _items(data: Any, key: str | None = None) -> list:
    """The listing array of an API answer, or raise: a reply of the wrong shape (an error object, an HTML page parsed
    as JSON) must count as a failed crawl, never as an empty board, or the two-miss rule would close its jobs."""
    items = data if key is None else data.get(key) if isinstance(data, dict) else None
    if not isinstance(items, list):
        want = "a list" if key is None else f"an object with a '{key}' list"
        raise SourceError(ErrorType.PARSER, f"unexpected listing shape: wanted {want}, got {type(data).__name__}")
    return items


def _host(url: str) -> str:
    return urlparse(url).netloc


# ------------------------------------------------------------------ ATS fetchers
async def greenhouse(http: HttpClient, b: Board) -> BoardResult:
    data = await http.get_json(b.api_url, params={"content": "true"})
    out = []
    for j in _items(data, "jobs"):
        if j.get("id") is None:
            continue
        meta = {str(m.get("name", "")).lower(): m.get("value") for m in (j.get("metadata") or []) if isinstance(m, dict)}
        wp, emp = None, ""
        for k, v in meta.items():
            if any(w in k for w in ("workplace", "remote", "location type", "work type")) and isinstance(v, str):
                wp = v
            if any(w in k for w in ("employment type", "employment status", "time type", "job type", "type of employment")):
                emp = v if isinstance(v, str) else " ".join(map(str, v)) if isinstance(v, list) else emp
        out.append(Posting(
            ext_id=str(j["id"]), title=j.get("title", ""), url=j.get("absolute_url", ""),
            location=_d(j.get("location")).get("name") or "", workplace_hint=_wp(wp), employment_text=emp,
            posted_at=_iso(j.get("first_published") or j.get("updated_at")),
            description=plain_text(j.get("content")), company=j.get("company_name") or b.company,
        ))
    return BoardResult(out)


def _wp(v: Any) -> str | None:
    s = str(v or "").lower().replace("-", "").replace("_", "").replace(" ", "")
    if not s:
        return None
    if "hybrid" in s:
        return "hybrid"
    if "remote" in s or s in ("fully", "wfh", "telecommute"):
        return "remote"
    if s in ("onsite", "inoffice", "office", "none", "onpremise", "inperson"):
        return "onsite"
    return None


LEVER_EU = ("api.lever.co/", "api.eu.lever.co/")


async def lever(http: HttpClient, b: Board) -> BoardResult:
    url = b.api_url if "mode=json" in b.api_url else b.api_url + ("&" if "?" in b.api_url else "?") + "mode=json"
    try:
        data = await http.get_json(url)
    except SourceError as exc:
        # Lever's EU accounts answer only on api.eu.lever.co (jobs at jobs.eu.lever.co); the US host says 404.
        # 20 Dec 2026: 71 of the 72 failing Lever boards were EU accounts.
        if exc.http_status != 404 or LEVER_EU[0] not in url:
            raise
        data = await http.get_json(url.replace(*LEVER_EU))
    out = []
    for j in _items(data):
        cat = j.get("categories") or {}
        locs = cat.get("allLocations") or ([cat["location"]] if cat.get("location") else [])
        sr = j.get("salaryRange") or {}
        desc = " ".join(filter(None, [j.get("descriptionPlain"), j.get("additionalPlain")]))
        for lst in j.get("lists") or []:
            desc += " " + plain_text(lst.get("content"))
        out.append(Posting(
            ext_id=j.get("id"), title=j.get("text", ""), url=j.get("hostedUrl", ""), location="; ".join(locs),
            country_hint=j.get("country"), workplace_hint=_wp(j.get("workplaceType")),
            employment_text=cat.get("commitment") or "",
            salary=structured_salary(sr.get("min"), sr.get("max"), sr.get("currency"), sr.get("interval")) if sr else None,
            posted_at=_iso(j.get("createdAt")), description=desc, company=b.company,
        ))
    return BoardResult(out)


ID_TOKEN = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")


def ashby_title_name(page: str) -> str:
    """'Spring Health Jobs' from the hosted board's <title>, or ''."""
    m = re.search(r"<title>\s*(.+?)\s+Jobs\s*</title>", page, re.I | re.S)
    return html.unescape(m.group(1)).strip()[:200] if m else ""


async def ashby(http: HttpClient, b: Board) -> BoardResult:
    data = await http.get_json(b.api_url, params={"includeCompensation": "true"})
    company = b.company
    if not b.seed_name and ID_TOKEN.fullmatch(b.slug):  # board named by an id: read the real name from its page
        try:
            company = ashby_title_name(await http.get_text(f"https://jobs.ashbyhq.com/{b.slug}")) or b.company
        except Exception:  # noqa: BLE001 - the jobs still count without a nice name
            company = b.company
    out = []
    for j in _items(data, "jobs"):
        if j.get("isListed") is False:
            continue
        locs = [j.get("location") or ""] + [s.get("location", "") for s in j.get("secondaryLocations") or []]
        addr = ((j.get("address") or {}).get("postalAddress") or {})
        sal = None
        for c in ((j.get("compensation") or {}).get("summaryComponents") or []):
            if c.get("compensationType") == "Salary":
                sal = structured_salary(c.get("minValue"), c.get("maxValue"), c.get("currencyCode"), c.get("interval"))
                break
        wp = _wp(j.get("workplaceType"))
        out.append(Posting(
            ext_id=j.get("id"), title=(j.get("title") or "").strip(), url=j.get("jobUrl") or j.get("applyUrl") or "",
            location="; ".join(x for x in locs if x), country_hint=addr.get("addressCountry"),
            workplace_hint=wp, remote_hint=True if (j.get("isRemote") and wp != "hybrid") else None,
            employment_text=j.get("employmentType") or "", salary=sal, posted_at=_iso(j.get("publishedAt")),
            description=j.get("descriptionPlain") or "", company=company,
        ))
    return BoardResult(out)


async def workable(http: HttpClient, b: Board) -> BoardResult:
    data = await http.get_json(b.api_url)
    out = []
    for j in _items(data, "jobs"):
        locs = [_join(x.get("city"), x.get("region"), x.get("country")) for x in (j.get("locations") or []) if not x.get("hidden")]
        loc = "; ".join(x for x in locs if x) or _join(j.get("city"), j.get("state"), j.get("country"))
        if j.get("telecommuting"):
            loc = _join("Remote", loc)
        out.append(Posting(
            ext_id=j.get("shortcode") or j.get("code") or j.get("id"), title=j.get("title", ""), url=j.get("url") or j.get("shortlink", ""),
            location=loc, country_hint=j.get("country"), remote_hint=True if j.get("telecommuting") else None,
            employment_text=j.get("employment_type") or "", posted_at=_iso(j.get("published_on") or j.get("created_at")),
            company=data.get("name") or b.company,
        ))
    return BoardResult(out)


async def recruitee(http: HttpClient, b: Board) -> BoardResult:
    data = await http.get_json(b.api_url)
    out = []
    for j in _items(data, "offers"):
        if j.get("id") is None or j.get("status", "published") != "published":
            continue
        locs = [x.get("name", "") for x in j.get("locations") or []]
        loc = "; ".join(x.strip() for x in locs if x and x.strip()) or j.get("location") or _join(j.get("city"), j.get("country"))
        wp = "remote" if j.get("remote") else "hybrid" if j.get("hybrid") else "onsite" if j.get("on_site") else None
        s = j.get("salary") or {}
        out.append(Posting(
            ext_id=str(j["id"]), title=j.get("title", ""), url=j.get("careers_url", ""), location=loc,
            country_hint=j.get("country_code"), workplace_hint=wp, employment_text=j.get("employment_type_code") or "",
            salary=structured_salary(s.get("min"), s.get("max"), s.get("currency"), s.get("period")) if s.get("min") or s.get("max") else None,
            posted_at=_iso(j.get("published_at") or j.get("created_at")),
            description=plain_text((j.get("description") or "") + " " + (j.get("requirements") or "")),
            company=j.get("company_name") or b.company,
        ))
    return BoardResult(out)


async def smartrecruiters(http: HttpClient, b: Board) -> BoardResult:
    out, offset, complete = [], 0, True
    for page in range(SMARTRECRUITERS_MAX_PAGES):
        data = await http.get_json(b.api_url, params={"limit": 100, "offset": offset})
        content = _items(data, "content")
        for j in content:
            if j.get("id") is None:
                continue
            loc = _d(j.get("location"))
            ident = (j.get("company") or {}).get("identifier") or b.slug
            wp = "remote" if loc.get("remote") else "hybrid" if loc.get("hybrid") else None
            out.append(Posting(
                ext_id=str(j["id"]), title=j.get("name", ""), url=f"https://jobs.smartrecruiters.com/{ident}/{j['id']}",
                location=loc.get("fullLocation") or _join(loc.get("city"), loc.get("region"), (loc.get("country") or "").upper()),
                country_hint=loc.get("country"), workplace_hint=wp, remote_hint=True if loc.get("remote") else None,
                employment_text=(j.get("typeOfEmployment") or {}).get("label") or "", posted_at=_iso(j.get("releasedDate")),
                company=(j.get("company") or {}).get("name") or b.company,
            ))
        offset += len(content)
        if not content or offset >= int(data.get("totalFound") or 0):
            break
        if page == SMARTRECRUITERS_MAX_PAGES - 1:
            complete = False
    return BoardResult(out, complete)


async def personio(http: HttpClient, b: Board) -> BoardResult:
    text = await http.get_text(b.api_url)
    try:
        root = ET.fromstring(text.encode())
    except ET.ParseError as exc:
        raise SourceError(ErrorType.PARSER, f"bad xml: {exc}") from exc
    base = f"https://{_host(b.api_url)}"
    out = []
    for p in root.iter("position"):
        def t(tag: str, p=p) -> str:
            el = p.find(tag)
            return (el.text or "").strip() if el is not None and el.text else ""
        offices = [t("office")] + [(o.text or "").strip() for o in p.findall("additionalOffices/office")]
        desc = " ".join(plain_text(v.text) for v in p.iter("value") if v.text)
        jid = t("id")
        if not jid:
            continue
        out.append(Posting(
            ext_id=jid, title=t("name"), url=f"{base}/job/{jid}", location="; ".join(o for o in offices if o),
            employment_text=f"{t('employmentType')} {t('schedule')}", posted_at=_iso(t("createdAt")),
            description=desc, company=t("subcompany") or b.company,
        ))
    return BoardResult(out)


async def teamtailor(http: HttpClient, b: Board) -> BoardResult:
    url = b.api_url if b.api_url.endswith(".rss") else f"https://{_host(b.board_url or b.api_url)}/jobs.rss"
    text = await http.get_text(url)
    try:
        root = ET.fromstring(text.encode())
    except ET.ParseError as exc:
        raise SourceError(ErrorType.PARSER, f"bad rss: {exc}") from exc
    channel_title = (root.findtext("channel/title") or "").strip() or None
    out = []
    for item in root.iter("item"):
        vals: dict[str, str] = {}
        locs: list[str] = []
        for el in item.iter():
            tag = el.tag.split("}")[-1]
            if tag == "location":
                parts = {c.tag.split("}")[-1]: (c.text or "").strip() for c in el}
                locs.append(_join(parts.get("city"), parts.get("country")))
            elif tag not in vals:
                vals[tag] = (el.text or "").strip()
        link = vals.get("link", "")
        rs = vals.get("remoteStatus", "").lower()
        wp = {"fully": "remote", "remote": "remote", "hybrid": "hybrid", "temporary": "hybrid", "none": "onsite"}.get(rs)
        out.append(Posting(
            ext_id=vals.get("guid") or link, title=vals.get("title", ""), url=link, location="; ".join(x for x in locs if x),
            workplace_hint=wp, posted_at=_iso(vals.get("pubDate")), description=plain_text(vals.get("description")),
            company=b.company, display_company=channel_title,
        ))
    return BoardResult(out)


async def bamboohr(http: HttpClient, b: Board) -> BoardResult:
    data = await http.get_json(b.api_url)
    base = f"https://{_host(b.api_url)}"
    out = []
    for j in _items(data, "result"):
        if j.get("id") is None:
            continue
        loc = j.get("location") or {}
        ats = j.get("atsLocation") or {}
        lt = str(j.get("locationType") or "")
        wp = "remote" if (j.get("isRemote") or lt == "1") else "hybrid" if lt == "2" else "onsite" if lt == "0" and (loc.get("city") or ats.get("city")) else None
        place = _join(loc.get("city") or ats.get("city"), loc.get("state") or ats.get("state"), ats.get("country"))
        out.append(Posting(
            ext_id=str(j["id"]), title=j.get("jobOpeningName", ""), url=f"{base}/careers/{j['id']}",
            location=_join("Remote", place) if wp == "remote" else place, country_hint=ats.get("country"),
            workplace_hint=wp, employment_text=j.get("employmentStatusLabel") or "", company=b.company,
        ))
    return BoardResult(out)


async def breezy(http: HttpClient, b: Board) -> BoardResult:
    data = await http.get_json(b.api_url)
    out = []
    for j in _items(data):
        loc = _d(j.get("location"))
        country = loc.get("country") if isinstance(loc.get("country"), dict) else {"name": loc.get("country")}
        remote = bool(loc.get("is_remote"))
        # is_remote is also true for hybrid jobs; remote_details.value says which ("hybrid", "remote", "remote-location").
        hybrid = remote and str(_d(loc.get("remote_details")).get("value") or "").lower() == "hybrid"
        state = loc.get("state")
        name = loc.get("name") or _join(loc.get("city"), _d(state).get("name") if isinstance(state, dict) else state, country.get("name"))
        comp = _d(j.get("company"))
        out.append(Posting(
            ext_id=j.get("id") or j.get("friendly_id"), title=j.get("name", ""), url=j.get("url", ""),
            location=_join("Hybrid" if hybrid else "Remote", name) if remote and not any(w in name.lower() for w in ("remote", "hybrid")) else name,
            country_hint=country.get("id") or country.get("name"), remote_hint=True if remote and not hybrid else None,
            workplace_hint="hybrid" if hybrid else None,
            employment_text=_d(j.get("type")).get("name") or "", salary=parse_salary_text(j.get("salary") if isinstance(j.get("salary"), str) else None),
            posted_at=_iso(j.get("published_date")), company=comp.get("name") or b.company, company_logo=comp.get("logo_url"),
        ))
    return BoardResult(out)


async def pinpoint(http: HttpClient, b: Board) -> BoardResult:
    data = await http.get_json(b.api_url)
    out = []
    for j in _items(data, "data"):
        if j.get("id") is None:
            continue
        loc = j.get("location") or {}
        sal = None
        if j.get("compensation_visible"):
            sal = structured_salary(j.get("compensation_minimum"), j.get("compensation_maximum"),
                                    j.get("compensation_currency"), j.get("compensation_frequency"))
        desc = " ".join(plain_text(j.get(k)) for k in ("description", "key_responsibilities", "skills_knowledge_expertise", "benefits"))
        out.append(Posting(
            ext_id=str(j["id"]), title=j.get("title", ""), url=j.get("url", ""),
            location=loc.get("name") or _join(loc.get("city"), loc.get("province"), loc.get("country")),
            country_hint=loc.get("country"), workplace_hint=_wp(j.get("workplace_type")),
            employment_text=j.get("employment_type") or "", salary=sal, description=desc, company=b.company,
        ))
    return BoardResult(out)


async def rippling(http: HttpClient, b: Board) -> BoardResult:
    data = await http.get_json(b.api_url)
    merged: dict[str, Posting] = {}
    for j in _items(data):
        uid = j.get("uuid")
        if not uid:
            continue
        label = (j.get("workLocation") or {}).get("label") or ""
        if uid in merged:
            if label and label not in merged[uid].location:
                merged[uid].location += f"; {label}"
            continue
        merged[uid] = Posting(ext_id=uid, title=j.get("name", ""), url=j.get("url", ""), location=label, company=b.company)
    return BoardResult(list(merged.values()))


# ------------------------------------------------------------------ aggregators
async def remoteok(http: HttpClient, b: Board) -> BoardResult:
    """Remote OK terms: link back to the Remote OK job page and mention Remote OK as the source."""
    data = await http.get_json("https://remoteok.com/api")
    out = []
    for j in _items(data)[1:]:
        if not j.get("id") or not j.get("position"):
            continue
        sal = structured_salary(j.get("salary_min") or None, j.get("salary_max") or None, "USD", "year")
        out.append(Posting(
            ext_id=str(j["id"]), title=plain_text(j["position"]), url=j.get("url") or f"https://remoteok.com/remote-jobs/{j.get('slug')}",
            location=j.get("location") or "", posted_at=_iso(j.get("epoch") or j.get("date")), salary=sal,
            description=plain_text(j.get("description")), company=plain_text(j.get("company")), company_logo=None,
            always_remote=True,
        ))
    return BoardResult(out)


def own_apply_link(url: str) -> bool:
    """True when an aggregator's apply link goes to the employer, not back to the aggregator's own pages."""
    host = _host(url).lower()
    return not any(host == h or host.endswith("." + h) for h in MIDDLEMAN_HOSTS)


# Hosts whose job pages sit between the job seeker and the employer. We promise "the real link, on the company's own
# site", so a posting whose apply link points here is never listed (20 Dec 2026).
MIDDLEMAN_HOSTS = ("himalayas.app", "remoteok.com", "remoteok.io", "jobgether.com", "weekday.works", "jobsforhumanity.com")


async def himalayas(http: HttpClient, b: Board, max_pages: int | None = None) -> BoardResult:
    """Himalayas terms: keep applicationLink unchanged, credit Himalayas, no JobPosting markup for these.

    20 Dec 2026: the API's applicationLink always points at himalayas.app (checked on every field of the answer and
    the job page, which sits behind a bot check), so no posting passes ``own_apply_link`` and the board is retired
    in crawl.py (RETIRED). Kept so Himalayas can come back the day its API gives the employer's link.
    """
    out, cursor, pages = [], None, 0
    complete = True
    while True:
        params: dict[str, Any] = {"limit": HIMALAYAS_PAGE}
        if cursor:
            params["cursor"] = cursor
        try:
            data = await _himalayas_page(http, params)
        except SourceError:
            if not out:
                raise
            complete = False
            break
        for j in data.get("jobs") or []:
            sal = structured_salary(j.get("minSalary"), j.get("maxSalary"), j.get("currency"), j.get("salaryPeriod"))
            if not own_apply_link(j.get("applicationLink") or ""):
                continue
            restr = [r for r in (j.get("locationRestrictions") or []) if isinstance(r, str)]
            out.append(Posting(
                ext_id=j.get("guid") or j.get("applicationLink"), title=j.get("title", ""), url=j.get("applicationLink", ""),
                location=", ".join(restr) if restr else "Worldwide", posted_at=_iso(j.get("pubDate")), salary=sal,
                employment_text=j.get("employmentType") or "", description=j.get("excerpt") or "",
                company=j.get("companyName") or "", company_logo=j.get("companyLogo") or None,
                allowed_hint=restr, always_remote=True,
            ))
        pages += 1
        cursor = data.get("nextCursor")
        if not cursor or not data.get("jobs"):
            break
        if max_pages and pages >= max_pages:
            complete = False
            break
    return BoardResult(out, complete)


async def _himalayas_page(http: HttpClient, params: dict[str, Any], pauses: tuple[float, ...] = HIMALAYAS_PAUSES_S) -> dict:
    for pause in (*pauses, None):
        try:
            return await http.get_json("https://himalayas.app/jobs/api", params=params)
        except SourceError as exc:
            if exc.http_status != 429 or pause is None:
                raise
            await asyncio.sleep(pause)
    raise AssertionError("unreachable")


# ------------------------------------------------------------------ Workday (20 Dec 2026)
# Board: api_url = https://<tenant>.wd<N>.myworkdayjobs.com/wday/cxs/<tenant>/<site>/jobs (POST), board_url = the
# public site, slug = "<tenant>/<site>". Sites are found in Common Crawl (irw/discover_workday.py).
_WD_LOOKS_REMOTE = re.compile(r"remote|hybrid|virtual|home.?based|work from home|telecommut|anywhere", re.I)
_WD_N_LOCATIONS = re.compile(r"^\s*\d+\s+Locations?\s*$", re.I)
_WD_AGO = re.compile(r"(\d+)\+?\s+Days?\s+Ago", re.I)


def workday_posted(text: str | None, now: datetime | None = None) -> str | None:
    """'Posted Today' / 'Posted Yesterday' / 'Posted 5 Days Ago' / 'Posted 30+ Days Ago' → ISO date. '30+' is a
    lower bound: such jobs are dated 30 days back, never as new."""
    s = str(text or "")
    now = now or datetime.now(UTC)
    if re.search(r"today", s, re.I):
        days = 0
    elif re.search(r"yesterday", s, re.I):
        days = 1
    elif m := _WD_AGO.search(s):
        days = int(m.group(1))
    else:
        return None
    return (now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days)).isoformat()


def _wd_facets(facets: Any) -> list[tuple[str, str, list[dict]]]:
    """Every facet, nested ones included: (facetParameter, descriptor, values with id/descriptor/count)."""
    out: list[tuple[str, str, list[dict]]] = []
    for f in facets if isinstance(facets, list) else []:
        if not isinstance(f, dict):
            continue
        vals = [v for v in f.get("values") or [] if isinstance(v, dict)]
        leaf = [v for v in vals if "id" in v and "count" in v]
        if leaf and f.get("facetParameter"):
            out.append((f["facetParameter"], str(f.get("descriptor") or ""), leaf))
        out += _wd_facets([v for v in vals if "values" in v])
    return out


def workday_country_facet(facets: Any) -> tuple[str, list[dict]] | None:
    """The facet whose values are countries (most values that read as a country), if any."""
    best: tuple[int, str, list[dict]] | None = None
    for param, _desc, vals in _wd_facets(facets):
        hits = sum(1 for v in vals if country_of("", str(v.get("descriptor") or "")))
        if hits >= 2 and hits >= 0.6 * len(vals) and (best is None or hits > best[0]):
            best = (hits, param, vals)
    return (best[1], best[2]) if best else None


def workday_location(item: dict) -> str:
    """The list's location: 'locationsText' unless it is just '3 Locations', else the place in the job's path
    ('/job/US-CA-Santa-Clara/...' → 'US CA Santa Clara')."""
    text = str(item.get("locationsText") or "")
    if text and not _WD_N_LOCATIONS.match(text):
        return text
    parts = str(item.get("externalPath") or "").split("/")
    return parts[2].replace("-", " ") if len(parts) > 3 and parts[1] == "job" else ""


async def _wd_list(http: HttpClient, url: str, facets: dict[str, list[str]]) -> tuple[list[dict], int, Any]:
    """Every listing for one query (≤ WORKDAY_CAP): items, the total Workday reports, the first page's facets."""
    items: list[dict] = []
    total, first_facets, offset = 0, None, 0
    while offset < WORKDAY_CAP:
        data = await http.post_json(url, json={"appliedFacets": facets, "limit": WORKDAY_PAGE, "offset": offset, "searchText": ""})
        page = _items(data, "jobPostings")
        if offset == 0:
            total, first_facets = int(data.get("total") or 0), data.get("facets")
        items += [j for j in page if isinstance(j, dict)]
        offset += WORKDAY_PAGE
        if len(page) < WORKDAY_PAGE or offset >= total:
            break
    return items, total, first_facets


async def workday(http: HttpClient, b: Board) -> BoardResult:
    items, total, facets = await _wd_list(http, b.api_url, {})
    # Workday reports a total of exactly WORKDAY_CAP when there are that many or more: then the list is cut short.
    complete = total < WORKDAY_CAP and len(items) >= total
    country: dict[str, str] = {}  # externalPath → ISO-2, from the country facet
    split = workday_country_facet(facets)
    if split and (not complete or len(split[1]) > 1):
        param, vals = split
        seen = {j.get("externalPath") for j in items}
        complete = True
        for v in vals:
            code = country_of("", str(v.get("descriptor") or ""))
            got, sub_total, _ = await _wd_list(http, b.api_url, {param: [v["id"]]})
            complete = complete and len(got) >= min(sub_total, WORKDAY_CAP) and sub_total < WORKDAY_CAP
            for j in got:
                path = j.get("externalPath")
                if code and path and path not in country:
                    country[path] = code
                if path not in seen:
                    seen.add(path)
                    items.append(j)
    base = b.api_url.rsplit("/jobs", 1)[0]
    site_url = (b.board_url or "").rstrip("/")
    out: list[Posting] = []
    details = 0
    for j in items:
        path = str(j.get("externalPath") or "")
        if not path or not j.get("title"):
            continue
        p = Posting(
            ext_id=path.rsplit("_", 1)[-1] if "_" in path else path, title=str(j["title"]), url=site_url + path,
            location=workday_location(j), country_hint=country.get(path), workplace_hint=_wp(j.get("remoteType")),
            posted_at=workday_posted(j.get("postedOn")), employment_text=str(j.get("timeType") or ""),
            company=b.company,
        )
        if details < WORKDAY_DETAILS and _WD_LOOKS_REMOTE.search(f"{path} {p.title} {p.location} {j.get('remoteType') or ''}"):
            details += 1
            try:
                info = _d((await http.get_json(base + path)).get("jobPostingInfo"))
            except SourceError:
                info = {}
            if info:
                locs = [info.get("location"), *(info.get("additionalLocations") or [])]
                p.location = "; ".join(str(x) for x in locs if x) or p.location
                p.country_hint = _d(_d(info.get("jobRequisitionLocation")).get("country")).get("alpha2Code") or p.country_hint
                p.description = plain_text(info.get("jobDescription"))
                p.workplace_hint = _wp(info.get("remoteType")) or p.workplace_hint
                p.employment_text = str(info.get("timeType") or p.employment_text)
                p.posted_at = _iso(info.get("startDate")) or p.posted_at
                if info.get("externalUrl"):
                    p.url = str(info["externalUrl"])
        out.append(p)
    return BoardResult(out, complete)


# ------------------------------------------------------------------ Amazon (20 Dec 2026)
_ISO3 = {"USA": "US", "IND": "IN", "GBR": "GB", "DEU": "DE", "JPN": "JP", "CAN": "CA", "BRA": "BR", "AUS": "AU",
         "MEX": "MX", "ESP": "ES", "FRA": "FR", "IRL": "IE", "ITA": "IT", "ISR": "IL", "SGP": "SG", "POL": "PL",
         "LUX": "LU", "ARE": "AE", "KOR": "KR", "EGY": "EG", "CHE": "CH", "CRI": "CR", "SAU": "SA", "ZAF": "ZA",
         "TWN": "TW", "SWE": "SE", "CZE": "CZ", "MYS": "MY", "NLD": "NL", "CHN": "CN", "ROU": "RO", "PHL": "PH",
         "VNM": "VN", "IDN": "ID", "TUR": "TR", "ARG": "AR", "CHL": "CL", "COL": "CO", "PER": "PE", "NZL": "NZ",
         "BEL": "BE", "AUT": "AT", "DNK": "DK", "FIN": "FI", "NOR": "NO", "PRT": "PT", "GRC": "GR", "HUN": "HU",
         "SVK": "SK", "UKR": "UA", "PAK": "PK", "BGD": "BD", "LKA": "LK", "KEN": "KE", "NGA": "NG", "MAR": "MA",
         "HKG": "HK", "THA": "TH", "QAT": "QA", "KWT": "KW", "BHR": "BH", "JOR": "JO", "SRB": "RS", "HRV": "HR"}


async def _amazon_pages(http: HttpClient, url: str, params: dict[str, Any]) -> tuple[list[dict], int, dict]:
    items: list[dict] = []
    hits, facets, offset = 0, {}, 0
    while offset < AMAZON_CAP:  # facets are only read from the first page
        data = await http.get_json(url, params={**params, "result_limit": AMAZON_PAGE, "offset": offset, "sort": "recent"})
        page = _items(data, "jobs")
        if offset == 0:
            hits, facets = int(data.get("hits") or 0), _d(data.get("facets"))
        items += [j for j in page if isinstance(j, dict)]
        offset += AMAZON_PAGE
        if len(page) < AMAZON_PAGE or offset >= hits:
            break
    return items, hits, facets


async def _amazon_facets(http: HttpClient, url: str, params: dict[str, Any]) -> dict:
    data = await http.get_json(url, params={**params, "result_limit": 1, "offset": 0})
    if not isinstance(data, dict) or "facets" not in data:
        raise SourceError(ErrorType.PARSER, "amazon: no facets in the search answer")
    return _d(data.get("facets"))


def _amazon_date(value: Any) -> str | None:
    try:  # 'December 18, 2026'
        return datetime.strptime(str(value).strip(), "%B %d, %Y").replace(tzinfo=UTC).isoformat()
    except ValueError:
        return _iso(value)


def _facet_values(facets: dict, key: str) -> list[tuple[str, int]]:
    return [(k, int(v)) for d in facets.get(key) or [] if isinstance(d, dict) for k, v in d.items()]


async def amazon(http: HttpClient, b: Board) -> BoardResult:
    """amazon.jobs, every country: one query per country, and per business category where a country passes 10,000."""
    url = b.api_url or "https://www.amazon.jobs/en/search.json"
    facets = await _amazon_facets(http, url, {"facets[]": "normalized_country_code"})
    jobs: dict[str, dict] = {}
    complete = True
    countries = _facet_values(facets, "normalized_country_code_facet")
    if not countries:
        raise SourceError(ErrorType.PARSER, "amazon: no countries in the search facets")
    for cc, n in countries:
        queries: list[dict[str, Any]] = [{"normalized_country_code[]": cc}]
        if n >= AMAZON_CAP:
            sub = await _amazon_facets(http, url, {"normalized_country_code[]": cc, "facets[]": "business_category"})
            queries = [{"normalized_country_code[]": cc, "business_category[]": cat} for cat, _ in _facet_values(sub, "business_category_facet")]
        for q in queries:
            got, hits, _ = await _amazon_pages(http, url, q)
            complete = complete and len(got) >= min(hits, AMAZON_CAP) and hits < AMAZON_CAP
            for j in got:
                jid = str(j.get("id_icims") or j.get("id") or "")
                if jid:
                    jobs.setdefault(jid, j)
    out = []
    for jid, j in jobs.items():
        path = str(j.get("job_path") or "")
        out.append(Posting(
            ext_id=jid, title=plain_text(j.get("title")), url=path if path.startswith("http") else f"https://www.amazon.jobs{path}",
            location=str(j.get("normalized_location") or j.get("location") or ""),
            country_hint=_ISO3.get(str(j.get("country_code") or "")), employment_text=str(j.get("job_schedule_type") or ""),
            posted_at=_amazon_date(j.get("posted_date")), company="Amazon",
            description=plain_text(f"{j.get('description_short') or ''} {j.get('basic_qualifications') or ''}"),
        ))
    return BoardResult(out, complete)


FETCHERS: dict[str, Callable[[HttpClient, Board], Awaitable[BoardResult]]] = {
    "greenhouse": greenhouse, "lever": lever, "ashby": ashby, "workable": workable, "recruitee": recruitee,
    "smartrecruiters": smartrecruiters, "personio": personio, "teamtailor": teamtailor, "bamboohr": bamboohr,
    "breezy": breezy, "pinpoint": pinpoint, "rippling": rippling, "remoteok": remoteok, "himalayas": himalayas,
    "workday": workday, "amazon": amazon,
}
AGGREGATORS = ("remoteok", "himalayas")
