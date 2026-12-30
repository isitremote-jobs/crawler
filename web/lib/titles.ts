// Job-title pages: "remote virtual assistant jobs open to people in Nigeria". People ask ChatGPT and Google for a job
// title, not for one of our 23 role groups, so each title here gets a page of its own per country (and one for all
// countries) when enough open jobs match. A job matches when its title contains one of the phrases, ignoring case:
// the same test runs in SQL (lib/jobsDb.ts, LIKE) for the list and in the ingest Worker (ingest/worker.js) for the
// counts, so the number in the page title is the number of jobs on the page.
// Keep phrases lowercase ASCII with no % or _ (LIKE wildcards), and specific enough not to match other words
// ("writer" would match "underwriter"). Slugs must not clash with a role slug in lib/facts.ts.
// Its only import is lib/cities.ts (no imports of its own): the ingest Worker bundles both as they are.
import { matchCities } from "./cities.ts";
import { matchRegions } from "./places.ts";

/**
 * `filter` marks a list that is not about the title text: jobs whose posting says it sponsors visas, internships,
 * and entry-level jobs. Those read the job's own columns (visa, employment, level) and have no phrases.
 * `jobs` overrides the "<name> jobs" wording.
 */
export type Title = { slug: string; name: string; match: string[]; filter?: "visa" | "internship" | "entry" | "hybrid" | "onsite"; jobs?: string };

