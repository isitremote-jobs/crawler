import { OTHER_COUNTRIES } from "./countryNames.ts";

// Labels and lookups shared by server and client code. Mirrors worker/irw facts.

export const WORKPLACE: Record<number, string> = { 0: "Not stated", 1: "On-site", 2: "Hybrid", 3: "Remote" };
export const WORKPLACE_SLUG: Record<string, number> = { remote: 3, hybrid: 2, onsite: 1 };

export const LEVELS: { id: number; slug: string; label: string }[] = [
  { id: 1, slug: "intern", label: "Internship" },
  { id: 2, slug: "entry", label: "Entry level" },
  { id: 3, slug: "mid", label: "Mid level" },
  { id: 4, slug: "senior", label: "Senior" },
  { id: 5, slug: "lead", label: "Lead / Staff" },
  { id: 6, slug: "director", label: "Director+" },
];
export const levelLabel = (id?: number | null) => LEVELS.find((l) => l.id === id)?.label ?? "";

export const ROLES: { slug: string; label: string; plural: string }[] = [
  { slug: "engineering", label: "Engineering", plural: "Software engineering jobs" },
  { slug: "ai-ml", label: "AI & ML", plural: "AI and machine learning jobs" },
  { slug: "data", label: "Data", plural: "Data jobs" },
  { slug: "devops", label: "DevOps & infra", plural: "DevOps and infrastructure jobs" },
  { slug: "security", label: "Security", plural: "Security jobs" },
  { slug: "design", label: "Design", plural: "Design jobs" },
  { slug: "product", label: "Product", plural: "Product manager jobs" },
  { slug: "marketing", label: "Marketing", plural: "Marketing jobs" },
  { slug: "sales", label: "Sales", plural: "Sales jobs" },
  { slug: "customer-support", label: "Customer support", plural: "Customer support jobs" },
  { slug: "operations", label: "Operations", plural: "Operations jobs" },
  { slug: "finance", label: "Finance", plural: "Finance and accounting jobs" },
  { slug: "legal", label: "Legal", plural: "Legal jobs" },
  { slug: "hr", label: "HR & recruiting", plural: "HR and recruiting jobs" },
  { slug: "writing", label: "Writing & content", plural: "Writing and content jobs" },
  { slug: "healthcare", label: "Healthcare", plural: "Healthcare jobs" },
  { slug: "education", label: "Education", plural: "Teaching and education jobs" },
  { slug: "science", label: "Science & research", plural: "Science and research jobs" },
  { slug: "hospitality", label: "Hospitality", plural: "Hospitality jobs" },
  { slug: "retail", label: "Retail", plural: "Retail jobs" },
  { slug: "logistics", label: "Logistics & driving", plural: "Logistics and driving jobs" },
  { slug: "manufacturing", label: "Manufacturing", plural: "Manufacturing jobs" },
  { slug: "skilled-trades", label: "Skilled trades", plural: "Skilled trades jobs" },
  { slug: "other", label: "Other", plural: "Other jobs" },
];
export const roleLabel = (slug?: string | null) => ROLES.find((r) => r.slug === slug)?.label ?? "";

export const EMPLOYMENT: Record<number, string> = { 1: "Full-time", 2: "Part-time", 3: "Contract", 4: "Internship", 5: "Temporary" };
export const EMPLOYMENT_SLUG: Record<string, number> = { fulltime: 1, parttime: 2, contract: 3, internship: 4, temporary: 5 };

// Countries we build "remote jobs from X" hubs for (the Global South first: that's who "remote (US only)" hurts).
export const COUNTRIES: { code: string; name: string; demonym?: string }[] = [
  { code: "IN", name: "India" },
  { code: "PH", name: "the Philippines" },
  { code: "PK", name: "Pakistan" },
  { code: "NG", name: "Nigeria" },
  { code: "KE", name: "Kenya" },
  { code: "ZA", name: "South Africa" },
  { code: "EG", name: "Egypt" },
  { code: "BD", name: "Bangladesh" },
  { code: "LK", name: "Sri Lanka" },
  { code: "NP", name: "Nepal" },
  { code: "ID", name: "Indonesia" },
  { code: "VN", name: "Vietnam" },
  { code: "MY", name: "Malaysia" },
  { code: "SG", name: "Singapore" },
  { code: "BR", name: "Brazil" },
  { code: "MX", name: "Mexico" },
  { code: "AR", name: "Argentina" },
  { code: "CO", name: "Colombia" },
  { code: "CL", name: "Chile" },
  { code: "PE", name: "Peru" },
  { code: "PL", name: "Poland" },
  { code: "RO", name: "Romania" },
  { code: "UA", name: "Ukraine" },
  { code: "PT", name: "Portugal" },
  { code: "ES", name: "Spain" },
  { code: "DE", name: "Germany" },
  { code: "FR", name: "France" },
  { code: "NL", name: "the Netherlands" },
  { code: "GB", name: "the United Kingdom" },
  { code: "IE", name: "Ireland" },
  { code: "TR", name: "Turkey" },
  { code: "AE", name: "the UAE" },
  { code: "IL", name: "Israel" },
  { code: "CA", name: "Canada" },
  { code: "US", name: "the United States" },
  { code: "AU", name: "Australia" },
  { code: "NZ", name: "New Zealand" },
  { code: "JP", name: "Japan" },
];
export const countryName = (code?: string | null) =>
  COUNTRIES.find((c) => c.code === (code || "").toUpperCase())?.name ?? OTHER_COUNTRIES[(code || "").toUpperCase()] ?? (code || "").toUpperCase();
