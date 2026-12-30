// One email to each person in Hacker News' monthly "Who wants to be hired?" thread: 3 open jobs that match the
// skills and country they posted, the free daily alert, and the founding price. They posted their contact details
// to hear about jobs, so the jobs come first. One email per address, ever; nobody is signed up to anything.
//   node --experimental-strip-types scripts/hn-seekers.mts [--dry-run] [--limit 60] [--thread <hn id>] [--show 40] [--parse-only]
// Run daily by .github/workflows/hn-seekers.yml: it works through the newest thread a batch at a time, so a new
// month's thread is picked up by itself. Sent from "IsItRemote team <hello@isitremote.com>" (owner-hidden rule).
// Env: RESEND_API_KEY (without it, a dry run), INGEST_URL + INGEST_SECRET (job search on D1), HN_CC ("US" adds
// people in the US, "all" is the same). Who was already emailed: docs/marketing/outreach/hn-sent.json.
import { createHash } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { ACCOUNT_KEYS } from "../lib/keys.ts"; // applying needs a free account since 24 Dec
import { countryName, eligibility } from "../lib/facts.ts";
import { jobPath, salaryText } from "../lib/format.ts";
import { tierOf } from "../lib/tiers.ts";

// The site's public build settings (the founding code lives there), for runs outside the Next.js build.
for (const line of readFileSync(new URL("../.env.production", import.meta.url), "utf8").split("\n")) {
  const m = /^(NEXT_PUBLIC_[A-Z0-9_]+)=(.*)$/.exec(line);
  if (m && !process.env[m[1]]) process.env[m[1]] = m[2].trim();
}
const { FOUNDING, pricesFor, starterPlan, starterTerms, tierFor } = await import("../lib/billing.ts");

const SITE = "https://isitremote.com";
const FROM = "IsItRemote team <hello@isitremote.com>";
const UTM = "utm_source=hn&utm_medium=email";

// ---------- the thread ----------

type Post = { id: number; author: string; text: string };

async function getJson<T>(url: string): Promise<T> {
  for (let i = 0; ; i++) {
    const r = await fetch(url, { headers: { "user-agent": "isitremote-jobs-mailer" } });
    if (r.ok) return (await r.json()) as T;
    if (i >= 2) throw new Error(`${url}: ${r.status}`);
    await new Promise((res) => setTimeout(res, 2000 * (i + 1)));
  }
}

async function latestThread(): Promise<number> {
  const r = await getJson<{ hits: { objectID: string; title: string }[] }>(
    "https://hn.algolia.com/api/v1/search_by_date?tags=story,author_whoishiring&hitsPerPage=12",
  );
  const hit = r.hits.find((h) => /who wants to be hired/i.test(h.title));
  if (!hit) throw new Error("no 'Who wants to be hired?' thread found");
  return Number(hit.objectID);
}

