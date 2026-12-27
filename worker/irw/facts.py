"""Per-job facts beyond eligibility: level, role family, employment, salary, location country.

Everything here is a pure function of strings so it can be unit-tested and re-run on stored data.
"""

from __future__ import annotations

import html
import re
import unicodedata

from irw.eligibility import CITY_COUNTRY, COUNTRIES, US_HINTS, US_STATE_SUFFIX, _find_countries, names_india

TAG = re.compile(r"<[^>]+>")
WS = re.compile(r"\s+")


def plain_text(s: str | None) -> str:
    """HTML (possibly entity-escaped, like Greenhouse/Teamtailor) → plain text."""
    if not s:
        return ""
    text = html.unescape(s)
    if "&lt;" in text or "&gt;" in text:  # double-escaped
        text = html.unescape(text)
    return WS.sub(" ", html.unescape(TAG.sub(" ", text))).strip()


def slugify(name: str, max_len: int = 80) -> str:
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:max_len].strip("-")


# ---------------------------------------------------------------- level
LEVEL_RULES: list[tuple[int, re.Pattern[str]]] = [
    (1, re.compile(r"\b(intern(ship)?|trainee|apprentice(ship)?|werkstudent|working student|stagiaire|praktikum|co-?op|"
                   r"ausbildung|azubi|duales studium|stagiair|becario|estagi[aá]rio|alternance|alternant)\b", re.IGNORECASE)),
    (6, re.compile(r"\b(director|head of|vp|vice president|chief|cto|ceo|cfo|coo|cmo|cpo|ciso|general manager|partner|"
                   r"directeur|directrice|direktor|directora|diretor|bereichsleiter)\b", re.IGNORECASE)),
    (5, re.compile(r"\b(lead|principal|staff|manager|architect|supervisor|teamleiter|abteilungsleiter|gerente|jefe|"
                   r"jefa|teamlead|leidinggevende)\b", re.IGNORECASE)),
    (4, re.compile(r"\b(senior|sr\.?|snr|expert|experienced|iii|iv|s[ée]nior|confirm[ée]e?)\b", re.IGNORECASE)),
    (2, re.compile(r"\b(junior|jr\.?|entry[- ]level|graduate|new grad|early career|associate|assistant|i)\b|\bgrad(uate)? (program|scheme)\b", re.IGNORECASE)),
    (3, re.compile(r"\b(mid[- ]level|mid[- ]senior|intermediate|medior|ii)\b", re.IGNORECASE)),
]


def level_of(title: str) -> int | None:
    t = title or ""
    for level, rx in LEVEL_RULES:
        if rx.search(t):
            # "Product Manager"/"Account Manager" are not people managers: keep them mid unless senior words.
            if level == 5 and re.search(r"\b(product|project|program|account|accounts|office|community|social media|marketing|case|content|success|partner|partnerships|territory|sales|property|care|campaign|category|brand|client|relationship|channel|event|events|facility|facilities)\s+manager\b", t, re.IGNORECASE) \
                    and not re.search(r"\b(lead|principal|staff|senior manager|group)\b", t, re.IGNORECASE):
                return 4 if re.search(r"\b(senior|sr\.?)\b", t, re.IGNORECASE) else 3
            return level
    return None


# ---------------------------------------------------------------- role family
ROLES = (
    "engineering", "data", "ai-ml", "devops", "security", "design", "product", "marketing", "sales",
    "customer-support", "operations", "finance", "legal", "hr", "healthcare", "education", "hospitality",
    "retail", "skilled-trades", "logistics", "manufacturing", "science", "writing", "other",
)
def _rx(*words: str) -> re.Pattern[str]:
    """Each word matches at a word start; a trailing '*' lets it continue ('developer*' → developers)."""
    def one(w: str) -> str:
        head = r"\w*" if w.startswith("*") else ""  # '*lehrer*' also matches inside German compounds (Grundschullehrer)
        w = w.lstrip("*")
        return head + (re.escape(w[:-1]) + r"\w*" if w.endswith("*") else re.escape(w) + r"\b")

    parts = [one(w) for w in words]
    return re.compile(r"\b(?:" + "|".join(parts) + ")", re.IGNORECASE)


