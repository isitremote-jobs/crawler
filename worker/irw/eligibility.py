"""Answer "is it remote, and can I apply from my country?" for one posting.

Rules first (cheap, explainable). Rows that come back with ``confidence == "low"`` and
``workplace == "remote"`` are the ones the nightly LLM batch re-checks.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# ISO-2 code -> names/aliases matched as whole words (case-insensitive).
COUNTRIES: dict[str, tuple[str, ...]] = {
    "US": ("united states", "usa", "u.s.", "u.s.a.", "us-based", "us based", "america"),
    "CA": ("canada",),
    "MX": ("mexico", "méxico"),
    "BR": ("brazil", "brasil"),
    "AR": ("argentina",),
    "CO": ("colombia",),
    "CL": ("chile",),
    "PE": ("peru",),
    "BO": ("bolivia",),
    "UY": ("uruguay",),
    "PY": ("paraguay",),
    "EC": ("ecuador",),
    "VE": ("venezuela",),
    "GT": ("guatemala",),
    "CR": ("costa rica",),
    "DO": ("dominican republic",),
    "HN": ("honduras",),
    "SV": ("el salvador",),
    "GB": ("united kingdom", "uk", "u.k.", "england", "scotland", "great britain", "britain"),
    "IE": ("ireland",),
    "DE": ("germany", "deutschland"),
    "FR": ("france",),
    "ES": ("spain", "españa"),
    "PT": ("portugal",),
    "IT": ("italy",),
    "NL": ("netherlands", "the netherlands", "holland"),
    "BE": ("belgium",),
    "CH": ("switzerland", "schweiz", "suisse"),
    "AT": ("austria", "österreich"),
    "SE": ("sweden",),
    "NO": ("norway",),
    "DK": ("denmark",),
    "FI": ("finland",),
    "PL": ("poland",),
    "CZ": ("czech republic", "czechia"),
    "RO": ("romania",),
    "UA": ("ukraine",),
    "GR": ("greece",),
    "SK": ("slovakia", "slovak republic"),
    "HU": ("hungary",),
    "BG": ("bulgaria",),
    "HR": ("croatia",),
    "SI": ("slovenia",),
    "EE": ("estonia",),
    "LV": ("latvia",),
    "LT": ("lithuania",),
    "LU": ("luxembourg",),
    "MT": ("malta",),
    "CY": ("cyprus",),
    "RS": ("serbia",),
    "IS": ("iceland",),
    "TR": ("turkey", "türkiye"),
    "IL": ("israel",),
    "AE": ("united arab emirates", "uae", "dubai"),
    "SA": ("saudi arabia",),
    "QA": ("qatar",),
    "KW": ("kuwait",),
    "BH": ("bahrain",),
    "OM": ("oman",),
    "EG": ("egypt",),
    "NG": ("nigeria",),
    "KE": ("kenya",),
    "GH": ("ghana",),
    "MA": ("morocco",),
    "TN": ("tunisia",),
    "UG": ("uganda",),
    "RW": ("rwanda",),
    "ET": ("ethiopia",),
    "TZ": ("tanzania",),
    "ZA": ("south africa",),
    "IN": ("india",),
    "PK": ("pakistan",),
    "BD": ("bangladesh",),
    "LK": ("sri lanka",),
    "NP": ("nepal",),
    "PH": ("philippines",),
    "ID": ("indonesia",),
    "VN": ("vietnam", "viet nam"),
    "TH": ("thailand",),
    "MY": ("malaysia",),
    "SG": ("singapore",),
    "JP": ("japan",),
    "KR": ("south korea", "korea"),
    "CN": ("china",),
    "TW": ("taiwan",),
    "HK": ("hong kong",),
    "AU": ("australia",),
    "NZ": ("new zealand",),
}

# Codes we also accept as bare uppercase tokens in the *location* field only ("Remote - US").
UPPER_CODES = {"US", "USA", "UK", "UAE", "EU", "IN", "DE", "BR", "MX", "PH", "SG", "AU", "NZ", "CAN", "GBR", "IND"}
CODE_ALIASES = {"USA": "US", "UK": "GB", "UAE": "AE", "CAN": "CA", "GBR": "GB", "IND": "IN"}
US_STATES = ["AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA", "HI", "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY", "DC"]
# "Oklahoma City, OK" / "Remote, TX" / "Austin, TX 78701": a trailing US state code means US.
US_STATE_SUFFIX = re.compile(rf",\s*(?:{'|'.join(US_STATES)})(?:\s+\d{{5}})?\s*(?:,\s*(?:US|USA|United States))?\s*$")

# Full US state names in the *location* field ("Virginia", "Remote, Nevada") mean US. Georgia is left out (a country).
US_STATE_NAMES = re.compile(
    r"\b(?:alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|florida|hawaii|idaho|illinois"
    r"|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|massachusetts|michigan|minnesota|mississippi|missouri"
    r"|montana|nebraska|nevada|new hampshire|new jersey|new mexico|new york|north carolina|north dakota|ohio|oklahoma"
    r"|oregon|pennsylvania|rhode island|south carolina|south dakota|tennessee|texas|utah|vermont|virginia"
    r"|washington|west virginia|wisconsin|wyoming)\b",
    re.IGNORECASE,
)
NOT_A_COUNTRY = re.compile(r"\bnew mexico\b|\bnew britain\b", re.IGNORECASE)  # a US state and a US city, not MX / GB
# "Poland, OH", "Mexico, Missouri": a US town with a country's name. State codes that are also country codes a list could
# hold ("Mexico, CO") are left out.
US_TOWN = re.compile(
    r"\b(?i:poland|peru|mexico|brazil|denmark|norway|sweden|holland|china|scotland|england|ireland|italy|cyprus)\s*,\s*"
    r"(?:(?:OH|NY|CT|MO|ME|WI|KS|TX|IA|KY|MI|NJ|WV|FL|OK|NE|OR|VT)\b|(?i:ohio|new york|connecticut|missouri|maine|wisconsin"
    r"|kansas|texas|iowa|kentucky|michigan|new jersey|indiana|illinois|west virginia|florida|oklahoma|nebraska)\b)"
)
AMERICA_REGION = re.compile(r"\b(?:latin|south|central|north)\s+america\b|\bamericas\b", re.IGNORECASE)  # regions, not US

# US states/cities in a location strongly imply US-only for onsite or "Remote, CA" style strings.
US_HINTS = re.compile(
    r"\b(remote[,\s-]+(?:in\s+)?(?:al|ak|az|ar|ca|co|ct|fl|ga|il|ma|md|mi|mn|nc|nj|ny|oh|or|pa|tx|va|wa)\b"
    r"|new york|nyc|san francisco|sf bay area|bay area|seattle|austin|boston|chicago|los angeles|denver|atlanta|miami"
    r"|philadelphia|houston|dallas|phoenix|san diego|minneapolis|detroit|nashville|pittsburgh|salt lake city|raleigh)",
    re.IGNORECASE,
)

_CA_PROVINCE = re.compile(
    r"^\s*(?:ON|QC|BC|AB|MB|SK|NS|NB|NL|PE)\b|\b(?i:ontario|qu[eé]bec|british columbia|alberta|manitoba|saskatchewan"
    r"|nova scotia|new brunswick)\b"
)
# A city alone in the location ("Berlin; Leipzig") still places the job.
CITY_COUNTRY = {
    "berlin": "DE", "münchen": "DE", "munich": "DE", "hamburg": "DE", "frankfurt": "DE", "köln": "DE", "cologne": "DE",
    "düsseldorf": "DE", "stuttgart": "DE", "leipzig": "DE", "dresden": "DE", "hannover": "DE", "nürnberg": "DE",
    "wien": "AT", "vienna": "AT", "graz": "AT", "linz": "AT", "salzburg": "AT", "zürich": "CH", "zurich": "CH",
    "basel": "CH", "bern": "CH", "genf": "CH", "geneva": "CH", "lausanne": "CH", "amsterdam": "NL", "rotterdam": "NL",
    "utrecht": "NL", "den haag": "NL", "eindhoven": "NL", "madrid": "ES", "barcelona": "ES", "valencia": "ES",
    "paris": "FR", "lyon": "FR", "milano": "IT", "milan": "IT", "roma": "IT", "rome": "IT", "lisbon": "PT", "lisboa": "PT",
    "porto": "PT", "london": "GB", "manchester": "GB", "dublin": "IE", "stockholm": "SE", "göteborg": "SE",
    "gothenburg": "SE", "malmö": "SE", "copenhagen": "DK", "københavn": "DK", "oslo": "NO", "helsinki": "FI",
    "warsaw": "PL", "warszawa": "PL", "kraków": "PL", "krakow": "PL", "prague": "CZ", "praha": "CZ", "budapest": "HU",
    "bucharest": "RO", "brussels": "BE", "bruxelles": "BE", "antwerp": "BE", "toronto": "CA", "vancouver": "CA",
    "montreal": "CA", "bangalore": "IN", "bengaluru": "IN", "mumbai": "IN", "pune": "IN", "hyderabad": "IN",
    "chennai": "IN", "gurgaon": "IN", "gurugram": "IN", "noida": "IN", "new delhi": "IN", "singapore": "SG",
    "sydney": "AU", "melbourne": "AU", "tel aviv": "IL", "dubai": "AE", "são paulo": "BR", "sao paulo": "BR",
    "mexico city": "MX", "buenos aires": "AR", "tokyo": "JP", "new york": "US", "san francisco": "US",
}

REGIONS: dict[str, frozenset[str]] = {
    "EUROPE": frozenset(["GB", "IE", "DE", "FR", "ES", "PT", "IT", "NL", "BE", "CH", "AT", "SE", "NO", "DK", "FI", "PL", "CZ", "RO", "UA", "GR",
                         "SK", "HU", "BG", "HR", "SI", "EE", "LV", "LT", "LU", "MT", "CY", "RS", "IS"]),
    "EU": frozenset(["IE", "DE", "FR", "ES", "PT", "IT", "NL", "BE", "AT", "SE", "DK", "FI", "PL", "CZ", "RO", "GR",
                     "SK", "HU", "BG", "HR", "SI", "EE", "LV", "LT", "LU", "MT", "CY"]),
    "MIDDLE_EAST": frozenset(["IL", "AE", "SA", "TR", "EG", "QA", "KW", "BH", "OM"]),
    "AFRICA": frozenset(["NG", "KE", "ZA", "EG", "GH", "MA", "TN", "UG", "RW", "ET", "TZ"]),
    "NORTH_AMERICA": frozenset(["US", "CA", "MX"]),
    "LATAM": frozenset(["MX", "BR", "AR", "CO", "CL", "PE", "BO", "UY", "PY", "EC", "VE", "GT", "CR", "DO", "HN", "SV"]),
    "APAC": frozenset(["IN", "PK", "BD", "LK", "NP", "PH", "ID", "VN", "TH", "MY", "SG", "JP", "KR", "CN", "TW", "HK", "AU", "NZ"]),
    "ASIA": frozenset(["IN", "PK", "BD", "LK", "NP", "PH", "ID", "VN", "TH", "MY", "SG", "JP", "KR", "CN", "TW", "HK"]),
}
REGIONS["EMEA"] = REGIONS["EUROPE"] | REGIONS["MIDDLE_EAST"] | REGIONS["AFRICA"]
REGIONS["AMERICAS"] = REGIONS["NORTH_AMERICA"] | REGIONS["LATAM"]

REGION_WORDS: dict[str, tuple[str, ...]] = {
    "EMEA": ("emea",),
    "EUROPE": ("europe", "european"),
    "EU": ("eu", "european union"),
    "APAC": ("apac", "asia pacific", "asia-pacific"),
    "ASIA": ("asia",),
    "LATAM": ("latam", "latin america", "south america"),
    "NORTH_AMERICA": ("north america",),
    "AMERICAS": ("americas",),
    "AFRICA": ("africa",),
    "MIDDLE_EAST": ("middle east", "mena"),
}

# In the short location field "global"/"anywhere" is a clear signal.
WORLDWIDE = re.compile(
    r"\b(anywhere|worldwide|world-wide|global(?:ly)?|work from anywhere|any (?:location|country|timezone)"
    r"|all countries|fully distributed|location[- ]independent)\b",
    re.IGNORECASE,
)
# "Global"/"Worldwide"/"All countries" on their own are not a work mode: "Global r2p Group", "Bonifacio Global City",
# a deployed security officer posted "Worldwide". In the location they make a job remote only with remote evidence
# elsewhere; these stronger phrases are a work mode by themselves.
WORLDWIDE_STRONG = re.compile(
    r"\b(anywhere|work from anywhere|any (?:location|country|timezone)|fully distributed|location[- ]independent)\b",
    re.IGNORECASE,
)
WORLDWIDE_ONLY = re.compile(r"(?:\W*(?:worldwide|world-wide|weltweit|global(?:ly)?|all countries)\W*)+", re.IGNORECASE)
# A ship is the workplace: "Remote, VIKING OCEAN CRUISES, worldwide" (the ATS remote flag is wrong for crew jobs).
SHIPBOARD = re.compile(r"\b(?:cruises?|cruise lines?|voyages|on ?board|vessels?|shipboard|seafarers?|at sea)\b", re.IGNORECASE)
# Title says the job itself is worldwide: "AI Research Engineer - 100% Remote Worldwide" beats a list of sample cities.
TITLE_WORLDWIDE = re.compile(r"\bremote\W{1,3}(?:worldwide|anywhere|global(?:ly)?)\b|\b(?:worldwide|anywhere|global)\W{1,3}remote\b"
                             r"|\bwork from anywhere\b", re.IGNORECASE)
WFA_ONLY = re.compile(r"work from anywhere", re.IGNORECASE)
ANY_OFFICE = re.compile(r"\bany location\b", re.IGNORECASE)
# "Senior Engineer - Remote, Latin America": the place right after "remote" in a title is where the job is open.
TITLE_REMOTE_PLACE = re.compile(r"\bremote\s*(?:[,:(\-–—|/]\s*|\s(?:in|within|from)\s+)(?:only\s+)?(?P<p>[^()|;\[\]]{2,40})",
                                re.IGNORECASE)
# "Engineer - Remote US Only", "(Ukraine only)", "[EU only]": the place just before (or after) "only" in the title.
TITLE_ONLY = re.compile(r"\bonly\b", re.IGNORECASE)
_TITLE_SEG = re.compile(r"[(\[\]|\-–—,:/*]")
# A list of US state codes ("NJ, NY, PA, CT, DE only"): the place is those states, read elsewhere.
_US_STATE_LIST = re.compile(rf"\b(?:{'|'.join(US_STATES)})\s*,\s*(?:{'|'.join(US_STATES)})\b")


def _title_only_place(title: str) -> tuple[set[str], set[str], str] | None:
    """Countries/regions a title limits the job to with "X only" / "only X", or None."""
    for m in TITLE_ONLY.finditer(title):
        for seg in (_TITLE_SEG.split(title[:m.start()])[-1], _TITLE_SEG.split(title[m.end():])[0]):
            if not seg.strip():
                continue
            # Codes only for the unambiguous ones: "NJ, NY, PA, CT, DE only" is Delaware, not Germany.
            cs = _find_countries(seg, allow_codes=False)
            cs |= {CODE_ALIASES.get(t, t) for t in re.findall(r"\b(?:US|USA|UK|UAE)\b", seg.replace(".", ""))}
            rs = _find_regions(seg, allow_codes=True)
            if (cs or rs) and not _US_STATE_LIST.search(title[:m.start()]):
                return cs, rs, (seg.strip() + " only")[:160]
            if cs or rs:
                return None
    return None


# The posting says this job (not the company) is open anywhere: overrides a country the ATS forces into the location
# ("This is a remote position available anywhere in the world! Linkedin makes us show a country").
JOB_ANYWHERE = re.compile(
    r"\b(?:this|the)\s+(?:is\s+an?\s+)?(?:fully\s+|100%\s+)?(?:remote\s+)?(?:role|position|job|opportunity)\s+(?:is\s+)?"
    r"(?:fully\s+)?(?:remote\s+(?:and\s+)?)?(?:available|open)\s+(?:to\s+(?:candidates|applicants|people|anyone)\s+)?"
    r"(?:from\s+|located\s+)?anywhere in the world\b",
    re.IGNORECASE,
)
# An ATS remote flag on a job whose text describes a hybrid set-up ("Hybrid working mode", "hybrides Modell mit
# Home-Office") is hybrid, unless the text also offers remote outright (REMOTE_OPTION).
HYBRID_BODY = re.compile(
    r"\bhybrid(?:e[sn]?)?[\s-]+(?:working|work|model|modell|set-?up|arrangement|schedule|arbeiten"
    r"|arbeitsmodell|werken|way of working)\b|\b(?:we|wir)\s+(?:work|werken|arbeiten)\s+hybride?\b",
    re.IGNORECASE,
)
# Required office days are hybrid even when the text calls it remote: "Full remote, con presenza in ufficio circa
# 4 volte al mese", "in the office two days a week". Weekly, or at least twice a month (a monthly meetup stays remote).
OFFICE_DAYS = re.compile(
    r"\b(?:in(?:to)? (?:the |our )?office|in[- ]person|presenza in ufficio|im büro|en (?:la )?oficina|au bureau)\b[^.\n]{0,60}?"
    r"(?:\b(?:\d+|one|two|three|four|once|twice)\b[^.\n]{0,12}?\b(?:a|per|each|every|pro|por|par)\s+(?:week|woche|semana|semaine)\b"
    r"|\b(?:[2-9]|two|three|four|twice)\b[^.\n]{0,12}?\b(?:a|per|each|every|al|pro|por|par)\s+(?:month|mese|monat|mes|mois)\b)",
    re.IGNORECASE,
)
TITLE_FULLY_REMOTE = re.compile(r"\b(?:fully|100\s?%)\s+remote\b", re.IGNORECASE)
REMOTE_OPTION = re.compile(r"\b(?:remote or hybrid|hybrid or remote|remote/hybrid|hybrid/remote|fully remote|100\s?% remote"
                           r"|remote[- ]first|full remote)\b", re.IGNORECASE)
# In a description, "global"/"anywhere" appear in company blurbs, so only explicit phrases count.
WORLDWIDE_BODY = re.compile(
    r"\b(work (?:remotely )?from anywhere|remote(?:ly)? from anywhere|anywhere in the world|worldwide remote"
    r"|remote[- ]worldwide|hire (?:from|in) any country|location[- ]independent|fully distributed (?:team|company))\b",
    re.IGNORECASE,
)
REMOTE = re.compile(r"\b(remote|work from home|wfh|telecommut\w*|distributed team|home[- ]based|homeoffice|home office)\b", re.IGNORECASE)
# In a title, "remote" must be a work-mode marker, not a product word ("Remote SIM Provisioning").
REMOTE_TITLE = re.compile(
    r"\((?:[^)]*[\s/,-])?(?:remote|wfh)(?:[\s/,-][^)]*)?\)|[-–—|,:]\s*(?:fully\s+|100\s?%\s+)?remote\s*(?:$|[(\[,|/–—-])|^\s*remote\s*[-–—|:,]"
    r"|\bremote\s*$|\b(?:fully|100\s?%)\s+remote\b|\bwork from home\b|\bwfh\b",
    re.IGNORECASE,
)
HYBRID = re.compile(r"\bhybrid\b", re.IGNORECASE)
NOT_REMOTE = re.compile(r"\b(not (?:a )?remote|no remote|on-?site only|in[- ]office)\b", re.IGNORECASE)

# "must be located in X", "authorized to work in X", "candidates based in X", "X residents only".
_SPAN = r"(?:[^.;\n]|\.(?=\S)){2,80}"  # up to the end of the sentence, keeping "U.S." whole
RESTRICT = re.compile(
    rf"(?:must|should|need to|required to)\s+(?:be\s+)?(?:located|based|residing|reside|live|living)\s+(?:in|within)\s+(?P<a>{_SPAN})"
    rf"|(?:authori[sz]ed|eligible|legally able|permitted)\s+to\s+work\s+in\s+(?P<b>{_SPAN})"
    r"|(?:candidates|applicants|people|team members|professionals|experts|engineers|developers|freelancers|contractors"
    rf"|individuals|talent)\s*,?\s+(?:who\s+are\s+)?(?:based|located|residing)\s+in\s+(?P<c>{_SPAN})"
    rf"|(?:open|available)\s+(?:only\s+)?to\s+(?:candidates|applicants|residents)\s+(?:in|of|from)\s+(?P<d>{_SPAN})"
    # a requirement bullet: "- Based in the EU or UK"
    rf"|\n[ \t]*[-•▪*·][ \t]*(?:must\s+be\s+|be\s+)?(?:based|located|residing)\s+in\s+(?P<e>{_SPAN})"
    # "Full-time · Remote (United States)"
    r"|\bremote\s*\((?P<f>[^)\n]{2,40})\)"
    # "deutschlandweit remote", "Einsätze quer durch Deutschland"
    r"|\b(?P<g>deutschland|österreich|schweiz)weit\b|\b(?:in\s+ganz(?:em|er)?|quer\s+durch(?:\s+ganz)?)\s+(?P<h>deutschland|österreich|der\s+schweiz)\b"
    # "a full UK driving licence": the job is done in that country
    r"|\b(?:full|valid|clean|current)\s+(?P<i>UK|U\.K\.|US|U\.S\.|[a-z]+)\s+driv(?:ing|er'?s)\s+licen[cs]e",
    re.IGNORECASE,
)
# "X residents only": found forwards, then the 30 chars before it are the place (a look-behind scan is too slow).
RESTRICT_WORDS = ("located", "based", "resid", "live", "living", "work in", "open to", "available to", "remote (", "remote(",
                  "weit", "ganz", "quer", "licen")
RESTRICT_ONLY = re.compile(r"\b(?:residents|citizens)\s+only\b", re.IGNORECASE)
TIMEZONE_US = re.compile(r"\b(?:est|edt|pst|pdt|cst|mst|eastern|pacific|central)\s+(?:time|hours|timezone|time zone)\b", re.IGNORECASE)
TIMEZONE_EU = re.compile(r"\b(?:cet|cest|gmt|bst|utc\s?[+-]\s?[0-3])\b", re.IGNORECASE)
VISA = re.compile(r"\b(visa sponsorship|sponsor(?:ship)? (?:is )?(?:available|provided)|we sponsor visas?)\b", re.IGNORECASE)
NO_VISA = re.compile(r"\b(no visa sponsorship|unable to sponsor|cannot sponsor|not able to sponsor|without sponsorship)\b", re.IGNORECASE)


# A perk, not the job's location: "up to 25 days a year from anywhere", "4 Wochen im Jahr work from anywhere".
PERK = re.compile(
    r"\b(?:\d+|one|two|three|four|six|a few)\s+(?:days?|weeks?|months?|tage[n]?|wochen|monat\w*)\b|\b(?:per|a|each|every|pro|im)\s+(?:year|jahr)\b",
    re.IGNORECASE,
)
# "anywhere in the world" on its own is often about customers ("serving vessels anywhere in the world").
ABOUT_WORK = re.compile(r"\b(?:work\w*|remote\w*|hir\w+|based|locat\w+|live|candidates?|apply|job|role|position|team)\b", re.IGNORECASE)
AFTER_ANYWHERE = re.compile(r"\s*(?:in|within|across)\s+(?:the\s+)?((?:[^.;,!\n]|\.(?=\S)){2,40})", re.IGNORECASE)
# Terms that only exist for US jobs: tax forms, export control, US state licences.
US_ONLY = re.compile(
    r"\bW-2\b|\bITAR\b|\bU\.S\. persons?\b|\b1099\b(?=[^.\n]{0,30}\b(?:contract\w*|position|role|basis|independent))"
    r"|^\s*1099\b|\b(?:U\.?S\.? )?state licen(?:s|c)ure\b|\blicen[sc]e (?:\w+ ){0,3}in (?:at least one |any |a )?U\.?S\.? state\b",
    re.IGNORECASE,
)


def _worldwide_in_body(body: str, e: Eligibility) -> str | None:
    """First worldwide phrase in the body that is about the job. "Anywhere in Europe" sets regions on ``e`` instead."""
    for m in WORLDWIDE_BODY.finditer(body):
        before = re.split(r"[.!?]\s|\n", body[max(0, m.start() - 60):m.start()])[-1]
        around = before + " " + re.split(r"[.!?]\s|\n", body[m.end():m.end() + 40])[0]
        if PERK.search(around):
            continue
        if m.group(0).lower() == "anywhere in the world" and not ABOUT_WORK.search(body[max(0, m.start() - 50):m.start()]):
            continue
        if re.match(r"\s+(?:policy|policies|days?|weeks?|months?)\b", body[m.end():m.end() + 12], re.IGNORECASE):
            continue  # "hybrid working and a work from anywhere policy" is a perk
        after = AFTER_ANYWHERE.match(body, m.end())
        if after:
            place = after.group(1) + "."  # keeps "U.S." whole
            cs = _find_countries(place, allow_codes=True)
            rs = _find_regions(place, allow_codes=True)
            if cs or rs:
                e.countries |= cs
                e.regions |= rs
                e.evidence = (m.group(0) + after.group(0))[:160]
                return None
            if not after.group(1).lower().startswith(("world", "globe")):
                continue  # "anywhere in a EU country", "anywhere in your state": a place we can't read
        return m.group(0)
    return None


# IN and DE are countries (India, Germany) and US states (Indiana, Delaware). 19 Dec 2026: "Indianapolis, IN, United
# States" was marked open to India, and "Wilmington, DE" to Germany. The code is the state when the text names the US,
# a ZIP code follows it, it sits in a list of state codes, or the city before it is in that state.
STATE_OR_COUNTRY = {
    "IN": {"indianapolis", "fort wayne", "evansville", "south bend", "carmel", "fishers", "bloomington", "hammond", "gary",
           "lafayette", "west lafayette", "muncie", "terre haute", "kokomo", "anderson", "noblesville", "greenwood",
           "elkhart", "mishawaka", "jeffersonville", "crane", "notre dame", "corydon", "plainfield", "valparaiso",
           "westfield", "zionsville", "warsaw", "new albany", "merrillville", "goshen", "columbus", "richmond",
           "cincinnati", "indiana"},
    "DE": {"wilmington", "dover", "newark", "milford", "middletown", "smyrna", "georgetown", "lewes", "seaford",
           "new castle", "rehoboth beach", "delaware"},
}
# 24 Dec 2026: "Nappanee, IN", "IN - Pittsboro", "RPSNA Evansville IN" (Indiana towns) were read as India and reached
# the India lists and Telegram posts. "IN" now means India only when the place also names somewhere in India: a city,
# a state, an Indian state code next to it ("IN KA BANGALORE", "Gurugram, HR, IN"), or a known Indian office park.
# A bare "IN" with no other place ("Remote - IN") still reads as India.
INDIA_PLACES = (
    "bangalore|bengaluru|chennai|madras|pune|mumbai|bombay|hyderabad|secunderabad|delhi|new delhi|gurgaon|gurugram|noida"
    "|greater noida|ghaziabad|faridabad|manesar|kolkata|calcutta|ahmedabad|gandhinagar|vadodara|baroda|surat|rajkot|jaipur"
    "|lucknow|kanpur|varanasi|agra|chandigarh|mohali|panchkula|ludhiana|amritsar|indore|bhopal|nagpur|nashik|aurangabad"
    "|thane|navi mumbai|kochi|cochin|trivandrum|thiruvananthapuram|kozhikode|calicut|thrissur|coimbatore|madurai|trichy"
    "|tiruchirappalli|tiruppur|hosur|vellore|mysore|mysuru|mangalore|mangaluru|hubli|belgaum|belagavi|visakhapatnam"
    "|vizag|vijayawada|guntur|tirupati|warangal|bhubaneswar|cuttack|patna|ranchi|jamshedpur|raipur|guwahati|dehradun"
    "|goa|panaji|pondicherry|puducherry|sriperumbudur|oragadam|chengalpattu|kanchipuram|siruseri|whitefield"
    "|electronic city|ecity|jigani|attibele|yelahanka|hinjewadi|hinjawadi|kharadi|baner|magarpatta|bhosari|chakan"
    "|ranjangaon|talegaon|pimpri|chinchwad|loni|powai|andheri|vikhroli|malad|gachibowli|madhapur|hitec city|kondapur"
    "|cyber city|manyata|mehsana|bhagalpur|pithampur|neemrana|bawal|sanand|halol|dahej|vapi"
    "|karnataka|maharashtra|tamil nadu|telangana|andhra pradesh|kerala|gujarat|rajasthan|haryana|punjab|uttar pradesh"
    "|west bengal|odisha|orissa|madhya pradesh|bihar|jharkhand|assam|uttarakhand|himachal|chhattisgarh"
)
# Case-sensitive edges, so run-together ATS codes still match: "INBangaloreRMZ Galleria", "IND_Pune_Maharashtra".
_INDIA_PLACE = re.compile(rf"(?<![a-z])(?i:{INDIA_PLACES})(?![a-z])")
_INDIA_STATE_CODE = r"(?:KA|TN|TS|TG|HR|UP|MH|DL|GJ|RJ|KL|AP|WB|OD|MP|PB|CH|GA|BR|JH|UK|AS)"
_INDIA_CODED = re.compile(rf"\bIN[\s.\-:,]+{_INDIA_STATE_CODE}\b|\b{_INDIA_STATE_CODE}[\s,]+IN\b")
# What is left after taking out the code and words that are not places: if anything is left, it is a town name.
_NOT_A_PLACE = re.compile(r"\b(?:IN|remote|hybrid|on-?site|onsite|home|office|customer|site|field|based|work|from)\b|[^a-z]",
                          re.IGNORECASE)


def names_india(text: str) -> bool:
    """True when ``text`` names a place in India, beyond the bare code "IN"."""
    return bool(re.search(r"\bindia\b", text, re.I) or _INDIA_PLACE.search(text) or _INDIA_CODED.search(text))


_NAMES_US = re.compile(r"\b(?:US|USA|U\.S\.A?\.?)(?![a-z])|\bunited states\b", re.IGNORECASE)
_STATE_CODE_NEAR = re.compile(rf"\b(?:{'|'.join(c for c in US_STATES if c not in STATE_OR_COUNTRY)})\b")
_ANY_STATE = re.compile(rf"\b(?:{'|'.join(US_STATES)})\b")
_REMOTE_STATE = re.compile(
    rf"remote\s*[-\u2013:]\s*(?:{'|'.join(c for c in US_STATES if c not in STATE_OR_COUNTRY)})\b", re.I
)


def _is_us_state(text: str, m: re.Match[str], home: str | None = None) -> bool:
    """True when the "IN" / "DE" at ``m`` is the US state, not the country. ``home`` = the ATS's own country field."""
    before, after = text[:m.start()], text[m.end():]
    abroad = names_india(text) if m.group(0) == "IN" else any(c == "DE" and n in text.lower() for n, c in CITY_COUNTRY.items())
    # 27 Dec 2026: "RI - Work from home; DE - Work from home; IN - Work from home" (CVS Health) read as Germany and India.
    if not abroad and (home == "US" or len(set(_STATE_CODE_NEAR.findall(text))) >= 2):
        return True
    if _NAMES_US.search(text) or re.match(r"\s+\d{5}\b", after):
        return True
    # "Remote (SC, NC, IL, CO, DE, MD, OH)": the neighbours are state codes.
    if re.search(rf"\b(?:{'|'.join(US_STATES)})\s*,\s*$", before) and _STATE_CODE_NEAR.search(before[-6:]):
        return True
    if (n := re.match(rf"\s*,\s*({'|'.join(US_STATES)})\b", after)) and n.group(1) not in STATE_OR_COUNTRY:
        return True
    # "Remote - IN; Remote - MI": the same "Remote - XX" shape names a state that can only be a state.
    if re.search(r"remote\s*[-\u2013:]\s*$", before, re.I) and _REMOTE_STATE.search(text):
        return True
    city = re.split(r"[,;|/(]", before.rstrip(" ,"))[-1].strip().lower()
    if city in STATE_OR_COUNTRY[m.group(0)]:
        return True
    # "IN" beside a town that is not in India: Indiana ("Nappanee, IN", "IN - Pittsboro", "ACD Goshen IN").
    return m.group(0) == "IN" and len(text) <= 160 and not names_india(text) and bool(_NOT_A_PLACE.sub("", text))


