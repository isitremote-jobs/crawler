import { EMPLOYMENT_SLUG, LEVELS, WORKPLACE_SLUG } from "./facts.ts";
import type { Filters } from "./filters.ts";
import { placeOf } from "./places.ts";
import { titleBySlug } from "./titles.ts";

/** Filters → search_jobs RPC arguments. Shared by the site (lib/catalog.ts) and the alert emails (scripts/alerts.mts). */
export function searchArgs(f: Filters, opts: { companyId?: number; limit: number; offset?: number }) {
  const city = f.city ? placeOf(f.country, f.city) : null;
  return {
    p_q: f.q ?? null,
    p_workplace: f.wp ? WORKPLACE_SLUG[f.wp] : null,
    p_open_to: f.from ?? null,
    p_role: f.role ?? null,
    p_level: f.level ? (LEVELS.find((l) => l.slug === f.level)?.id ?? null) : null,
    p_posted_days: f.posted ? Number(f.posted) : null,
    p_country: f.country ?? null,
    p_company_id: opts.companyId ?? null,
    p_salary: f.pay === "1",
    p_worldwide: f.ww === "1",
    p_employment: f.type ? EMPLOYMENT_SLUG[f.type] : null,
    p_visa: f.visa === "1",
    ...(f.st ? { p_state: f.st } : {}),
    ...(f.near ? { p_near: f.near } : {}),
    ...(f.t && titleBySlug(f.t) ? { p_titles: titleBySlug(f.t)!.match } : {}),
    ...(city ? { p_city: { match: city.match, not: city.not ?? [] } } : {}),
    p_sort: f.sort === "pay" || f.sort === "best" ? f.sort : "new",
    p_limit: opts.limit,
    p_offset: opts.offset ?? 0,
  };
}