export const countryShort = (code?: string | null) => countryName(code).replace(/^the /, "");
export const isKnownCountry = (code?: string | null) => COUNTRIES.some((c) => c.code === (code || "").toUpperCase());

export function flag(code?: string | null): string {
  const c = (code || "").toUpperCase();
  if (!/^[A-Z]{2}$/.test(c)) return "🌍";
  return String.fromCodePoint(...[...c].map((ch) => 0x1f1e6 + ch.charCodeAt(0) - 65));
}

export type Eligibility = "yes" | "no" | "unclear" | "na";

/** US states and DC, for "remote, but only if you live in Texas" rules (jobs.states, from worker/irw/us_states.py). */
export const US_STATES: { code: string; name: string }[] = [
  ["AL", "Alabama"], ["AK", "Alaska"], ["AZ", "Arizona"], ["AR", "Arkansas"], ["CA", "California"], ["CO", "Colorado"],
  ["CT", "Connecticut"], ["DE", "Delaware"], ["DC", "Washington, DC"], ["FL", "Florida"], ["GA", "Georgia"], ["HI", "Hawaii"],
  ["ID", "Idaho"], ["IL", "Illinois"], ["IN", "Indiana"], ["IA", "Iowa"], ["KS", "Kansas"], ["KY", "Kentucky"],
  ["LA", "Louisiana"], ["ME", "Maine"], ["MD", "Maryland"], ["MA", "Massachusetts"], ["MI", "Michigan"], ["MN", "Minnesota"],
  ["MS", "Mississippi"], ["MO", "Missouri"], ["MT", "Montana"], ["NE", "Nebraska"], ["NV", "Nevada"], ["NH", "New Hampshire"],
  ["NJ", "New Jersey"], ["NM", "New Mexico"], ["NY", "New York"], ["NC", "North Carolina"], ["ND", "North Dakota"], ["OH", "Ohio"],
  ["OK", "Oklahoma"], ["OR", "Oregon"], ["PA", "Pennsylvania"], ["RI", "Rhode Island"], ["SC", "South Carolina"],
  ["SD", "South Dakota"], ["TN", "Tennessee"], ["TX", "Texas"], ["UT", "Utah"], ["VT", "Vermont"], ["VA", "Virginia"],
  ["WA", "Washington"], ["WV", "West Virginia"], ["WI", "Wisconsin"], ["WY", "Wyoming"],
].map(([code, name]) => ({ code, name }));
const STATE_NAME = Object.fromEntries(US_STATES.map((s) => [s.code, s.name]));
export const stateName = (code: string) => STATE_NAME[code] ?? code;

/** A US remote job's state rule in a few words: "Texas only", "CA, NY, WA only", "not in HI, AK", or null for none. */
export function statesText(states: string[] | null | undefined): string | null {
  if (!states?.length || states.length >= US_STATES.length) return null;
  if (states.length === 1) return `${stateName(states[0])} only`;
  if (states.length <= 3) return `${states.join(", ")} only`;
  const missing = US_STATES.map((s) => s.code).filter((c) => !states.includes(c));
  if (missing.length <= 3) return `not in ${missing.join(", ")}`;
  return `${states.length} states only`;
}

/** Can someone in `state` take this US remote job? null when the job names no state rule. */
export const stateOk = (states: string[] | null | undefined, state: string): boolean | null =>
  states?.length ? states.includes(state) : null;

/** Can someone in `country` take this job? Only meaningful for remote jobs. */
export function eligibility(job: { workplace: number; worldwide: boolean; allowed: string[] | null }, country: string): Eligibility {
  if (job.workplace !== 3) return "na";
  if (job.worldwide) return "yes";
  const allowed = job.allowed ?? [];
  if (!allowed.length) return "unclear";
  return allowed.includes(country.toUpperCase()) ? "yes" : "no";
}

export function eligibilityText(job: { workplace: number; worldwide: boolean; allowed: string[] | null }, country: string): string {
  const e = eligibility(job, country);
  const name = countryShort(country);
  if (e === "yes") return job.worldwide ? "Remote · worldwide" : `Remote · open to ${name}`;
  if (e === "no") {
    // 21 Dec: a PlanetScale job open in about 100 countries read "Remote · UAE, AT, BE + only" (the first three
    // codes, alphabetically). Past three countries, say how many and that the visitor's is not one of them.
    const allowed = job.allowed ?? [];
    if (allowed.length > 3) return `Remote · ${allowed.length} countries, not ${name}`;
    return `Remote · ${allowed.map(countryShort).join(", ")} only`;
  }
  if (e === "unclear") return "Remote · location rules unclear";
  return WORKPLACE[job.workplace] ?? "";
}

/** Roles that get their own "remote <role> jobs" pages. */
export const REMOTE_ROLES = ROLES.filter((r) => r.slug !== "other");
/** "Software engineering jobs" → "software engineering jobs", keeping AI, HR and DevOps as written. */
export const lowerPlural = (r: { plural: string }) => r.plural.replace(/^[A-Z][a-z]/, (m) => m.toLowerCase());