def _find_countries(text: str, *, allow_codes: bool, home: str | None = None) -> set[str]:
    found: set[str] = set()
    text = US_TOWN.sub(" ", text)
    low = f" {AMERICA_REGION.sub(' ', NOT_A_COUNTRY.sub(' ', text.lower()))} "
    for code, names in COUNTRIES.items():
        for name in names:
            if re.search(rf"(?<![a-z]){re.escape(name)}(?![a-z])", low):
                found.add(code)
                break
    if allow_codes:
        for m in re.finditer(r"\b[A-Z]{2,3}\b", text):
            tok = m.group(0)
            if tok in UPPER_CODES and tok != "EU" and not (tok in STATE_OR_COUNTRY and _is_us_state(text, m, home)):
                found.add(CODE_ALIASES.get(tok, tok))
    return found


def _find_regions(text: str, *, allow_codes: bool) -> set[str]:
    found: set[str] = set()
    low = text.lower()
    for region, words in REGION_WORDS.items():
        for w in words:
            if w == "eu":
                if allow_codes and re.search(r"\bEU\b", text):
                    found.add("EU")
                continue
            if re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", low):
                found.add(region)
                break
    return found


@dataclass
class Eligibility:
    workplace: str = "unknown"  # remote | hybrid | onsite | unknown
    worldwide: bool = False
    countries: set[str] = field(default_factory=set)
    regions: set[str] = field(default_factory=set)
    timezone: str | None = None  # "americas" | "europe" when only a timezone overlap is required
    visa: bool | None = None
    confidence: str = "low"  # high | medium | low
    evidence: str = ""

    def allowed(self) -> set[str]:
        out = set(self.countries)
        for r in self.regions:
            out |= REGIONS.get(r, frozenset())
        return out

    def eligible(self, country: str) -> bool | None:
        """True / False / None (unclear) for a visitor in ``country`` (ISO-2)."""
        country = country.upper()
        if self.workplace != "remote":
            return country in self.countries if self.countries else None
        if self.worldwide:
            return True
        allowed = self.allowed()
        if allowed:
            return country in allowed
        if self.timezone == "americas":
            return country in REGIONS["AMERICAS"] or None
        if self.timezone == "europe":
            return country in REGIONS["EMEA"] or None
        return None

    def label(self, country: str) -> str:
        ok = self.eligible(country)
        if self.workplace == "unknown":
            return "Workplace not stated"
        if self.workplace != "remote":
            return self.workplace.capitalize()
        if ok is True:
            return f"✓ Remote, open to {country.upper()}"
        if ok is False:
            where = "worldwide" if self.worldwide else ", ".join(sorted(self.countries | self.regions)) or "elsewhere"
            return f"✗ Remote, {where} only"
        return "Remote, eligibility unclear"