# Order matters: the first family that matches wins (specific before generic).
ROLE_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("ai-ml", _rx("machine learning", "ml engineer", "mlops", "ai engineer", "ai architect", "ai trainer", "ai training",
                  "artificial intelligence", "deep learning", "llm", "nlp", "computer vision", "ai research*", "applied scientist",
                  "genai", "generative ai", "prompt engineer*", "ai deployment", "data annotat*", "data label*")),
    ("security", _rx("security", "cyber*", "infosec", "soc analyst", "penetration", "pentest*", "appsec", "red team",
                     "vulnerability", "iam engineer", "sicherheit*", "sécurité")),
    ("devops", _rx("devops", "sre", "site reliability", "platform engineer*", "infrastructure engineer*", "cloud engineer*",
                   "cloud architect*", "kubernetes", "systems administrator", "system administrator", "sysadmin", "network engineer*",
                   "it support", "helpdesk", "help desk", "service desk", "it specialist", "it technician", "desktop support",
                   "systemadministrat*", "administrateur systèmes", "ingénieur réseau*", "netzwerk*")),
    ("data", _rx("data analist*", "biostatistic*", "data scien*", "data engineer*", "data analy*", "data architect*", "data management", "data entry", "analytics",
                 "business intelligence", "bi developer", "bi analyst", "power bi", "statistic*", "quantitative", "quant", "data warehouse",
                 "dados", "datos", "données")),
    ("design", _rx("*vormgever*", "designer*", "design lead", "ux", "ui/ux", "user experience", "product design*", "graphic*", "illustrat*",
                   "art director", "creative director", "motion design*", "visual design*", "vfx", "animator", "3d artist",
                   "gestalter*", "diseñador*", "concepteur", "technischer zeichner", "drafts*", "cad ")),
    ("product", _rx("product manager*", "product owner*", "product lead", "head of product", "vp product", "product management",
                    "technical program manager", "product operations", "produktmanager*", "chef de produit")),
    ("engineering", _rx("software", "developer*", "engineering", "engineer*", "backend", "back-end", "frontend",
                        "front-end", "full stack", "fullstack", "full-stack", "mobile", "ios", "android", "programmer*", "programmier*",
                        "sdet", "qa", "test automation", "tester", "firmware", "embedded", "swe", "forward deployed",
                        "solutions architect*", "solution architect*", "technical architect*", "architecte solution*",
                        "sap", "servicenow", "salesforce developer*", "oracle", "erp consultant*", "java", "python", "golang",
                        "react", "angular", "node.js", "dotnet", "php", "ruby", "golang",
                        "*entwickler*", "ingenieur*", "*ingenieur", "ingénieur*", "ingeniero*", "ingegnere*", "développeur*",
                        "desarrollador*", "desenvolvedor*", "sviluppatore*", "systemutvikler*", "ontwikkelaar*", "informatiker*")),
    ("sales", _rx("sales", "sales development", "account executive*", "business development", "bdr", "sdr", "account manager*", "key account*",
                  "national account*", "partnerships", "revenue", "inside sales", "territory", "commercial", "presales", "pre-sales",
                  "gtm", "go-to-market", "insurance agent*", "agent commercial", "vertrieb*", "verkäufer*", "verkauf*",
                  "außendienst*", "vendedor*", "ventas", "commercial*", "comercial*", "accountmanager*", "verkoper*")),
    ("customer-support", _rx("customer success", "customer support", "customer service*", "customer experience", "customer care",
                             "client success", "client experience", "client service*", "partner success", "support specialist*",
                             "support engineer*", "support agent*", "call center", "call centre", "contact center", "technical support",
                             "member services", "enrollment", "kundenservice*", "kundenbetreu*", "service client", "atención al cliente")),
    ("finance", _rx("trader*", "salaris*", "loonadministrat*", "finops", "finance", "financ*", "accountant*", "accounting", "controller*", "controlling", "bookkeep*", "payroll",
                    "tax", "audit*", "treasury", "fp&a", "billing", "accounts payable", "accounts receivable", "investment*",
                    "fund admin*", "asset manag*", "portfolio", "risk manag*", "credit", "underwrit*", "actuar*", "claims", "insurance",
                    "p & c", "wealth", "banking", "steuer*", "buchhalt*", "bilanzbuch*", "finanz*", "comptab*", "contab*",
                    "gestion de patrimoine", "versicherung*", "boekhoud*")),
    ("legal", _rx("legal", "counsel", "attorney*", "lawyer*", "paralegal*", "compliance", "privacy officer", "contracts manager",
                  "jurist*", "juriste*", "rechtsanwalt*", "abogad*", "advocaat*", "notar*", "policy")),
    ("hr", _rx("recruit*", "talent acquisition", "talent partner", "talent engagement", "sourcer*", "human resources", "hr",
               "hrbp", "people partner", "people operations", "people & culture", "personal*", "personalreferent*",
               "ressources humaines", "recursos humanos", "reclutador*")),
    ("healthcare", _rx("*histotechn*", "cra", "clinical research", "nurse*", "nursing", "rn", "lpn", "cna", "np", "physician*", "doctor*", "md/do", "md", "psychiatr*",
                       "therap*", "clinic*", "medical", "pharmac*", "dental", "dentist*", "hygienist*", "caregiver*", "care assistant*",
                       "care worker*", "carer*", "support worker*", "health*", "psycholog*", "counsel*", "behavior*", "behaviour*",
                       "bcba", "rbt", "aba", "patient*", "radiolog*", "veterinar*", "vet tech*", "phlebotom*", "speech patholog*",
                       "audiolog*", "midwife", "paramedic*", "surgeon*", "surgical", "optomet*", "telehealth", "hospital*",
                       "pflege*", "*pfleger*", "*pflegekraft", "arzt", "ärzt*", "infirmi*", "enfermer*", "médecin*", "zorg*", "verpleeg*",
                       "hepatolog*", "cardiolog*", "oncolog*", "neurolog*", "pediatric*", "anesthes*")),
    ("education", _rx("teacher*", "tutor*", "instructor*", "professor*", "lecturer*", "faculty", "teaching", "education*", "school",
                      "curriculum", "language trainer*", "trainer", "coach", "*lehrer*", "lehrkraft", "dozent*", "erzieher*",
                      "enseignant*", "professeur*", "profesor*", "docente*", "leraar*", "pädagog*", "pedagog*", "kita")),
    ("hospitality", _rx("travel agent*", "chef*", "cook*", "sous chef", "server*", "bartender*", "barista*", "hotel*", "housekeep*", "restaurant*",
                        "hospitality", "front desk", "dishwasher*", "host", "hostess", "food service*", "kitchen*", "pizzaiolo*",
                        "catering", "waiter*", "waitress*", "koch", "köchin", "küche*", "cuisinier*", "camarer*", "cocinero*",
                        "serveur*", "horeca")),
    ("retail", _rx("*winkel*", "retail", "cashier*", "store manager*", "store associate*", "sales associate*", "merchandis*", "shift lead*",
                   "shift leader*", "crew member*", "store visit*", "mystery shop*", "reponedor*", "dependient*", "verkoopmedewerker*",
                   "einzelhandel*", "vendeur*", "kassierer*", "filialleit*")),
    ("logistics", _rx("*chauffeur*", "versand*", "receiving", "shipping clerk*", "driver*", "cdl", "delivery", "warehouse*", "logistic*", "supply chain", "forklift*", "dispatch*", "courier*",
                      "shipping", "fulfil*", "procurement", "purchas*", "buyer*", "sourcing", "customs", "freight", "transport*",
                      "fleet", "inventory", "picker*", "packer*", "lager*", "fahrer*", "kraftfahrer*", "entrepôt", "magasinier*",
                      "chauffeur*", "conductor*", "almacén", "logístic*", "einkauf*", "captain", "pilot*")),
    ("skilled-trades", _rx("electrician*", "plumb*", "hvac", "technician*", "mechanic*", "welder*", "welding", "carpenter*", "installer*",
                           "maintenance", "construction", "foreman", "superintendent*", "inspector*", "roofer*", "painter*", "mason*",
                           "glazier*", "joiner*", "machinist*", "roadside", "elektriker*", "mechatroniker*", "monteur*",
                           "*techniker*", "handwerk*", "schlosser*", "électricien*", "technicien*", "plombier*", "electricista*",
                           "técnico*", "maatvoerder*", "bouw*", "bau*")),
    ("manufacturing", _rx("manufactur*", "production", "assembler*", "assembly", "machine operator*", "operator*", "quality control",
                          "quality assurance", "quality engineer*", "qc", "plant", "fab", "produktion*", "fertigung*", "opérateur*",
                          "operario*", "producción")),
    ("science", _rx("technologist*", "scientist*", "research*", "laboratory", "lab", "chemist*", "chemistry", "biolog*", "biotech*", "r&d", "physicist*",
                    "hydrolog*", "ecolog*", "geolog*", "environmental", "forscher*", "wissenschaftl*", "chercheur*", "investigador*",
                    "stem")),
    ("writing", _rx("writer*", "editor*", "editorial", "journalist*", "reporter*", "translator*", "translation", "interpreter*",
                    "localization", "localisation", "copywrit*", "content writer*", "content creator*", "technical writer*",
                    "video creator*", "voice talent", "voice actor*", "audio collection", "transcri*", "proofread*", "redakteur*",
                    "übersetzer*", "rédacteur*", "traducteur*", "redactor*", "traductor*")),
    ("marketing", _rx("marketing", "seo", "sem", "growth", "brand*", "content", "social media", "social manager", "communications",
                      "communication", "pr manager", "public relations", "demand gen*", "community", "events", "event manager*",
                      "influencer*", "media buyer*", "campaign*", "enablement", "kommunikation*", "comunicación", "redes sociales")),
    ("operations", _rx("supervisor*", "clerk*", "team lead*", "teamlead*", "*administrat*", "*medewerker*", "mitarbeiter*", "operations", "ops", "office manager*", "administrator*", "administrative", "admin", "executive assistant*",
                       "assistant*", "coordinator*", "coordinat*", "project manager*", "projectmanager*", "program manager*",
                       "programme manager*", "project specialist*", "chief of staff", "receptionist*", "analyst*", "consultant*",
                       "consulting", "strategy", "strategic", "business analyst*", "implementation", "general manag*", "director",
                       "head of", "vp", "vice president", "chief", "founder*", "managing director", "country lead", "lead",
                       "specialist*", "manager*", "associate*", "officer*", "advisor*", "adviser*", "expert*", "sme",
                       "volunteer*", "survey participant*", "sachbearbeit*", "kaufmann", "kauffrau", "kaufleute", "büro*",
                       "verwaltung*", "assistenz*", "projektleit*", "projektmanag*", "*berater*", "consultor*", "consulente*",
                       "conseil*", "conseiller*", "coordonnat*", "responsable*", "gestionnaire*", "ausbildung*", "duales studium",
                       "praktik*", "stage", "stagiaire*", "werkstudent*", "trainee*", "graduate*", "intern", "internship")),
]