export const TITLES: Title[] = [
  { slug: "account-executive", name: "account executive", match: ["account executive"] },
  { slug: "software-engineer", name: "software engineer", match: ["software engineer", "software developer"] },
  { slug: "product-manager", name: "product manager", match: ["product manager"] },
  { slug: "account-manager", name: "account manager", match: ["account manager"] },
  { slug: "business-development", name: "business development", match: ["business development"] },
  { slug: "project-manager", name: "project manager", match: ["project manager"] },
  { slug: "program-manager", name: "program manager", match: ["program manager"] },
  { slug: "marketing-manager", name: "marketing manager", match: ["marketing manager"] },
  { slug: "sales-manager", name: "sales manager", match: ["sales manager"] },
  { slug: "sales-representative", name: "sales representative", match: ["sales representative", "sales rep "] },
  { slug: "sales-development-representative", name: "sales development representative", match: ["sales development representative", "business development representative"] },
  { slug: "sales-engineer", name: "sales engineer", match: ["sales engineer", "solutions engineer"] },
  { slug: "customer-success-manager", name: "customer success", match: ["customer success"] },
  { slug: "java-developer", name: "Java developer", match: ["java ", "java/", "java,", "(java"] },
  { slug: "javascript-developer", name: "JavaScript and TypeScript developer", match: ["javascript", "typescript"] },
  { slug: "node-developer", name: "Node.js developer", match: ["node.js", "nodejs", "node js"] },
  { slug: "golang-developer", name: "Go developer", match: ["golang", "go developer", "go engineer"] },
  { slug: "dotnet-developer", name: ".NET developer", match: [".net", "c# "] },
  { slug: "ruby-developer", name: "Ruby on Rails developer", match: ["ruby", "rails"] },
  { slug: "wordpress-developer", name: "WordPress developer", match: ["wordpress"] },
  { slug: "shopify", name: "Shopify", match: ["shopify"] },
  { slug: "data-architect", name: "data architect", match: ["data architect"] },
  { slug: "analytics-engineer", name: "analytics", match: ["analytics engineer", "analytics manager", "analytics analyst", "bi developer", "bi analyst", "business intelligence"] },
  { slug: "platform-engineer", name: "platform engineer", match: ["platform engineer", "infrastructure engineer"] },
  { slug: "systems-administrator", name: "systems administrator", match: ["system administrator", "systems administrator", "sysadmin", "it support", "help desk", "helpdesk", "it administrator"] },
  { slug: "network-engineer", name: "network engineer", match: ["network engineer", "network administrator"] },
  { slug: "technical-account-manager", name: "technical account manager", match: ["technical account manager"] },
  { slug: "technical-program-manager", name: "technical program manager", match: ["technical program manager"] },
  { slug: "scrum-master", name: "Scrum master and agile coach", match: ["scrum master", "agile coach"] },
  { slug: "forward-deployed-engineer", name: "forward deployed engineer", match: ["forward deployed"] },
  { slug: "ai-researcher", name: "AI research", match: ["ai research", "research scientist", "research engineer"] },
  { slug: "prompt-engineer", name: "prompt engineer", match: ["prompt engineer"] },
  { slug: "ux-researcher", name: "UX researcher", match: ["ux research", "user research"] },
  { slug: "ui-designer", name: "UI and web designer", match: ["ui designer", "web designer", "visual designer"] },
  { slug: "content-marketing", name: "content marketing", match: ["content marketing", "content strategist", "content manager"] },
  { slug: "email-marketing", name: "email and lifecycle marketing", match: ["email marketing", "lifecycle marketing", "crm manager", "crm specialist"] },
  { slug: "community-manager", name: "community manager", match: ["community manager", "community lead"] },
  { slug: "demand-generation", name: "demand generation", match: ["demand generation", "demand gen"] },
  { slug: "partnerships-manager", name: "partnerships", match: ["partnerships", "partner manager"] },
  { slug: "sales-director", name: "sales director", match: ["sales director", "director of sales", "head of sales", "vp of sales", "vp sales"] },
  { slug: "inside-sales", name: "inside sales", match: ["inside sales"] },
  { slug: "customer-experience", name: "customer experience", match: ["customer experience", "client experience", "customer care"] },
  { slug: "onboarding-specialist", name: "onboarding and implementation", match: ["onboarding", "implementation specialist", "implementation manager", "implementation consultant"] },
  { slug: "project-coordinator", name: "project coordinator", match: ["project coordinator", "program coordinator"] },
  { slug: "administrative-assistant", name: "administrative assistant", match: ["administrative assistant", "admin assistant", "office manager", "office administrator"] },
  { slug: "chief-of-staff", name: "chief of staff", match: ["chief of staff"] },
  { slug: "payroll", name: "payroll", match: ["payroll"] },
  { slug: "controller", name: "financial controller", match: ["controller", "head of finance", "finance manager"] },
  { slug: "tax", name: "tax", match: ["tax ", " tax"] },
  { slug: "billing-specialist", name: "billing and collections", match: ["billing", "collections", "accounts receivable", "accounts payable"] },
  { slug: "underwriter", name: "underwriter", match: ["underwriter", "underwriting"] },
  { slug: "claims", name: "claims", match: ["claims"] },
  { slug: "medical-coder", name: "medical coding and billing", match: ["medical coder", "medical coding", "medical billing", "coding specialist"] },
  { slug: "pharmacist", name: "pharmacist", match: ["pharmacist", "pharmacy"] },
  { slug: "psychiatrist", name: "psychiatry", match: ["psychiatr"] },
  { slug: "psychologist", name: "psychologist and counselor", match: ["psychologist", "counselor", "counsellor", "social worker"] },
  { slug: "care-coordinator", name: "care coordinator", match: ["care coordinator", "care manager", "case manager", "patient care"] },
  { slug: "clinical-research", name: "clinical research", match: ["clinical research", "clinical trial"] },
  { slug: "curriculum-developer", name: "instructional design", match: ["instructional design", "curriculum", "learning designer", "learning experience"] },
  { slug: "editor", name: "editor and proofreader", match: ["editor", "proofread"] },
  { slug: "localization", name: "localization", match: ["localization", "localisation"] },
  { slug: "language-jobs", name: "language specialist", match: ["language lead", "language specialist", "linguist", "bilingual"] },
  { slug: "legal-operations", name: "contracts and legal operations", match: ["contract manager", "contracts manager", "legal operations", "legal assistant"] },
  { slug: "privacy", name: "privacy and data protection", match: ["privacy", "data protection"] },
  { slug: "risk-analyst", name: "risk and fraud", match: ["risk analyst", "risk manager", "fraud"] },
  { slug: "procurement", name: "procurement and supply chain", match: ["procurement", "supply chain", "purchasing", "sourcing manager"] },
  { slug: "revenue-operations", name: "revenue and sales operations", match: ["revenue operations", "sales operations", "revops"] },
  { slug: "growth-manager", name: "growth", match: ["growth manager", "head of growth", "growth lead", "growth product"] },
  { slug: "game-developer", name: "game developer", match: ["game developer", "game designer", "unity developer", "unreal", "gameplay"] },
  { slug: "blockchain-developer", name: "blockchain and crypto", match: ["blockchain", "solidity", "smart contract", "web3", "crypto"] },
  { slug: "embedded-engineer", name: "embedded and firmware", match: ["embedded", "firmware"] },
  { slug: "contract-jobs", name: "contract", match: ["contract)", "(contract", "contractor", "- contract", "contract -"] },
  { slug: "customer-service-representative", name: "customer service", match: ["customer service", "customer support"] },
  { slug: "technical-support", name: "technical support", match: ["technical support", "support engineer"] },
  { slug: "virtual-assistant", name: "virtual assistant", match: ["virtual assistant"] },
  { slug: "executive-assistant", name: "executive assistant", match: ["executive assistant"] },
  { slug: "data-entry", name: "data entry", match: ["data entry"] },
  { slug: "full-stack-developer", name: "full stack developer", match: ["full stack", "fullstack", "full-stack"] },
  { slug: "backend-developer", name: "backend developer", match: ["backend", "back-end", "back end"] },
  { slug: "frontend-developer", name: "frontend developer", match: ["frontend", "front-end", "front end"] },
  { slug: "react-developer", name: "React developer", match: ["react"] },
  { slug: "python-developer", name: "Python developer", match: ["python"] },
  { slug: "php-developer", name: "PHP and Laravel developer", match: ["php", "laravel"] },
  { slug: "mobile-developer", name: "mobile developer", match: ["mobile developer", "mobile engineer", "ios developer", "ios engineer", "android developer", "android engineer", "react native", "flutter"] },
  { slug: "devops-engineer", name: "DevOps engineer", match: ["devops", "site reliability"] },
  { slug: "cloud-engineer", name: "cloud engineer", match: ["cloud engineer", "cloud architect"] },
  { slug: "security-engineer", name: "security engineer", match: ["security engineer", "security analyst", "cybersecurity", "cyber security"] },
  { slug: "qa-engineer", name: "QA engineer", match: ["qa engineer", "quality assurance", "test engineer", "qa analyst", "sdet"] },
  { slug: "data-engineer", name: "data engineer", match: ["data engineer"] },
  { slug: "data-scientist", name: "data scientist", match: ["data scientist"] },
  { slug: "data-analyst", name: "data analyst", match: ["data analyst"] },
  { slug: "business-analyst", name: "business analyst", match: ["business analyst"] },
  { slug: "machine-learning-engineer", name: "machine learning engineer", match: ["machine learning", "ml engineer"] },
  { slug: "ai-engineer", name: "AI engineer", match: ["ai engineer"] },
  { slug: "ai-trainer", name: "AI trainer", match: ["ai training", "ai trainer", "ai tutor", "ai evaluator", "data annotat"] },
  { slug: "engineering-manager", name: "engineering manager", match: ["engineering manager"] },
  { slug: "solutions-architect", name: "solutions architect", match: ["solutions architect", "solution architect"] },
  { slug: "product-designer", name: "product designer", match: ["product designer", "ux designer", "ui/ux", "ux/ui"] },
  { slug: "graphic-designer", name: "graphic designer", match: ["graphic designer"] },
  { slug: "video-editor", name: "video editor", match: ["video editor"] },
  { slug: "product-owner", name: "product owner", match: ["product owner"] },
  { slug: "product-marketing-manager", name: "product marketing", match: ["product marketing"] },
  { slug: "digital-marketing", name: "digital marketing", match: ["digital marketing", "growth marketing", "performance marketing"] },
  { slug: "social-media-manager", name: "social media", match: ["social media"] },
  { slug: "seo-specialist", name: "SEO", match: ["seo "] },
  { slug: "content-writer", name: "content writer", match: ["content writer", "copywriter", "technical writer"] },
  { slug: "recruiter", name: "recruiter", match: ["recruiter", "talent acquisition"] },
  { slug: "hr-manager", name: "HR", match: ["hr manager", "human resources", "people partner", "hr business partner", "hr generalist"] },
  { slug: "operations-manager", name: "operations manager", match: ["operations manager"] },
  { slug: "accountant", name: "accountant", match: ["accountant", "bookkeeper"] },
  { slug: "financial-analyst", name: "financial analyst", match: ["financial analyst", "finance analyst"] },
  { slug: "compliance", name: "compliance", match: ["compliance"] },
  { slug: "legal-counsel", name: "legal counsel", match: ["counsel", "paralegal", "attorney"] },
  { slug: "nurse", name: "nurse", match: ["nurse"] },
  { slug: "therapist", name: "therapist", match: ["therapist"] },
  { slug: "physician", name: "physician", match: ["physician"] },
  { slug: "insurance-agent", name: "insurance agent", match: ["insurance agent", "insurance sales"] },
  { slug: "teacher", name: "teacher and tutor", match: ["teacher", "tutor", "instructor"] },
  { slug: "translator", name: "translator", match: ["translator", "translation", "interpreter"] },
  { slug: "transcriptionist", name: "transcription", match: ["transcription"] },
  { slug: "salesforce", name: "Salesforce", match: ["salesforce"] },
  { slug: "part-time", name: "part-time", match: ["part time", "part-time"] },
  { slug: "freelance", name: "freelance", match: ["freelance"] },
  { slug: "junior", name: "junior", match: ["junior", "entry level", "entry-level"] },
  { slug: "visa-sponsorship", name: "visa sponsorship", match: [], filter: "visa" },
  { slug: "internship", name: "internship", jobs: "internships", match: [], filter: "internship" },
  { slug: "entry-level", name: "entry-level", match: [], filter: "entry" },
  // Workplace lists for jobs located in a place (/jobs/in/united-kingdom/london/hybrid). Never remote lists.
  { slug: "hybrid", name: "hybrid", match: [], filter: "hybrid" },
  { slug: "on-site", name: "on-site", match: [], filter: "onsite" },
];

