export function timeAgo(iso?: string | null, now = Date.now()): string {
  if (!iso) return "";
  const s = Math.max(0, (now - new Date(iso).getTime()) / 1000);
  if (s < 60) return "just now";
  const m = s / 60;
  if (m < 60) return `${Math.floor(m)} min ago`;
  const h = m / 60;
  if (h < 24) return `${Math.floor(h)} h ago`;
  const d = h / 24;
  if (d < 30) return `${Math.floor(d)} d ago`;
  const mo = d / 30;
  if (mo < 12) return `${Math.floor(mo)} mo ago`;
  return `${Math.floor(mo / 12)} y ago`;
}

const PERIOD: Record<string, string> = { y: "a year", m: "a month", w: "a week", d: "a day", h: "an hour" };
const SYMBOL: Record<string, string> = { USD: "$", EUR: "€", GBP: "£", INR: "₹", CAD: "CA$", AUD: "A$", JPY: "¥", BRL: "R$" };

function compact(n: number): string {
  if (n >= 1_000_000) return `${+(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1000) return `${+(n / 1000).toFixed(n >= 100_000 ? 0 : 1)}k`;
  return String(n);
}

type Pay = { salary_min?: number | null; salary_max?: number | null; salary_cur?: string | null; salary_period?: string | null };
// 31 Dec 2026: the first job US visitors saw paid "$28–35 a month": the company's own listing had the wrong unit. In these
// currencies pay outside these limits is a mistake, so it is hidden rather than guessed at.
const STRONG = new Set(["USD", "EUR", "GBP", "CAD", "AUD", "CHF", "SGD", "NZD"]);
const FLOOR: Record<string, number> = { m: 100, w: 50, d: 8, h: 1 };

/** False for no pay, for a wrong unit, and for placeholders like "₹1 a year": some companies fill the field with 1 (27 Dec 2026). */
export function realPay(j: Pay): boolean {
  const top = Math.max(j.salary_min ?? 0, j.salary_max ?? 0);
  const unit = j.salary_period || "y";
  if (STRONG.has((j.salary_cur || "USD").trim()) && (top < (FLOOR[unit] ?? 0) || (unit === "h" && (j.salary_min || top) > 1000))) return false;
  return top > 1 && (unit !== "y" || top >= 1000);
}

export function salaryText(j: Pay): string {
  if (!realPay(j)) return "";
  const lo = j.salary_min ?? null;
  const hi = j.salary_max ?? null;
  const cur = (j.salary_cur || "USD").trim();
  const sym = SYMBOL[cur] ?? `${cur} `;
  const range = lo && hi && lo !== hi ? `${sym}${compact(lo)}–${compact(hi)}` : `${sym}${compact((hi || lo) as number)}`;
  return `${range} ${PERIOD[j.salary_period || "y"] ?? ""}`.trim();
}

export function slugify(s: string, max = 70): string {
  return s
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .replace(/&/g, " and ")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, max)
    .replace(/-+$/g, "");
}

export function jobPath(j: { id: number; title: string; company: string }): string {
  return `/job/${j.id}-${slugify(`${j.title} at ${j.company}`)}`;
}

export function parseJobId(param: string): number | null {
  const m = /^(\d+)/.exec(param);
  return m ? Number(m[1]) : null;
}

export const nf = new Intl.NumberFormat("en-US");

export function initials(name: string): string {
  return (name.match(/[A-Za-z0-9]/g) || ["?"]).slice(0, 1).join("").toUpperCase();
}

/** The card's location line. 21 Dec 2026: some postings list every country they hire in ("Afghanistan, Albania,
 *  Algeria, …"), which says nothing to the reader; the country tag already answers "can I take it?". A list of more
 *  than three places becomes "Berlin + 12 more", or disappears on a remote job. */
export function placeText(job: { location?: string | null; workplace?: number | null }): string | null {
  // "Hyderabad, , India": empty parts from the source are dropped (24 Dec).
  const loc = job.location?.replace(/(?:\s*,)+\s*,/g, ",").replace(/^[\s,]+|[\s,]+$/g, "").trim();
  if (!loc) return null;
  const parts = loc.split(/\s*[;|•·]\s*|,\s*(?=[A-Z])/).filter(Boolean);
  if (parts.length > 3) {
    // "Remote - US, Remote - Canada, …" or a country roll-call: the tag says it better.
    if (job.workplace === 3) return null;
    return `${parts[0]} + ${parts.length - 1} more`;
  }
  return loc.length > 60 ? `${loc.slice(0, 60)}…` : loc;
}

/** A job's age for the paywall: when it was posted while that is a week or less, then that it is still open and when we
 *  last saw it on the company's page. 24 Dec 2026: "posted 1 mo ago" sat under "the day they're posted". */
export function jobAge(j: { posted?: string | null; first_seen: string; last_seen: string }, now = Date.now()): string {
  const posted = j.posted || j.first_seen;
  return now - new Date(posted).getTime() <= 7 * 86_400_000 ? `posted ${timeAgo(posted, now)}` : `still open, checked ${timeAgo(j.last_seen, now)}`;
}