def role_of(title: str) -> str:
    t = re.sub(r"(\w{3,})s\b", r"\1", title or "")  # crude singular: "Drivers" → "Driver"
    for role, rx in ROLE_RULES:
        if rx.search(t) or rx.search(title or ""):
            return role
    return "other"


# ---------------------------------------------------------------- employment
def employment_of(*texts: str | None) -> int | None:
    s = " ".join(t for t in texts if t).lower().replace("_", " ").replace("-", " ")
    if not s:
        return None
    if re.search(r"\bintern(ship)?\b|\bwerkstudent\b|\bworking student\b|\btrainee\b|\bapprentice", s):
        return 4
    if re.search(r"\b(contract|contractor|freelance|freelancer|consultant|fixed term)\b", s):
        return 3
    if re.search(r"\b(temporary|temp|seasonal)\b", s):
        return 5
    if re.search(r"\bpart\s?time\b|\bparttime\b", s):
        return 2
    if re.search(r"\bfull\s?time\b|\bfulltime\b|\bpermanent\b|\bregular\b", s):
        return 1
    return None


# Only sentences that state the job's own type: "Employment type: Part-time", "This is a temporary, 13-month position",
# "Full-time role". A bare "full-time" in a description is usually about benefits ("all full-time employees ...").
EMPLOYMENT_SENTENCE = re.compile(
    r"(?:employment|job|contract|position|work|schedule)\s*type\s*[:\-–]?\s*"
    r"(?P<a>full[- ]?time|part[- ]?time|contract(?:or)?|temporary|permanent|internship|freelance)"
    r"|\bthis is an? (?:(?:\w+|[-,()/])\s+){0,3}?(?P<b>full[- ]?time|part[- ]?time|contract(?:or)?|temporary|fixed[- ]term|freelance)\b"
    r"|\b(?P<c>full[- ]?time|part[- ]?time|contract|temporary|fixed[- ]term|freelance)[ ,]+"
    r"(?:remote |hybrid |permanent |salaried |exempt )?(?:position|role|opportunity|job|assignment|engagement)\b",
    re.IGNORECASE)