const ENT: Record<string, string> = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: " " };
export function plain(html: string): string {
  return html
    .replace(/<a\s[^>]*href="mailto:([^"?]+)[^>]*>.*?<\/a>/gi, " $1 ")
    .replace(/<a\s[^>]*href="([^"]+)"[^>]*>.*?<\/a>/gi, " $1 ")
    .replace(/<p>|<br\s*\/?>|<\/?pre>|<\/?code>/gi, "\n")
    .replace(/<[^>]+>/g, "")
    .replace(/&#x([0-9a-f]+);/gi, (_, h) => String.fromCodePoint(parseInt(h, 16)))
    .replace(/&#(\d+);/g, (_, d) => String.fromCodePoint(Number(d)))
    .replace(/&([a-z]+);/gi, (m, n) => ENT[n.toLowerCase()] ?? m);
}

function field(text: string, names: string): string {
  const m = new RegExp(`^[\\s*_-]*(?:${names})[\\s*_]*[:：][ \\t]*(.*)$`, "im").exec(text);
  return (m?.[1] ?? "").replace(/[*_]+/g, "").trim();
}

// ---------- email address ----------

const ADDR = /[a-z0-9][a-z0-9._%+-]*@[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}/i;
/** The address in `s`, undoing the usual "name [at] site [dot] com" disguises. Anything cleverer is left alone. */
export function findEmail(s: string): string | null {
  const direct = ADDR.exec(s);
  if (direct) return clean(direct[0]);
  const t = s
    .replace(/\s*[[({<]\s*(?:at|@)\s*[\])}>]\s*/gi, "@")
    .replace(/\s*[[({<]\s*(?:dot|\.)\s*[\])}>]\s*/gi, ".")
    .replace(/\s+(?:at|AT)\s+/g, "@")
    .replace(/\s+(?:dot|DOT)\s+/g, ".")
    .replace(/\s*@\s*/g, "@");
  const m = ADDR.exec(t);
  return m ? clean(m[0]) : null;
}
function clean(a: string): string | null {
  a = a.replace(/[.,;:]+$/, "").toLowerCase();
  if (/\.(png|jpg|gif|pdf|html?)$/.test(a) || /@(example|domain|email)\.[a-z]+$/.test(a) || /^(noreply|no-reply)@/.test(a)) return null;
  return a;
}

// ---------- country ----------

const names = new Intl.DisplayNames(["en"], { type: "region" });
const ALIAS: Record<string, string> = {
  usa: "US", "u.s.a": "US", "u.s.": "US", "united states of america": "US", america: "US", uk: "GB", "u.k.": "GB", england: "GB",
  scotland: "GB", wales: "GB", "great britain": "GB", britain: "GB", "northern ireland": "GB", uae: "AE", emirates: "AE", czechia: "CZ",
  "czech republic": "CZ", holland: "NL", "the netherlands": "NL", korea: "KR", "south korea": "KR", russia: "RU", vietnam: "VN",
  "viet nam": "VN", turkey: "TR", turkiye: "TR", "türkiye": "TR", brasil: "BR", "méxico": "MX", deutschland: "DE", "españa": "ES",
  macedonia: "MK", bosnia: "BA", "ivory coast": "CI", taiwan: "TW", "hong kong": "HK", iran: "IR", syria: "SY", bolivia: "BO",
  venezuela: "VE", tanzania: "TZ", moldova: "MD", palestine: "PS", laos: "LA", "new zealand": "NZ",
};
const CITY: Record<string, string> = Object.fromEntries(
  Object.entries({
    US: "new york|nyc|brooklyn|manhattan|san francisco|sf bay|bay area|silicon valley|los angeles|seattle|boston|chicago|austin|denver|boulder|portland|atlanta|miami|dallas|houston|philadelphia|pittsburgh|san diego|san jose|washington dc|washington, dc|washington d.c|minneapolis|detroit|phoenix|salt lake|nashville|raleigh|charlotte|orlando|tampa|sacramento|oakland|palo alto|mountain view|sunnyvale|las vegas|st. louis|saint louis|kansas city|columbus|cleveland|cincinnati|indianapolis|baltimore|honolulu|madison|ann arbor|new jersey|durham|socal|norcal|pacific northwest|new england|midwest|east coast|west coast",
    CA: "toronto|vancouver|montreal|montréal|ottawa|calgary|edmonton|waterloo|winnipeg|halifax|quebec|ontario|british columbia",
    GB: "london|manchester|edinburgh|glasgow|bristol|leeds|birmingham, uk|cambridge, uk|oxford|liverpool|newcastle|sheffield|nottingham|cardiff|belfast|brighton",
    IE: "dublin|cork|galway",
    DE: "berlin|munich|münchen|hamburg|frankfurt|cologne|köln|stuttgart|düsseldorf|dusseldorf|leipzig|dresden|karlsruhe|nuremberg",
    FR: "paris|lyon|toulouse|marseille|nantes|bordeaux|lille|grenoble",
    NL: "amsterdam|rotterdam|utrecht|the hague|eindhoven|delft",
    ES: "madrid|barcelona|valencia|seville|sevilla|malaga|málaga|bilbao",
    PT: "lisbon|lisboa|porto|braga",
    IT: "milan|milano|rome|roma|turin|torino|bologna|florence|naples",
    CH: "zurich|zürich|geneva|lausanne|basel|bern",
    AT: "vienna|wien|graz",
    BE: "brussels|antwerp|ghent",
    SE: "stockholm|gothenburg|malmö|malmo",
    NO: "oslo|bergen|trondheim",
    DK: "copenhagen|aarhus",
    FI: "helsinki|tampere|espoo",
    PL: "warsaw|krakow|kraków|wroclaw|wrocław|gdansk|gdańsk|poznan|poznań|lodz",
    CZ: "prague|brno",
    HU: "budapest",
    RO: "bucharest|cluj|timisoara|iasi",
    BG: "sofia|plovdiv",
    GR: "athens|thessaloniki",
    RS: "belgrade|novi sad",
    HR: "zagreb",
    UA: "kyiv|kiev|lviv|kharkiv|odesa|odessa",
    EE: "tallinn|tartu",
    LV: "riga",
    LT: "vilnius|kaunas",
    TR: "istanbul|ankara|izmir",
    IL: "tel aviv|jerusalem|haifa",
    AE: "dubai|abu dhabi",
    IN: "bangalore|bengaluru|mumbai|delhi|new delhi|gurgaon|gurugram|noida|hyderabad|chennai|pune|kolkata|ahmedabad|jaipur|kochi|indore|chandigarh|lucknow|coimbatore|surat|nagpur|bhubaneswar|thiruvananthapuram|goa",
    PK: "karachi|lahore|islamabad|rawalpindi|faisalabad|peshawar",
    BD: "dhaka|chittagong",
    LK: "colombo",
    NP: "kathmandu",
    SG: "singapore",
    MY: "kuala lumpur|penang",
    ID: "jakarta|bandung|bali|surabaya|yogyakarta",
    PH: "manila|cebu|davao|quezon city",
    VN: "ho chi minh|hanoi|saigon|da nang",
    TH: "bangkok|chiang mai",
    JP: "tokyo|osaka|kyoto|fukuoka",
    KR: "seoul|busan",
    CN: "beijing|shanghai|shenzhen|hangzhou|guangzhou",
    TW: "taipei",
    AU: "sydney|melbourne|brisbane|perth|adelaide|canberra",
    NZ: "auckland|wellington|christchurch",
    BR: "são paulo|sao paulo|rio de janeiro|belo horizonte|curitiba|porto alegre|florianópolis|florianopolis|brasília|brasilia|recife|fortaleza",
    AR: "buenos aires|córdoba, ar|rosario|mendoza",
    MX: "mexico city|cdmx|guadalajara|monterrey|ciudad de méxico",
    CO: "bogotá|bogota|medellín|medellin|cali",
    CL: "santiago",
    PE: "lima",
    UY: "montevideo",
    NG: "lagos|abuja|ibadan|port harcourt",
    KE: "nairobi|mombasa",
    GH: "accra|kumasi",
    ZA: "cape town|johannesburg|durban|pretoria",
    EG: "cairo|alexandria, eg",
    MA: "casablanca|rabat|marrakech",
    TN: "tunis",
    ET: "addis ababa",
    UG: "kampala",
    RW: "kigali",
    TZ: "dar es salaam",
    RU: "moscow|saint petersburg|st. petersburg|novosibirsk",
    GE: "tbilisi",
    AM: "yerevan",
    KZ: "almaty|astana",
  }).flatMap(([cc, list]) => list.split("|").map((c) => [c, cc])),
);
const STATES: Record<string, string> =
  "AL Alabama|AK Alaska|AZ Arizona|AR Arkansas|CA California|CO Colorado|CT Connecticut|DE Delaware|FL Florida|GA Georgia|HI Hawaii|ID Idaho|IL Illinois|IN Indiana|IA Iowa|KS Kansas|KY Kentucky|LA Louisiana|ME Maine|MD Maryland|MA Massachusetts|MI Michigan|MN Minnesota|MS Mississippi|MO Missouri|MT Montana|NE Nebraska|NV Nevada|NH New Hampshire|NJ New Jersey|NM New Mexico|NY New York|NC North Carolina|ND North Dakota|OH Ohio|OK Oklahoma|OR Oregon|PA Pennsylvania|RI Rhode Island|SC South Carolina|SD South Dakota|TN Tennessee|TX Texas|UT Utah|VT Vermont|VA Virginia|WA Washington|WV West Virginia|WI Wisconsin|WY Wyoming|DC District of Columbia"
    .split("|")
    .reduce<Record<string, string>>((o, s) => ((o[s.slice(3).toLowerCase()] = s.slice(0, 2)), o), {});
const COUNTRY_BY_NAME: [string, string][] = (() => {
  const out: [string, string][] = Object.entries(ALIAS);
  for (let a = 65; a <= 90; a++)
    for (let b = 65; b <= 90; b++) {
      const cc = String.fromCharCode(a, b);
      let n: string | undefined;
      try {
        n = names.of(cc);
      } catch {}
      // Retired codes (DD, CS, YD...) carry a living country's name: skip them.
      if (n && n !== cc && !/^(DD|CS|YD|YU|SU|TP|ZR|BU|AN|FX|NT|UK|QU|EU|EZ|UN|XA|XB)$/.test(cc) && !/^(unknown|world|europe|united nations|eurozone|outlying|pseudo)/i.test(n)) out.push([n.toLowerCase(), cc]);
    }
  return out.filter(([n]) => n !== "georgia" && n !== "jersey").sort((x, y) => y[0].length - x[0].length);
})();
const has = (hay: string, needle: string) => {
  const i = hay.indexOf(needle);
  if (i < 0) return -1;
  const before = hay[i - 1], after = hay[i + needle.length];
  return (!before || !/[a-z]/.test(before)) && (!after || !/[a-z]/.test(after)) ? i : -1;
};
/** ISO country of an HN "Location:" line, or null when it names none (or only a region such as "Europe"). */
export function countryOf(location: string): string | null {
  const raw = location.normalize("NFC");
  const l = raw.toLowerCase().replace(/\s+/g, " ");
  let best: { at: number; cc: string } | null = null;
  const take = (at: number, cc: string) => {
    if (at >= 0 && (!best || at < best.at)) best = { at, cc };
  };
  for (const [n, cc] of COUNTRY_BY_NAME) take(has(l, n), cc);
  for (const [n, cc] of Object.entries(CITY)) take(has(l, n), cc);
  for (const n of Object.keys(STATES)) if (n !== "georgia" || !/tbilisi|country/.test(l)) take(has(l, n), "US");
  // "Austin, TX" · "NYC / NJ": a US state code written in capitals after a comma or slash.
  const st = /(?:,|\/|\bin)\s*([A-Z]{2})\b(?!\.)/.exec(raw);
  if (st && Object.values(STATES).includes(st[1]) && !(st[1] === "CA" && /canada|toronto|vancouver|montreal/i.test(raw))) take(st.index, "US");
  const end = /\b([A-Z]{2})\s*(?:\(|$)/.exec(raw); // "Springfield MO"
  if (!best && end && Object.values(STATES).includes(end[1])) return "US";
  if (!best && /georgia \(country\)/i.test(raw)) return "GE";
  if (!best && /\b(US|USA)\b/.test(raw)) return "US";
  if (!best && /\bUK\b/.test(raw)) return "GB";
  return (best as { at: number; cc: string } | null)?.cc ?? null;
}

// ---------- skills ----------

type Skill = { key: string; label: string; find: RegExp; title: RegExp; q: string[]; kind?: boolean };
const sk = (key: string, label: string, find: RegExp, title: RegExp, q: string[], kind = false): Skill => ({ key, label, find, title, q, kind });
// `find` reads the person's post, `title` scores a job title, `q` are the words searched (title contains).
const SKILLS: Skill[] = [
  sk("react-native", "React Native", /react[\s-]?native/i, /react[\s-]?native/i, ["react native"]),
  sk("react", "React", /\breact(?:\.?js)?\b|\bnext\.?js\b/i, /\breact(?:\.?js)?\b(?![\s-]?native)|\bnext\.?js\b/i, ["react"]),
  sk("vue", "Vue", /\bvue(?:\.?js)?\b|\bnuxt\b/i, /\bvue(?:\.?js)?\b|\bnuxt\b/i, ["vue"]),
  sk("angular", "Angular", /\bangular\b/i, /\bangular\b/i, ["angular"]),
  sk("typescript", "TypeScript", /\b[Tt]ype[Ss]cript\b|\bTS\b/, /\btypescript\b/i, ["typescript"]),
  sk("node", "Node.js", /\bnode(?:\.?js)?\b|\bnestjs\b|\bexpress(?:\.?js)?\b/i, /\bnode(?:\.?js)?\b|\bnestjs\b/i, ["node"]),
  sk("javascript", "JavaScript", /\b[Jj]ava[Ss]cript\b|\bJS\b/, /\bjavascript\b/i, ["javascript"]),
  sk("python", "Python", /\bpython\b|\bdjango\b|\bfastapi\b|\bflask\b/i, /\bpython\b|\bdjango\b|\bfastapi\b/i, ["python", "django"]),
  sk("go", "Go", /\bgolang\b|\bGo\b(?!\s+to\b)/, /\bgolang\b|\bGo\b(?![\s-]+(?:to|live)\b)/, ["golang", "go engineer", "go developer", "backend go"]),
  sk("rust", "Rust", /\brust\b/i, /\brust\b/i, ["rust"]),
  sk("java", "Java", /\bjava\b(?!\s*script)|\bspring(?:\s?boot)?\b/i, /\bjava\b(?!\s*script)|\bspring\s?boot\b/i, ["java"]),
  sk("kotlin", "Kotlin", /\bkotlin\b/i, /\bkotlin\b/i, ["kotlin"]),
  sk("android", "Android", /\bandroid\b/i, /\bandroid\b/i, ["android"]),
  sk("ios", "iOS", /\biOS\b|\bswift(?:ui)?\b|\bobjective-?c\b/i, /\biOS\b|\bswift(?:ui)?\b/i, ["ios", "swift"]),
  sk("flutter", "Flutter", /\bflutter\b/i, /\bflutter\b/i, ["flutter"]),
  sk("ruby", "Ruby on Rails", /\bruby\b|\brails\b|\bRoR\b/i, /\bruby\b|\brails\b/i, ["ruby", "rails"]),
  sk("php", "PHP", /\bphp\b|\blaravel\b|\bsymfony\b/i, /\bphp\b|\blaravel\b|\bsymfony\b/i, ["php", "laravel"]),
  sk("dotnet", ".NET", /\.net\b|\bc#|\basp\.net\b|\bdotnet\b/i, /\.net\b|\bc#|\bdotnet\b/i, [".net", "c#"]),
  sk("cpp", "C++", /\bc\+\+/i, /\bc\+\+/i, ["c++"]),
  sk("elixir", "Elixir", /\belixir\b|\bphoenix\b/i, /\belixir\b/i, ["elixir"]),
  sk("scala", "Scala", /\bscala\b/i, /\bscala\b/i, ["scala"]),
  sk("clojure", "Clojure", /\bclojure(?:script)?\b/i, /\bclojure\b/i, ["clojure"]),
  sk("haskell", "Haskell", /\bhaskell\b/i, /\bhaskell\b/i, ["haskell"]),
  sk("wordpress", "WordPress", /\bwordpress\b/i, /\bwordpress\b/i, ["wordpress"]),
  sk("salesforce", "Salesforce", /\bsalesforce\b|\bapex\b/i, /\bsalesforce\b/i, ["salesforce"]),
  sk("solidity", "Solidity", /\bsolidity\b|\bsmart contracts?\b/i, /\bsolidity\b|\bsmart contract|\bblockchain\b/i, ["solidity", "blockchain"]),
  // Kinds of work: read from the whole post, not only the Technologies line.
  sk("ml", "machine learning", /\bmachine learning\b|\bML\b|\bpytorch\b|\btensorflow\b|\bdeep learning\b|\bLLMs?\b|\bNLP\b|\bcomputer vision\b|\bAI engineer/i,
    /\bmachine learning\b|\bML\b|\bAI\/ML\b|\bAI (?:engineer|developer|research|scientist)|\bLLM|\bdeep learning\b|\bNLP\b|\bcomputer vision\b|\bapplied scientist\b/, ["machine learning", "ml engineer", "ai engineer"], true),
  sk("data-eng", "data engineering", /\bdata engineer|\bairflow\b|\bdbt\b|\bspark\b|\bsnowflake\b|\bETL\b|\bdatabricks\b/i, /\bdata engineer|\banalytics engineer|\bETL\b|\bdata platform\b/i, ["data engineer", "analytics engineer"], true),
  sk("data-sci", "data science", /\bdata scien|\bdata analy|\bstatistic/i, /\bdata scien|\bdata analy/i, ["data scientist", "data analyst"], true),
  sk("devops", "DevOps", /\bdevops\b|\bSRE\b|\bkubernetes\b|\bk8s\b|\bterraform\b|\bsite reliability\b|\bplatform engineer|\binfrastructure engineer/i,
    /\bdevops\b|\bSRE\b|\bsite reliability\b|\bplatform engineer|\binfrastructure\b|\bkubernetes\b|\bcloud engineer/i, ["devops", "site reliability", "platform engineer", "infrastructure engineer"], true),
  sk("embedded", "embedded", /\bembedded\b|\bfirmware\b|\bRTOS\b|\bFPGA\b|\bmicrocontroller/i, /\bembedded\b|\bfirmware\b|\bFPGA\b/i, ["embedded", "firmware"], true),
  sk("security", "security", /\bsecurity engineer|\bpentest|\bappsec\b|\binfosec\b|\bcybersecurity\b/i, /\bsecurity\b/i, ["security engineer"], true),
  sk("mobile", "mobile", /\bmobile (?:dev|eng|app)/i, /\bmobile\b/i, ["mobile engineer", "mobile developer"], true),
  sk("fullstack", "full-stack", /\bfull[\s-]?stack\b/i, /\bfull[\s-]?stack\b/i, ["full stack", "fullstack", "full-stack"], true),
  sk("backend", "backend", /\bback[\s-]?end\b/i, /\bback[\s-]?end\b/i, ["backend", "back end"], true),
  sk("frontend", "frontend", /\bfront[\s-]?end\b/i, /\bfront[\s-]?end\b|\bUI engineer/i, ["frontend", "front end"], true),
  sk("design", "product design", /\bproduct design|\bUX\b|\bUI\/UX\b|\bfigma\b/i, /\bproduct designer|\bUX\b|\bUI\/UX\b|\bux designer/i, ["product designer", "ux designer"], true),
  sk("pm", "product management", /\bproduct manag/i, /\bproduct manager\b|\bproduct owner\b/i, ["product manager"], true),
  sk("em", "engineering management", /\bengineering manager\b|\bhead of engineering\b|\bVP of? engineering\b|\bCTO\b/i, /\bengineering manager\b|\bhead of engineering\b/i, ["engineering manager"], true),
  sk("qa", "QA", /\bQA\b|\btest automation\b|\bSDET\b|\bquality assurance\b/i, /\bQA\b|\bSDET\b|\btest automation\b|\bquality assurance\b/i, ["qa engineer", "sdet"], true),
];
const GENERIC: Skill = sk("swe", "software engineering", /./, /\bsoftware (?:engineer|developer)\b/i, ["software engineer", "software developer"], true);

export type Seeker = {
  id: number; author: string; location: string; cc: string | null; email: string | null; emailHint: string;
  city: string; remote: "yes" | "no" | "only" | "unknown"; level: "junior" | "mid" | "senior"; manager: boolean; skills: Skill[]; techLine: string;
  /** How many of `skills` they listed themselves; the rest are kinds of work only mentioned in the text below. */
  listed: number;
  noContact: boolean; // the post limits who may contact them (no recruiters, GDPR warning, "only for job offers")
};

// 25 Dec: a GDPR complaint from Portugal. EU/EEA, UK and Swiss law want opt-in consent before a marketing email, and a
// public HN post is not consent, so nobody there is emailed. Nobody anywhere whose post limits who may contact them.
export const EUROPE = new Set("AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE IS LI NO GB CH".split(" "));
// Other places whose spam laws also want consent first (Canada CASL, Australia/NZ Spam Acts, Japan, Korea, Israel,
// South Africa POPIA, Turkey, Brazil LGPD, China): skipped too, to be safe.
export const CONSENT_FIRST = new Set([...EUROPE, ..."CA AU NZ JP KR IL ZA TR BR CN".split(" ")]);
export const NO_CONTACT = /\b(gdpr|gpdr|rodo|dsgvo|disclaimer|unsolicited|no (?:spam|marketing|cold|solicit|recruit|agenc|third[\s-]part|services|sales)|not (?:interested in|for) (?:recruit|agenc|services|marketing|spam)|(?:only|solely|exclusively) for (?:real |genuine |direct )?(?:job|hiring|employ|work)|do not (?:contact|email|spam|add|sell|use)|don'?t (?:contact|email|spam|add|sell|use)|recruiters?,? (?:please )?(?:don'?t|do not)|without (?:my )?consent|data protection|promot\w* (?:your |their )?services)/i;

export function parsePost(p: Post): Seeker {
  const text = plain(p.text);
  const location = field(text, "Location|Based in|Located");
  const techLine = field(text, "Technologies|Technology|Tech stack|Tech|Skills|Stack");
  const remoteLine = field(text, "Remote").toLowerCase();
  const emailLine = field(text, "E-?mail|Contact");
  const head = text.slice(0, 1500);
  // Skills in the order they listed them, then the kinds of work the rest of the post names.
  const at = (k: Skill) => ((i) => (i < 0 ? 10_000 : i))(techLine.search(k.find));
  const listed = SKILLS.filter((s) => s.find.test(techLine)).sort((a, b) => at(a) - at(b));
  const kinds = SKILLS.filter((s) => s.kind && !listed.includes(s) && s.find.test(head));
  const junior = /\b(intern(ship)?|student|new grad|recent grad|junior|entry[\s-]level|undergrad|bootcamp grad)\b/i.test(head);
  const senior = /\b(senior|staff|principal|architect|tech lead|team lead|head of|director|(?:[7-9]|[1-4]\d)\+?\s*(?:years|yrs|yoe))\b/i.test(head);
  return {
    id: p.id, author: p.author, location, cc: location ? countryOf(location) : null,
    city: ((c) => (COUNTRY_BY_NAME.some(([n]) => n === c) || /remote|europe|world|anywhere/.test(c) ? "" : c))(location.split(/[,/(|;·-]/)[0].trim().toLowerCase()),
    email: findEmail(emailLine) ?? findEmail(text.replace(/https?:\/\/\S+/g, " ")), emailHint: emailLine,
    remote: /\bonly\b|remote[\s-]first|fully remote/.test(remoteLine) ? "only" : /^(yes|yep|yeah|ok|open|preferr?ed|sure|hybrid|either|flexible|remote)/.test(remoteLine) ? "yes" : /^no\b/.test(remoteLine) ? "no" : "unknown",
    level: junior ? "junior" : senior ? "senior" : "mid", // someone asking for an internship or junior role gets one
    manager: /\b(engineering manager|head of|director|VP|CTO|team lead|tech lead)\b/i.test(head),
    skills: [...listed, ...kinds], techLine, listed: listed.length,
    noContact: NO_CONTACT.test(text),
  };
}

// ---------- jobs ----------

export type Job = {
  id: number; title: string; company: string; location: string; country: string | null; workplace: number; worldwide: boolean; allowed: string[] | null;
  level: number | null; role: string | null; employment: number | null; posted: string; last_seen: string; ats?: string | null;
  salary_min: number | null; salary_max: number | null; salary_cur: string | null; salary_period: string | null;
};

// Paid-task platforms and mass reposters: real listings, but not what someone asking for a job wants to be sent.
const SKIP_COMPANY = /mindrift|invisible|kodland|upwork|20four7|micro1|mercor|outlier|dataannotation|alignerr|toloka|crossover|turing|braintrust|lemon\.io|toptal|jobgether|remotehunter|bairesdev|x-team|andela|proxify|g2i|supportyourapp|welo ?data|appen|telus (?:digital|international)|oneforma|rws|lionbridge|handshake/i;
const TECH_ROLES = new Set(["engineering", "ai-ml", "data", "devops", "security", "design", "product", "science", "other"]);
const INGEST = (process.env.INGEST_URL || "").replace(/\/$/, "");
// One search at a time, with a pause: each is a scan of the live catalog, and the site reads the same database.
const cache = new Map<string, Job[]>();
async function search(q: string, cc: string): Promise<Job[]> {
  const key = `${q}|${cc}`;
  const hit = cache.get(key);
  if (hit) return hit;
  for (let i = 0; ; i++) {
    await new Promise((res) => setTimeout(res, 250));
    const r = await fetch(`${INGEST}/rpc/search_jobs`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ p_q: q, p_near: cc, p_posted_days: 45, p_sort: "new", p_limit: 100, p_secret: process.env.INGEST_SECRET }),
    });
    if (r.ok) {
      const rows = ((await r.json()) as { rows: Job[] }).rows;
      cache.set(key, rows);
      return rows;
    }
    const body = (await r.text()).slice(0, 200);
    if (i >= 3 || r.status === 403) throw new Error(`search_jobs ${r.status} ${body}`);
    await new Promise((res) => setTimeout(res, 15_000 * (i + 1))); // "D1 DB is overloaded": let it breathe
  }
}