export const titleBySlug = (slug?: string | null) => TITLES.find((t) => t.slug === slug) ?? null;
/** Every title whose phrases appear in this job title. */
export const matchTitles = (jobTitle: string): Title[] => {
  const s = jobTitle.toLowerCase();
  return TITLES.filter((t) => t.match.some((m) => s.includes(m)));
};
type CountRow = { title: string; reach?: string | null; worldwide?: number | boolean | null; visa?: number | boolean | null; employment?: number | null; level?: number | null; workplace?: number | null };
/** The same tests as the site's search filters: visa = 1, employment 4 = internship, level 2 = entry level,
 *  workplace 2 = hybrid, 1 = on-site. */
const FILTERS: Record<NonNullable<Title["filter"]>, (r: CountRow) => boolean> = {
  visa: (r) => r.visa === 1 || r.visa === true,
  internship: (r) => r.employment === 4,
  entry: (r) => r.level === 2,
  hybrid: (r) => r.workplace === 2,
  onsite: (r) => r.workplace === 1,
};
const FILTER_TITLES = TITLES.filter((t) => t.filter);

/** Open remote jobs per title: all of them, the ones open worldwide, and per country named in the posting ("slug:IN"). */
export type TitleCounts = { remote: Record<string, number>; worldwide: Record<string, number>; openTo: Record<string, number> };
export const emptyTitleCounts = (): TitleCounts => ({ remote: {}, worldwide: {}, openTo: {} });