def employment_in_text(text: str | None) -> int | None:
    """The employment type a description states about its own job, or None."""
    m = EMPLOYMENT_SENTENCE.search(text or "")
    return employment_of(m.group("a") or m.group("b") or m.group("c")) if m else None


# ---------------------------------------------------------------- salary
CUR_SYMBOL = {"$": "USD", "€": "EUR", "£": "GBP", "₹": "INR", "¥": "JPY", "A$": "AUD", "C$": "CAD", "CA$": "CAD", "R$": "BRL"}
PERIOD_WORDS = [
    ("h", re.compile(r"(/|per|an?)\s*(hr|hour)\b|hourly", re.IGNORECASE)),
    ("d", re.compile(r"(/|per|a)\s*day\b|daily", re.IGNORECASE)),
    ("w", re.compile(r"(/|per|a)\s*(wk|week)\b|weekly", re.IGNORECASE)),
    ("m", re.compile(r"(/|per|a)\s*(mo|month)\b|monthly", re.IGNORECASE)),
    ("y", re.compile(r"(/|per|a)\s*(yr|year|annum)\b|annual|yearly|\bpa\b|p\.a\.", re.IGNORECASE)),
]
SAL_RX = re.compile(
    r"(?P<cur>CA\$|A\$|C\$|R\$|US\$|\$|€|£|₹|USD|EUR|GBP|INR|CAD|AUD)\s?(?P<a>\d[\d,.]*)\s?(?P<ak>[kKmM]|lpa|LPA|lakh)?"
    r"\s*(?:-|–|—|to|and)\s*(?:CA\$|A\$|C\$|R\$|US\$|\$|€|£|₹|USD|EUR|GBP|INR|CAD|AUD)?\s?(?P<b>\d[\d,.]*)\s?(?P<bk>[kKmM]|lpa|LPA|lakh)?",
)