def _remote_in_body(body: str) -> bool:
    """Any "remote"/"home office" in the text that is not a perk ("3 Wochen pro Jahr remote weltweit")."""
    return any(not PERK.search(body[max(0, m.start() - 60):m.end() + 40]) for m in REMOTE.finditer(body))


_REST_STATE = re.compile(rf"\s*({'|'.join(US_STATES)})\b")


def _city_countries(location: str) -> set[str]:
    """Countries of the known cities in a location like "Berlin; Leipzig; München"."""
    out = set()
    for seg in re.split(r"[;|/]", location):
        city, _, rest = seg.partition(",")
        c = CITY_COUNTRY.get(city.strip().lower())
        if c and c != "CA" and _CA_PROVINCE.search(rest):  # "London, Ontario"
            c = "CA"
        elif c and c != "US" and (US_STATE_NAMES.search(rest) or ((st := _REST_STATE.match(rest)) and st.group(1) != c)):
            c = "US"  # "Paris, TX"
        if c:
            out.add(c)
    return out


# Words in a location that name no place; what is left after them is a place ("Anywhere in Québec", "Iraq (Anywhere)").
_NO_PLACE = re.compile(
    r"\b(?:anywhere|worldwide|world-wide|weltweit|global(?:ly)?|all countries|any (?:country|timezone)|fully distributed"
    r"|location[- ]independent|in the world|(?:100\s?%|fully)?\s*remote(?:ly)?|home[- ]based|work(?:ing)?|from|home|position|only)\b|[\W\d_]",
    re.IGNORECASE,
)


