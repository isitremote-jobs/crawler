import { COUNTRIES, EMPLOYMENT_SLUG, LEVELS, ROLES, US_STATES, WORKPLACE_SLUG } from "./facts.ts";
import { placeOf } from "./places.ts";
import { titleBySlug } from "./titles.ts";

export type Filters = {
  q?: string;
  wp?: string; // remote | hybrid | onsite
  type?: string; // fulltime | parttime | contract | internship | temporary
  from?: string; // ISO-2: remote jobs open to this country
  near?: string; // ISO-2: every job someone living here can take: remote jobs open to it + on-site/hybrid jobs in it
  st?: string; // US state code: remote US jobs open to people in this state (sets from=US)
  role?: string;
  t?: string; // job-title slug from lib/titles.ts: the job title contains one of its phrases
  level?: string;
  posted?: string; // 1 | 7 | 30
  country?: string; // job located in
  city?: string; // slug from lib/places.ts (city, US state, province), only together with its `country`
  pay?: string; // "1" = only with salary
  ww?: string; // "1" = remote jobs open to every country
  visa?: string; // "1" = the posting says it sponsors visas
  sort?: string; // new | pay; none = best matches first (components/Board.tsx asks for "best", never the link)
  page?: string;
};

export const FILTER_KEYS: (keyof Filters)[] = ["q", "wp", "type", "from", "near", "st", "role", "t", "level", "posted", "country", "city", "pay", "ww", "visa", "sort", "page"];
export const PAGE_SIZE = 25;
export const MAX_PAGE = 40;

type SP = Record<string, string | string[] | undefined>;

export function cleanFilters(sp: SP): Filters {
  const one = (k: string) => {
    const v = sp[k];
    const s = (Array.isArray(v) ? v[0] : v)?.toString().trim().slice(0, 120);
    return s || undefined;
  };
  const iso = (v?: string) => (v && /^[a-zA-Z]{2}$/.test(v) ? v.toUpperCase() : undefined);
  const wp = one("wp");
  const type = one("type");
  const role = one("role");
  const level = one("level");
  const posted = one("posted");
  const page = one("page");
  const st = one("st")?.toUpperCase();
  const f: Filters = {
    q: one("q"),
    wp: wp && WORKPLACE_SLUG[wp] ? wp : undefined,
    type: type && EMPLOYMENT_SLUG[type] ? type : undefined,
    from: iso(one("from")),
    near: iso(one("near")),
    st: st && US_STATES.some((x) => x.code === st) ? st : undefined,
    role: role && ROLES.some((r) => r.slug === role) ? role : undefined,
    t: ((x) => (x && !x.filter ? x.slug : undefined))(titleBySlug(one("t"))),
    level: level && LEVELS.some((l) => l.slug === level) ? level : undefined,
    posted: posted && ["1", "7", "30"].includes(posted) ? posted : undefined,
    country: iso(one("country")),
    city: placeOf(iso(one("country")), one("city"))?.slug,
    pay: one("pay") === "1" ? "1" : undefined,
    ww: one("ww") === "1" ? "1" : undefined,
    visa: one("visa") === "1" ? "1" : undefined,
    sort: ["pay", "new"].includes(one("sort") ?? "") ? one("sort") : undefined,
    page: page && /^\d{1,3}$/.test(page) && Number(page) > 1 ? String(Math.min(Number(page), MAX_PAGE)) : undefined,
  };
  return normalize(f);
}

/** "Open to <country>" only makes sense for remote jobs. */
export function normalize(f: Filters): Filters {
  if (f.st) f = { ...f, from: "US" };
  // "near" is the every-job version of "from"/"country": a narrower place filter replaces it.
  if (f.near && (f.from || f.ww || f.country)) f = { ...f, near: undefined };
  return f.from || f.ww ? { ...f, wp: "remote" } : f;
}

/**
 * Link to `base` with `change` applied to the current filters. Keys fixed by the page's path
 * (`preset`) stay out of the query string. Any change except paging goes back to page 1.
 */
export function buildHref(base: string, current: Filters, change: Partial<Filters>, preset: Filters = {}): string {
  const next: Filters = { ...current, ...change };
  if (!("page" in change)) delete next.page;
  if (change.wp && change.wp !== "remote") delete next.from;
  if (next.from !== "US") delete next.st;
  if ("country" in change && change.country !== current.country && !("city" in change)) delete next.city;
  const qs = new URLSearchParams();
  for (const k of FILTER_KEYS) {
    const v = next[k];
    if (!v || preset[k] === v) continue;
    qs.set(k, v);
  }
  const s = qs.toString();
  return s ? `${base}?${s}` : base;
}

export function activeCount(f: Filters, preset: Filters = {}): number {
  return FILTER_KEYS.filter((k) => k !== "page" && k !== "sort" && f[k] && preset[k] !== f[k]).length;
}

export function countrySlug(code: string): string {
  const name = COUNTRIES.find((c) => c.code === code.toUpperCase())?.name ?? code;
  return name
    .replace(/^the /, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");
}

export function countryFromSlug(slug: string): string | null {
  return COUNTRIES.find((c) => countrySlug(c.code) === slug)?.code ?? null;
}