def _num(s: str, suffix: str | None) -> float | None:
    s = s.rstrip(".,")
    if re.fullmatch(r"\d{1,3}(\.\d{3})+", s):  # European thousands: 55.000
        s = s.replace(".", "")
    try:
        v = float(s.replace(",", "")) if s.count(".") <= 1 else float(s.replace(".", "").replace(",", ""))
    except ValueError:
        return None
    suf = (suffix or "").lower()
    if suf == "k":
        v *= 1_000
    elif suf == "m":
        v *= 1_000_000
    elif suf in ("lpa", "lakh"):
        v *= 100_000
    return v


def _period_of(text: str, lo: float) -> str:
    for p, rx in PERIOD_WORDS:
        if rx.search(text):
            return p
    if lo < 300:
        return "h"
    if lo < 20_000:
        return "m"
    return "y"


def parse_salary_text(text: str | None) -> dict | None:
    """'$120k–$150k', '$1,440 – $2,040 / week', '€55.000 - €65.000', '₹12–18 LPA'."""
    if not text:
        return None
    m = SAL_RX.search(text)
    if not m:
        return None
    cur_raw = m.group("cur").upper().replace("US$", "$")
    cur = CUR_SYMBOL.get(cur_raw, cur_raw if len(cur_raw) == 3 else None)
    suffix_b = m.group("bk") or m.group("ak")
    a = _num(m.group("a"), m.group("ak") or suffix_b)
    b = _num(m.group("b"), suffix_b)
    if not a or not b or not cur:
        return None
    lo, hi = min(a, b), max(a, b)
    if hi > 50 * lo:  # "2-3 years ... $100k" style false match
        return None
    tail = text[m.start(): m.end() + 30]
    period = _period_of(tail, lo)
    if period == "y" and lo < 1000:
        return None
    return {"salary_min": int(lo), "salary_max": int(hi), "salary_cur": cur, "salary_period": period}