/** Add open remote jobs to the counts. `reach` is the jobs.reach column: ",US,CA," (",WW," when worldwide). */
export function tallyTitles(rows: Iterable<CountRow>, into: TitleCounts = emptyTitleCounts()): TitleCounts {
  for (const r of rows) {
    const hits = [...matchTitles(String(r.title ?? "")), ...FILTER_TITLES.filter((t) => FILTERS[t.filter!](r))];
    if (!hits.length) continue;
    const ww = r.worldwide === 1 || r.worldwide === true;
    const codes = ww ? [] : [...new Set(String(r.reach ?? "").split(",").filter((c) => c && c !== "WW"))];
    for (const t of hits) {
      into.remote[t.slug] = (into.remote[t.slug] ?? 0) + 1;
      if (ww) into.worldwide[t.slug] = (into.worldwide[t.slug] ?? 0) + 1;
      for (const c of codes) into.openTo[`${t.slug}:${c}`] = (into.openTo[`${t.slug}:${c}`] ?? 0) + 1;
    }
  }
  return into;
}

/** Open jobs located in a country, per role group and per job title: "software-engineer:IN" → 412. Every workplace
 *  counts (on-site, hybrid, and remote jobs based there). The /jobs/in/<country>/<topic> pages read these.
 *  Cities (lib/cities.ts): "@bangalore:IN" is every job in the city, "software-engineer:IN:bangalore" one topic there. */
export type LocalCounts = Record<string, number>;
type LocalRow = CountRow & { country?: string | null; role?: string | null; location?: string | null };
export function tallyLocal(rows: Iterable<LocalRow>, into: LocalCounts = {}): LocalCounts {
  for (const r of rows) {
    const cc = String(r.country ?? "").toUpperCase();
    if (!/^[A-Z]{2}$/.test(cc)) continue;
    const slugs = [...matchTitles(String(r.title ?? "")), ...FILTER_TITLES.filter((t) => FILTERS[t.filter!](r))].map((t) => t.slug);
    if (r.role) slugs.push(r.role);
    for (const s of slugs) into[`${s}:${cc}`] = (into[`${s}:${cc}`] ?? 0) + 1;
    for (const city of [...matchCities(cc, r.location), ...matchRegions(cc, r.location)]) {
      into[`@${city.slug}:${cc}`] = (into[`@${city.slug}:${cc}`] ?? 0) + 1;
      for (const s of slugs) into[`${s}:${cc}:${city.slug}`] = (into[`${s}:${cc}:${city.slug}`] ?? 0) + 1;
    }
  }
  return into;
}
/** Pairs with fewer jobs than this are not kept: far below the size a page needs, and it keeps the stored row small. */
export const LOCAL_KEEP = 3;
export const pruneLocal = (c: LocalCounts): LocalCounts => Object.fromEntries(Object.entries(c).filter(([, n]) => n >= LOCAL_KEEP));