const DAY = 86_400_000;
/** The first four skills they listed themselves (or, with no Technologies line, the kinds of work their post names). */
const strong = (s: Seeker, i: number) => i < 4 && (i < s.listed || s.listed === 0);
const used = new Map<number, number>(); // job id → emails it is already in this run, so one listing isn't sent to everyone
/** How well a job fits (0 = don't send). Exported for tests. */
export function score(s: Seeker, j: Job, now = Date.now()): number {
  if (!s.cc || SKIP_COMPANY.test(j.company)) return 0;
  if (j.role && !TECH_ROLES.has(j.role)) return 0;
  if (j.ats === "himalayas" || j.ats === "remoteok") return 0; // only jobs read from the company's own careers page
  if (now - new Date(j.last_seen).getTime() > 1.5 * DAY) return 0; // only jobs the last crawl still found open
  const remote = j.workplace === 3;
  if (remote && eligibility(j, s.cc) !== "yes") return 0;
  // On-site and hybrid jobs only in the city they named: "in India" is not near enough to send someone.
  if (!remote && (j.country !== s.cc || s.remote === "only" || s.city.length < 4 || !(j.location || "").toLowerCase().includes(s.city))) return 0;
  const t = j.title;
  const intern = j.level === 1 || j.employment === 4 || /\bintern(ship)?\b|\bworking student\b|\bapprentice/i.test(t);
  const big = j.level === 6 || /\b(director|vp|vice president|head of|chief)\b/i.test(t);
  const manager = /\bmanager\b/i.test(t) && !/\bproduct manager\b/i.test(t);
  const seniorTitle = (j.level ?? 0) >= 4 || /\b(senior|sr\.?|staff|principal|lead|architect)\b/i.test(t);
  if (intern && s.level !== "junior") return 0;
  if ((big || manager) && !s.manager) return 0;
  if (s.level === "junior" && seniorTitle) return 0;
  if (s.level === "mid" && ((j.level ?? 0) >= 5 || /\b(staff|principal|lead|architect)\b/i.test(t))) return 0;
  if (s.level !== "junior" && (j.level === 2 || /\b(junior|jr\.?|entry|graduate|associate)\b/i.test(t))) return 0;
  if (/\b(sales|account executive|recruiter|tutor|teacher|instructor|trainer|mentor|interviewer|professor|evaluator|annotat|freelance|writer|support (?:engineer|specialist)|solutions? (?:engineer|architect|consultant))\b/i.test(t)) return 0;
  if (/us citizen|clearance|afirmativa|mulheres|\bPCD\b|women only|^\W*\w*-?\d{4,}/i.test(t)) return 0; // not for everyone, or a title that leads with a ticket number
  if (!/engineer|developer|programmer|architect|scientist|analyst|designer|manager|owner|\bSRE\b|devops|lead\b|entwickler|desenvolvedor|d[ée]veloppeur|ing[ée]nieur|desarrollador|programador/i.test(t)) return 0;
  // A title that names languages or frameworks must name one of theirs: no .NET backend job for an Elixir person.
  const named = SKILLS.filter((k) => !k.kind && k.title.test(t));
  if (named.length && !named.some((k) => s.skills.includes(k))) return 0;
  let pts = 0;
  s.skills.forEach((k, i) => {
    if (k.title.test(t)) pts += strong(s, i) ? 6 - i : 1.5; // what they listed first counts most
  });
  if (!pts) {
    // Nothing they listed is in the title: a plain software job still fits someone who listed languages.
    if (!s.skills.some((k) => !k.kind) || !GENERIC.title.test(t)) return 0;
    pts = 1;
  }
  if (remote && s.remote !== "no") pts += 2;
  if (!remote && s.remote === "no") pts += 2;
  if (s.level === "senior" && seniorTitle) pts += 1;
  if (j.salary_max) pts += 0.5;
  pts += Math.max(0, 1 - (now - new Date(j.posted).getTime()) / (30 * DAY)); // newer first among equals
  return pts;
}