INTERVAL_MAP = {
    "1 YEAR": "y", "YEAR": "y", "YEARLY": "y", "ANNUAL": "y", "PER-YEAR-SALARY": "y", "PER YEAR": "y", "YEAR_SALARY": "y",
    "1 MONTH": "m", "MONTH": "m", "MONTHLY": "m", "PER-MONTH-SALARY": "m",
    "1 WEEK": "w", "WEEK": "w", "WEEKLY": "w",
    "1 DAY": "d", "DAY": "d", "DAILY": "d",
    "1 HOUR": "h", "HOUR": "h", "HOURLY": "h", "PER-HOUR-WAGE": "h",
}


def structured_salary(lo, hi, cur, interval) -> dict | None:
    try:
        lo_i = int(float(lo)) if lo not in (None, "") else None
        hi_i = int(float(hi)) if hi not in (None, "") else None
    except (TypeError, ValueError):
        return None
    if not lo_i and not hi_i:
        return None
    lo_i = lo_i or hi_i
    hi_i = hi_i or lo_i
    period = INTERVAL_MAP.get(str(interval or "").upper().replace("_", "-") if interval else "", None)
    if period is None and interval:
        period = INTERVAL_MAP.get(str(interval).upper(), None)
    if period is None:
        period = _period_of(str(interval or ""), float(lo_i))
    cur_s = (str(cur).upper()[:3] if cur else None) or None
    return {"salary_min": lo_i, "salary_max": hi_i, "salary_cur": cur_s, "salary_period": period}


# ---------------------------------------------------------------- location country
NAME_TO_CODE = {name: code for code, names in COUNTRIES.items() for name in names}
US_STATE_NAMES = re.compile(
    r",\s*(alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|florida|georgia|hawaii|idaho|illinois|"
    r"indiana|iowa|kansas|kentucky|louisiana|maine|maryland|massachusetts|michigan|minnesota|mississippi|missouri|montana|"
    r"nebraska|nevada|new hampshire|new jersey|new mexico|new york|north carolina|north dakota|ohio|oklahoma|oregon|"
    r"pennsylvania|rhode island|south carolina|south dakota|tennessee|texas|utah|vermont|virginia|washington|west virginia|"
    r"wisconsin|wyoming|district of columbia)\b", re.IGNORECASE)


def country_of(location: str, hint: str | None = None) -> str | None:
    """ISO-2 of where the job sits (not who may apply). ``hint`` = structured country from the ATS."""
    if hint:
        h = hint.strip()
        if len(h) == 2 and h.isalpha():
            return {"UK": "GB"}.get(h.upper(), h.upper())  # some boards send "UK"; the ISO code is GB
        if len(h) == 3 and h.upper() in ("USA", "GBR", "CAN", "IND", "DEU", "FRA", "AUS", "BRA", "MEX", "ESP", "NLD"):
            return {"USA": "US", "GBR": "GB", "CAN": "CA", "IND": "IN", "DEU": "DE", "FRA": "FR", "AUS": "AU",
                    "BRA": "BR", "MEX": "MX", "ESP": "ES", "NLD": "NL"}[h.upper()]
        code = NAME_TO_CODE.get(h.lower())
        if code:
            return code
    loc = location or ""
    found = _find_countries(loc, allow_codes=True)
    if len(found) == 1:
        return next(iter(found))
    # An Indian city wins over a two-letter code that is also a US state: "Chennai, TN" is Tamil Nadu, not Tennessee.
    if not found and names_india(loc):
        return "IN"
    if not found and (US_STATE_SUFFIX.search(loc) or US_HINTS.search(loc) or US_STATE_NAMES.search(loc)):
        return "US"
    # The code "IN" was read as the US state (eligibility._is_us_state): "IN - Pittsboro", "RPSNA Evansville IN".
    if not found and re.search(r"\bIN\b", loc) and not names_india(loc):
        return "US"
    if not found:
        first = re.split(r"[,;/(|]", loc, maxsplit=1)[0].strip().lower()
        return CITY_COUNTRY.get(first)
    return None