def _open_segment(location: str) -> bool:
    """True when one listed place is only "Worldwide" / "Remote (Global)" / "Work from anywhere"."""
    return any(WORLDWIDE.search(s) and not _NO_PLACE.sub("", s) for s in re.split(r"[;|]", location))


def classify(
    *,
    title: str = "",
    location: str = "",
    description: str = "",
    workplace_hint: str | None = None,
    remote_hint: bool | None = None,
    country_hint: str | None = None,
) -> Eligibility:
    """``workplace_hint``/``remote_hint`` come from structured ATS fields (Ashby/Lever workplaceType,
    Recruitee remote, Workable telecommuting) and win over text. ``country_hint`` = the ISO-2 country in the ATS's own
    field: it settles what a location line leaves open, and never replaces a country the line names."""
    home = country_hint if country_hint and country_hint != "XX" else None
    e = Eligibility()
    head = f"{title} | {location}"
    body = description[:6000]

    # Where: the location field is the strongest signal.
    e.countries |= _find_countries(location, allow_codes=True, home=home)
    e.regions |= _find_regions(location, allow_codes=True)
    # "Buenos Aires, AR", "Bogotá, CO", "Sliema, MT", "Perth, WA": the code is the country (or an Australian state), not a US one.
    code = re.search(r",\s*([A-Z]{2})\s*$", location)
    if home not in (None, "US", "CA") and code and not e.countries and not US_HINTS.search(location) \
            and (code.group(1) == home or (home == "AU" and code.group(1) == "WA")):
        e.countries.add(home)
    if (US_HINTS.search(location) or US_STATE_SUFFIX.search(location) or US_STATE_NAMES.search(location) or _US_STATE_LIST.search(location)) and not e.countries:
        e.countries.add("US")
    # "Telecommuter GA; Telecommuter MN; Telecommuter DE": a list of state codes with no country is the US.
    # With the US as the ATS's country, one code is enough ("Remote-DE"), also beside places abroad ("Austin, TX; Berlin, DE").
    if home == "US":
        if (_STATE_CODE_NEAR if e.countries else _ANY_STATE).search(location) and not names_india(location):
            e.countries.add("US")
    elif not e.countries and not names_india(location) and len(set(_STATE_CODE_NEAR.findall(location))) >= 3:
        e.countries.add("US")
    cities = _city_countries(location)
    if e.countries or e.regions:  # "Paris; Madrid; Malta": every listed place counts
        e.countries |= cities
        cities = set()
    # A city-only location ("Toronto") is used last, so "work from anywhere in the world" in the body still wins.
    placed = bool(e.countries or e.regions or cities)

    text_remote = bool(REMOTE.search(location) or REMOTE_TITLE.search(title) or WORLDWIDE_STRONG.search(location))
    # A location that is nothing but "Global" / "Worldwide / Weltweit" is the board's remote marker; "Global" inside other
    # words ("Global r2p Group", "bundesweit/global", "Bonifacio Global City") is not a work mode by itself.
    if WORLDWIDE_ONLY.fullmatch(location.strip()):
        text_remote = True
    weak_worldwide = bool(WORLDWIDE.search(location)) and not text_remote
    # "Hybrid (Boston, MA); Remote (United States)": a remote option is offered.
    remote_option = HYBRID.search(location) and any(REMOTE.search(s) and not HYBRID.search(s) for s in re.split(r"[;|]", location))
    hint = (workplace_hint or "").lower().replace("_", "").replace("-", "")
    if SHIPBOARD.search(location):
        e.workplace, e.confidence = "onsite", "medium"
    elif hint in {"remote"} or remote_hint is True:
        e.workplace, e.confidence = "remote", "high"
        if not text_remote and (OFFICE_DAYS.search(body) or (HYBRID_BODY.search(body) and not REMOTE_OPTION.search(body))):
            e.workplace, e.confidence = "hybrid", "medium"
    elif hint == "hybrid" and TITLE_FULLY_REMOTE.search(title):
        e.workplace, e.confidence = "remote", "medium"
    elif hint == "hybrid":
        e.workplace, e.confidence = "hybrid", "high"
    elif hint in {"onsite", "inoffice", "office"}:
        e.workplace, e.confidence = "onsite", "high"
    elif remote_option:
        e.workplace, e.confidence = "remote", "medium"
    elif HYBRID.search(head):
        e.workplace, e.confidence = "hybrid", "medium"
    elif text_remote or (weak_worldwide and _remote_in_body(body)):
        e.workplace, e.confidence = "remote", "medium"
    elif NOT_REMOTE.search(body):
        e.workplace, e.confidence = "onsite", "medium"
    elif weak_worldwide and not placed:
        pass  # "Global" with no place and no work mode: not stated
    elif location.strip():
        e.workplace = "remote" if re.search(r"\b(?:fully|100\s?%) remote\b|\bthis (?:is a|role is) remote\b", body[:1500], re.IGNORECASE) else "onsite"
        e.confidence = "low"

    if e.workplace == "remote":
        m = TITLE_REMOTE_PLACE.search(title)
        if m:
            e.countries |= _find_countries(m.group("p"), allow_codes=True)
            e.regions |= _find_regions(m.group("p"), allow_codes=True)
        if not (e.countries or e.regions or WORLDWIDE.search(title)):
            e.regions |= _find_regions(title, allow_codes=True)
    if WORLDWIDE.search(location) and not (e.countries or e.regions):
        # "Any Location / Remote" is an ATS label for "any of our offices" (27 Dec 2026: 110 jobs of a US government
        # contractor were called worldwide), and "Iraq (Anywhere)" is one country: the ATS's country says which.
        if ANY_OFFICE.search(location) or (home and not _open_segment(location)):
            if home:
                e.countries.add(home)
        elif re.search(r"\bcontiguous\b", location, re.IGNORECASE):
            e.countries.add("US")
        else:
            e.worldwide = True
        e.evidence = location
    if e.workplace == "remote" and (m := TITLE_WORLDWIDE.search(title)):
        # "Remote (Anywhere in the U.S.)", "100% remote Worldwide - LATAM": the place after it wins, unless it is only
        # a working-hours overlap ("Worldwide - LATAM OR APAC timezone").
        rest = re.split(r"[)\]|]", title[m.end():], maxsplit=1)[0] + "."
        if re.search(r"time\s?zones?|\btz\b|\bhours\b", rest, re.IGNORECASE):
            rest = ""
        cs, rs = _find_countries(rest, allow_codes=True), _find_regions(rest, allow_codes=True)
        if cs or rs:
            e.countries |= cs
            e.regions |= rs
        elif WFA_ONLY.fullmatch(m.group(0)) and (e.countries or e.regions):
            pass  # "Dietitian - Work from Anywhere" posted in Wyoming: from home, in the country the location names
        else:
            e.worldwide, e.countries, e.regions, e.evidence = True, set(), set(), m.group(0)

    # "Remote US Only" in the title places a job the location left open ("Remote") or called worldwide (a board's
    # default). It never replaces a place already read: "(U.S or LATAM Only)" posted in Colombia keeps what it had.
    title_only = _title_only_place(title) if e.workplace == "remote" and (e.worldwide or not (e.countries or e.regions)) else None
    if title_only:
        e.countries, e.regions, e.evidence = title_only
        e.worldwide = False
        if e.confidence == "low":
            e.confidence = "medium"

    # Restriction sentences in the body narrow (or set) the allowed places.
    # Only remote/unclear jobs need the (slowest) body scan: everyone else is placed by the location field.
    low = body.lower() if e.workplace in ("remote", "unknown") else ""
    hits = []
    if any(w in low for w in RESTRICT_WORDS):
        hits = [(next(g for g in m.groups() if g), m.group(0)) for m in RESTRICT.finditer(body)]
    if "only" in low:
        hits += [(body[max(0, m.start() - 30):m.start()], body[max(0, m.start() - 30):m.end()]) for m in RESTRICT_ONLY.finditer(body)]
    restricted = bool(title_only)
    for span, whole in hits:
        cs = _find_countries(span + ".", allow_codes=True)  # the span stops before a final "." ("the U.S.")
        rs = _find_regions(span, allow_codes=True)
        if cs or rs:
            if e.worldwide:
                e.worldwide = False
            e.countries |= cs
            e.regions |= rs
            e.evidence = whole[:160]
            restricted = True
            if e.confidence == "low":
                e.confidence = "medium"
            break

    # "This is a remote position available anywhere in the world" beats a country the ATS forced into the location.
    if e.workplace == "remote" and not restricted and not e.worldwide:
        for m in JOB_ANYWHERE.finditer(body[:4000]):
            if not PERK.search(body[max(0, m.start() - 60):m.end() + 40]):
                e.worldwide, e.countries, e.regions, e.evidence = True, set(), set(), m.group(0)
                break

    if e.workplace == "remote" and not restricted and not e.worldwide and (e.countries or e.regions):
        wider = Eligibility()  # "Location: Bolivia" + "Work from anywhere in LATAM": the body widens the location
        _worldwide_in_body(body[:4000], wider)
        e.countries |= wider.countries
        e.regions |= wider.regions

    if e.workplace == "remote" and not (e.worldwide or e.countries or e.regions):
        m = _worldwide_in_body(body[:4000], e)
        if m:
            e.worldwide, e.evidence = True, m
        elif e.countries or e.regions:
            pass  # "work from anywhere in <place>" narrowed it
        elif TIMEZONE_US.search(body):
            e.timezone = "americas"
        elif TIMEZONE_EU.search(body):
            e.timezone = "europe"

    if not (e.worldwide or e.countries or e.regions or e.timezone):
        e.countries |= cities
    # "Managua, Nicaragua" + "anywhere in LATAM": our region list leaves these smaller countries out.
    if e.regions & {"LATAM", "AMERICAS"} and home in {"NI", "PA", "BZ", "GY", "SR", "PR", "CU", "HT", "JM", "TT"}:
        e.countries.add(home)

    # US-only employment terms (W-2, 1099, ITAR, US state licensure) beat a vague "anywhere".
    if e.workplace == "remote" and (e.worldwide or not (e.countries or e.regions)):
        m = US_ONLY.search(title) or US_ONLY.search(body)
        if m:
            e.worldwide, e.countries, e.regions, e.timezone = False, {"US"}, set(), None
            e.evidence = m.group(0)

    if NO_VISA.search(body):
        e.visa = False
    elif VISA.search(body):
        e.visa = True
    return e