export async function pick(s: Seeker): Promise<{ jobs: Job[]; label: string } | null> {
  if (!s.cc || !s.skills.length) return null;
  const qs = [...new Set([...s.skills.slice(0, 4).map((k) => k.q[0]), ...s.skills.slice(0, 2).flatMap((k) => k.q.slice(1, 2)), GENERIC.q[0]])].slice(0, 6);
  const lists: Job[][] = [];
  for (const q of qs) lists.push(await search(q, s.cc));
  const seen = new Set<number>();
  const ranked = lists
    .flat()
    .filter((j) => !seen.has(j.id) && seen.add(j.id))
    .map((j) => ({ j, pts: score(s, j) }))
    .filter((x) => x.pts > 0 && (used.get(x.j.id) ?? 0) < 10)
    .map((x) => ({ j: x.j, pts: x.pts - 0.4 * (used.get(x.j.id) ?? 0) }))
    .sort((a, b) => b.pts - a.pts);
  const jobs: Job[] = [];
  const firms = new Set<string>(), titles = new Set<string>();
  for (const { j } of ranked) {
    const firm = j.company.toLowerCase().replace(/[^a-z0-9]/g, "").slice(0, 12), title = j.title.toLowerCase().replace(/[^a-z]/g, "");
    if (firms.has(firm) || titles.has(title)) continue;
    firms.add(firm);
    titles.add(title);
    jobs.push(j);
    if (jobs.length === 3) break;
  }
  if (jobs.length < 3) return null;
  // Name the email after what the three jobs share: the first listed skill found in at least two titles.
  const main = s.skills.find((k) => jobs.filter((j) => k.title.test(j.title)).length >= 2);
  const core = s.skills.filter((_, i) => strong(s, i));
  if (jobs.filter((j) => core.some((k) => k.title.test(j.title))).length < 2) return null; // too loose to call a match
  for (const j of jobs) used.set(j.id, (used.get(j.id) ?? 0) + 1);
  return { jobs, label: main?.label ?? "software" };
}

// ---------- the email ----------

const thePlace = (cc: string) => (cc === "PS" ? "Palestine" : countryName(cc) === cc ? (names.of(cc) ?? cc) : countryName(cc));

export function compose(s: Seeker, jobs: Job[], label: string) {
  const cc = s.cc!;
  const tier = tierFor(cc);
  const p = pricesFor(tier); // the same price the pricing page shows them (lib/tiers.ts)
  const allRemote = jobs.every((j) => j.workplace === 3);
  const noun = `${label} jobs`;
  const subject = `3 open ${noun} you can take ${allRemote ? "from" : "in"} ${thePlace(cc)}`;
  const main = SKILLS.find((k) => k.label === label);
  const alert = `${SITE}/?${new URLSearchParams({ ...(main ? { q: main.q[0] } : { role: "engineering" }), near: cc })}&${UTM}`;
  const listed = s.skills.slice(0, 3).map((k) => k.label).join(", ").replace(/, ([^,]+)$/, " and $1");
  const lines = jobs.flatMap((j, i) => {
    const where = j.workplace === 3 ? (j.worldwide ? "Remote · worldwide" : `Remote · open to ${thePlace(cc)}`) : [j.workplace === 2 ? "Hybrid" : "On-site", j.location].filter(Boolean).join(" · ");
    return [`${i + 1}. ${j.title}, ${j.company}`, `   ${[where, salaryText(j)].filter(Boolean).join(" · ")}`, `   ${SITE}${jobPath(j)}?${UTM}`, ""];
  });
  // 40% off, worked out from the listed prices so the email can't drift from the pricing page.
  const off = (price: string) => {
    const n = Number(price.replace(/[^0-9.]/g, "")) * (1 - FOUNDING.off / 100);
    return `${price.replace(/[0-9.,]+.*/, "")}${n.toLocaleString("en-IN", { minimumFractionDigits: Number.isInteger(n) ? 0 : 2, maximumFractionDigits: 2 })}`;
  };
  const pitch = [
    "If you're applying to a lot of jobs, membership is built for that:",
    "- The direct apply link on every job, on the company's own site, with no daily limit.",
    "- New matches emailed right after each check instead of once a day, so you apply while the posting is fresh.",
    ...(FOUNDING.code
      ? [
          `- Founding price: the first ${FOUNDING.spots} members get ${FOUNDING.off}% off and keep it for as long as they stay. That's ${off(p.pro_monthly)} a month instead of ${p.pro_monthly}, or ${off(p.pro_yearly)} for a whole year instead of ${p.pro_yearly}. Code ${FOUNDING.code} at checkout; it stops working after ${FOUNDING.spots} uses.`,
        ]
      : []),
    `- Not sure yet? ${starterTerms(starterPlan(tier) ?? "pro_week", tier)} You can get a refund within 14 days if it doesn't work as described.`,
    `${SITE}/pricing?${UTM}`,
  ];
  const text = [
    `Hi ${s.author},`,
    "",
    `You posted in this month's Hacker News "Who wants to be hired?" thread${listed ? ` and listed ${listed}` : ""}, based in ${thePlace(cc)}. We run IsItRemote, a job search that reads each listing for who can really apply. These three match what you listed, and all three were still open on the company's own careers page at our last daily check:`,
    "",
    ...lines,
    "Two free things, if these are useful:",
    `- One email a day with only the new ${noun} you can take ${allRemote ? "from" : "in"} ${thePlace(cc)}. Turn it on here: ${alert}`,
    `- Search and every filter work without an account. With a free account you can also apply to ${ACCOUNT_KEYS} jobs a day.`,
    "",
    ...pitch,
    "",
    "This is the only email we'll send you unless you turn on the alert yourself. If a match is off, reply and say so: a person reads the replies.",
    "",
    "IsItRemote team",
    SITE,
    ...(POSTAL ? [POSTAL] : []),
  ].join("\n");
  return { subject, text };
}

// US anti-spam law (CAN-SPAM) wants a postal address in every marketing email. Until HN_POSTAL_ADDRESS is set,
// nobody in the US is emailed, whatever HN_CC says (owner's call, 27 Dec).
const POSTAL = (process.env.HN_POSTAL_ADDRESS || "").trim();

// ---------- who was already emailed ----------
// docs/marketing/outreach/hn-sent.json, committed by the workflow after each run. It holds no address: the HN
// comment id and a SHA-256 of the address per email sent, plus "stop": hashes of people who asked not to be written to.
type Log = { stop: string[]; sent: Record<string, { h: string | null; s: "sent" | "failed"; at: string }> };
const LOG = new URL("../../docs/marketing/outreach/hn-sent.json", import.meta.url);
const readLog = (): Log => JSON.parse(readFileSync(LOG, "utf8")) as Log;
const writeLog = (l: Log) => writeFileSync(LOG, `${JSON.stringify(l, null, 1)}\n`);
const sha = (s: string) => createHash("sha256").update(s.trim().toLowerCase()).digest("hex");
const mask = (e: string) => e.replace(/^(.).*(@.).*(\.[a-z]+)$/, "$1***$2***$3");

async function main() {
  const arg = (n: string) => ((i) => (i > 0 ? process.argv[i + 1] : undefined))(process.argv.indexOf(`--${n}`));
  const RESEND = process.env.RESEND_API_KEY || "";
  const DRY = process.argv.includes("--dry-run") || !RESEND;
  const limit = Number(arg("limit") ?? 15);
  const show = Number(arg("show") ?? 0);
  const thread = Number(arg("thread") || 0) || (await latestThread());
  const want = (process.env.HN_CC || "").toUpperCase(); // "" = everyone outside the US; "ALL"; or extra codes
  const t = await getJson<{ title: string; children: { id: number; author: string | null; text: string | null }[] }>(`https://hn.algolia.com/api/v1/items/${thread}`);
  if (!/who wants to be hired/i.test(t.title)) throw new Error(`#${thread} is "${t.title}", not a Who wants to be hired thread`);
  const posts = t.children.filter((c) => c.text && c.author) as Post[];
  const seekers = posts.map(parsePost);
  const stats: Record<string, number> = { posts: posts.length };
  const bump = (k: string) => (stats[k] = (stats[k] ?? 0) + 1);

  if (process.argv.includes("--parse-only")) {
    const by: Record<string, number> = {};
    for (const s of seekers) {
      bump(s.email ? "email" : /profile/i.test(s.emailHint) ? "email in profile" : "no email");
      bump(s.cc ? "country" : "no country");
      bump(s.skills.length ? "skills" : "no skills");
      by[s.cc ?? "??"] = (by[s.cc ?? "??"] ?? 0) + 1;
    }
    console.log(stats, Object.entries(by).sort((a, b) => b[1] - a[1]).map(([k, v]) => `${k} ${v}`).join(" · "));
    for (const s of seekers.filter((x) => !x.cc).slice(0, show)) console.log(`no country: "${s.location}"`);
    return;
  }
  if (!INGEST || !process.env.INGEST_SECRET) throw new Error("Need INGEST_URL and INGEST_SECRET.");

  const log = readLog();
  const doneIds = new Set(Object.keys(log.sent));
  const doneHashes = new Set([...log.stop, ...Object.values(log.sent).map((x) => x.h).filter(Boolean)]);
  let sent = 0, shown = 0;
  for (const s of seekers) {
    if (sent >= limit) break;
    if (doneIds.has(String(s.id))) { bump("already emailed"); continue; }
    if (!s.cc) { bump("no country in post"); continue; }
    if (tierOf(s.cc) !== "usd") { bump("not a Tier 1 country"); continue; } // the owner's call, 30 Dec: Tier 1 only
    if (CONSENT_FIRST.has(s.cc)) { bump("law wants consent first (Europe, UK, Canada...)"); continue; }
    if (s.noContact) { bump("post limits who may contact them"); continue; }
    if (want !== "ALL" && s.cc === "US" && !want.split(",").includes("US")) { bump("in the US (not in this run)"); continue; }
    if (s.cc === "US" && !POSTAL && !DRY) { bump("in the US (paused: no postal address yet)"); continue; }
    if (!s.skills.length) { bump("no skills we search"); continue; }
    if (!s.email && /profile/i.test(s.emailHint)) {
      // "Email: in profile": the address they point to, on their public HN profile.
      const u = await getJson<{ about?: string | null }>(`https://hn.algolia.com/api/v1/users/${encodeURIComponent(s.author)}`).catch(() => null);
      s.email = u?.about ? findEmail(plain(u.about).replace(/https?:\/\/\S+/g, " ")) : null;
    }
    if (!s.email) { bump("no readable address"); continue; }
    const hash = sha(s.email);
    if (doneHashes.has(hash)) { bump("already emailed"); continue; }
    const m = await pick(s);
    if (!m) { bump("fewer than 3 good matches"); continue; }
    const mail = compose(s, m.jobs, m.label);
    if (DRY) {
      bump(`would send: ${s.cc}`);
      sent++;
      if (shown++ < show) console.log(`\n===== ${s.author} (${mask(s.email)}) · ${s.cc} · ${s.level} · remote ${s.remote} · listed: ${s.techLine.slice(0, 110)}\nSubject: ${mail.subject}\n${shown > 2 ? m.jobs.map((j) => `  - ${j.title}, ${j.company} [${j.workplace === 3 ? "remote" : j.location}]`).join("\n") : mail.text}`);
      continue;
    }
    const r = await fetch("https://api.resend.com/emails", {
      method: "POST",
      // The key makes Resend drop a repeat of the same email within a day, should a run be started twice.
      headers: { authorization: `Bearer ${RESEND}`, "content-type": "application/json", "idempotency-key": `hn-seeker/${s.id}` },
      body: JSON.stringify({ from: FROM, to: s.email, reply_to: "hello@isitremote.com", subject: mail.subject, text: mail.text,
        headers: { "List-Unsubscribe": "<mailto:hello@isitremote.com?subject=stop>" } }),
    });
    if (r.status === 429) {
      // Daily or per-second limit: stop; tomorrow's run carries on from here.
      console.log(`Resend said 429 (${(await r.text()).slice(0, 120)}): stopping for today.`);
      break;
    }
    log.sent[String(s.id)] = { h: hash, s: r.ok ? "sent" : "failed", at: new Date().toISOString() };
    writeLog(log); // after every email, so a crash later in the run loses nothing
    doneHashes.add(hash);
    if (r.ok) { sent++; bump("sent"); } else { bump("failed"); console.error(`#${s.id}: resend ${r.status} ${(await r.text()).slice(0, 160).replace(/[^\s@"'<>]+@[^\s@"'<>]+/g, "<email>")}`); /* logs are public (crawler repo) */ }
    await new Promise((res) => setTimeout(res, 700)); // Resend allows 2 requests a second
  }
  console.log(`\n${t.title} (#${thread})${DRY ? " · DRY RUN" : ""}`);
  for (const [k, v] of Object.entries(stats)) console.log(`  ${String(v).padStart(4)}  ${k}`);
  if (sent >= limit) console.log(`  stopped at the limit of ${limit}; the next run carries on.`);
}

if (import.meta.url === `file://${process.argv[1]}`) main().catch((e) => { console.error(e); process.exit(1); });
