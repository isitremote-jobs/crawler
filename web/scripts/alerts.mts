// Job alert emails: for every saved search that is due (instant for members, daily or weekly), find jobs posted since the last email and
// send one email through Resend. Two workflows in the crawler repo run it, each with its own alerts, so none goes twice:
//   alerts.yml          once a day: daily and weekly   node --experimental-strip-types scripts/alerts.mts [--dry-run]
//   instant-alerts.yml  after every crawl: instant     node --experimental-strip-types scripts/alerts.mts --instant
// Env: NEXT_PUBLIC_SUPABASE_URL, NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY (from .env.production), ALERTS_SECRET,
// RESEND_API_KEY (without it the run is a dry run), ALERTS_FROM (default "IsItRemote alerts <alerts@isitremote.com>"),
// INGEST_URL + INGEST_SECRET (job search runs on Cloudflare D1 through ingest/worker.js since 18 Dec 2026).
import { esc, mailButton, mailJobs, mailLink, mailLocked, mailMore, mailShell, mailText } from "../lib/mail.ts";
import { readFileSync } from "node:fs";
import { cleanFilters, type Filters } from "../lib/filters.ts";
import { countryShort, eligibility, eligibilityText } from "../lib/facts.ts";
import { jobPath, realPay, salaryText, timeAgo } from "../lib/format.ts";
import { searchArgs } from "../lib/searchArgs.ts";
import { tierOf } from "../lib/tiers.ts";
import { ACCOUNT_KEYS as FREE_PER_DAY } from "../lib/keys.ts"; // alert emails go to free accounts (23 Dec: 2 a day)

// The site's public build settings (Dodo product IDs and the founding code), so prices and checkout links in the
// email match the site's.
try {
  for (const line of readFileSync(new URL("../.env.production", import.meta.url), "utf8").split("\n")) {
    const m = /^(NEXT_PUBLIC_[A-Z0-9_]+)=(.*)$/.exec(line);
    if (m && !process.env[m[1]]) process.env[m[1]] = m[2].trim();
  }
} catch {
  // no file: prices fall back to Tier 1 and the pitch links to /pricing
}
const { checkoutUrl, PRICE_TEST, pricesFor, starterLabel, starterPlan, starterTerms, tierFor } = await import("../lib/billing.ts");

const SITE = "https://isitremote.com";
const TODAY_URL = `${SITE}/today?utm_source=alert&utm_medium=email`;
// 1 Jan 2027 (the owner's call): members get 10 jobs. Free accounts get the 3 best and up to 7 locked rows above them;
// the locked ones are only counted, never picked or looked up.
const MAX_JOBS = 10;
const FREE_JOBS = 3;
/** How many locked rows a free account's email shows: never more than the new jobs there really are. */
export const lockedCount = (found: number): number => Math.max(0, Math.min(found, MAX_JOBS) - FREE_JOBS);
// Instant emails in one run. Resend's free plan sends 100 emails a day, shared with the daily alerts; what doesn't fit
// goes out after the next crawl. Raise it with the Resend plan.
const INSTANT_CAP = 8;
// 30 Dec 2026: alerts stop once this many of the day's 100 free emails are used, so sign-in emails always have room (a
// failed one is a lost sign-up). The count resets at 00:00 UTC; people left out come first the next day.
const DAY_CAP = 65;
// Members pay for theirs (1 Jan 2027: the daily run had used 65 by morning, so only one member an hour got an email).
const MEMBER_DAY_CAP = 85;
/** Only the free plan reports a daily count; on a paid plan the header is missing and nothing is held back. */
export const quotaReached = (used: string | null, instant = false): boolean =>
  used !== null && used !== "" && Number.parseInt(used, 10) >= (instant ? MEMBER_DAY_CAP : DAY_CAP);

// member and pitched come from alert_queue since 20 Dec; an older queue leaves them out, and then nothing is pitched.
type Due = {
  id: number; name: string; params: Record<string, string>; frequency: "instant" | "daily" | "weekly"; unsub_token: string; last_sent_at: string; email: string;
  user_id?: string; member?: boolean; pitched?: boolean;
};
/** What a free account's email adds (20 Dec): the free applies in every email, and the 7-day pass once per person. */
type Free = { pitch: boolean; email?: string; userId?: string };
type Row = {
  id: number; title: string; company: string; location: string; workplace: number; worldwide: boolean; allowed: string[] | null; posted: string;
  salary_min: number | null; salary_max: number | null; salary_cur: string | null; salary_period: string | null;
  /** When the crawler first saw it; an ingest Worker from before 26 Dec leaves it out. */
  first_seen?: string;
  /** The company's logo; an ingest Worker from before 1 Jan 2027 leaves it out. */
  logo_url?: string | null;
};

/** The alerts one run handles: instant ones or all the others, longest waiting first. Among the others members come
 *  first, then Tier 1 countries (the owner's call, 30 Dec), because the day's emails can run out: everyone else shares
 *  what is left, one email a day at most. A lapsed member's instant alert
 *  comes back with member false and goes with the daily ones. */
export function pickDue<T extends Pick<Due, "frequency" | "last_sent_at" | "member"> & { params?: Due["params"] }>(due: T[], instant: boolean): T[] {
  const isInstant = (d: T) => d.frequency === "instant" && d.member !== false;
  const list = due.filter((d) => isInstant(d) === instant);
  const place = (d: T) => d.params?.near || d.params?.from || d.params?.country;
  const rank = (d: T) => (instant || d.member ? 0 : place(d) && tierOf(place(d)) === "usd" ? 1 : 2);
  return list.sort((a, b) => rank(a) - rank(b) || Date.parse(a.last_sent_at) - Date.parse(b.last_sent_at));
}

/** Jobs we found since the last email. By first_seen, not the employer's date: a job posted at 09:30 and found at 13:40
 *  is new to someone last emailed at 09:45. */
export const newSince = <T extends Pick<Row, "posted" | "first_seen">>(rows: T[], since: string): T[] =>
  rows.filter((r) => Date.parse(r.first_seen ?? r.posted) > Date.parse(since));

/** The order jobs stand in the email (1 Jan 2027: newest first put a director's job in a small town on top). Remote ones
 *  the reader can take come first when the alert covers a whole country, then pay shown, then levels most people can
 *  apply to. Ties stay newest first. */
export function bestFirst<T extends Row & { country?: string | null; level?: number | null }>(rows: T[], f: Filters): T[] {
  const score = (r: T) => {
    let n = realPay(r) ? 2 : 0;
    if (f.near && !f.wp && r.workplace === 3 && eligibility({ ...r, country: r.country ?? null }, f.near) === "yes") n += 4;
    if (!f.level && r.level != null && r.level >= 5) n -= 3;
    return n;
  };
  return rows.map((r, i) => ({ r, i, n: score(r) })).sort((a, b) => b.n - a.n || a.i - b.i).map((x) => x.r);
}

/** One job per company first, then the repeats, each part in its own order: a chain hiring in 40 towns filled the email. */
export function spread<T extends { company: string }>(rows: T[]): T[] {
  const seen = new Set<string>();
  const firsts = rows.filter((r) => !seen.has(r.company) && seen.add(r.company));
  const taken = new Set(firsts);
  return [...firsts, ...rows.filter((r) => !taken.has(r))];
}

/** "Customer Service Rep (06658) - 14520 Memorial Dr. Ste J": the store number and street say nothing in an email. */
export function shortTitle(title: string): string {
  const cut = title.replace(/\s*(?:Store\s*)?[(#-]*\s*\d{4,}\)?.*$/i, "").trim();
  return cut.length >= 8 ? cut : title;
}

/** "12 new Customer support jobs", not "12 new jobs for Customer support jobs". */
const PLAIN = /^(?:Remote|Hybrid|On-site|Entry|Part|Full|Senior|Junior|Customer|Support|Software|Data|Sales|Marketing|Design|Product|Healthcare|Finance|Operations|Writing|Education|Retail|Hospitality|Warehouse)\b/;
const named = (n: string, label: string) => {
  const name = PLAIN.test(label) ? label[0].toLowerCase() + label.slice(1) : label;
  return /\bjobs?\b/i.test(name) ? `${n} new ${n === "1" ? name.replace(/\bjobs\b/i, "job") : name}` : `${n} new ${n === "1" ? "job" : "jobs"} for ${name}`;
};

function env(name: string): string {
  if (process.env[name]) return process.env[name]!;
  try {
    const line = readFileSync(new URL("../.env.production", import.meta.url), "utf8").split("\n").find((l) => l.startsWith(`${name}=`));
    return line ? line.slice(name.length + 1).trim() : "";
  } catch {
    return "";
  }
}

const URL_ = env("NEXT_PUBLIC_SUPABASE_URL");
const KEY = env("NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY");
const SECRET = process.env.ALERTS_SECRET || "";
const RESEND = process.env.RESEND_API_KEY || "";
const FROM = process.env.ALERTS_FROM || "IsItRemote alerts <alerts@isitremote.com>";
const DRY = process.argv.includes("--dry-run") || !RESEND;

async function rpc<T>(fn: string, args: Record<string, unknown>): Promise<T> {
  const r = await fetch(`${URL_}/rest/v1/rpc/${fn}`, {
    method: "POST",
    headers: { apikey: KEY, authorization: `Bearer ${KEY}`, "content-type": "application/json" },
    body: JSON.stringify(args),
  });
  if (!r.ok) throw new Error(`${fn}: ${r.status} ${(await r.text()).slice(0, 200)}`);
  const body = await r.text(); // void functions (alert_sent, alert_pitched) reply with an empty body
  return (body ? JSON.parse(body) : null) as T;
}

// Jobs live in Cloudflare D1 since 18 Dec 2026: read them through the ingest Worker (ingest/worker.js).
const INGEST = (process.env.INGEST_URL || "").replace(/\/$/, "");
const INGEST_SECRET = process.env.INGEST_SECRET || "";
async function ingest<T>(fn: string, args: Record<string, unknown>): Promise<T> {
  const r = await fetch(`${INGEST}/rpc/${fn}`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ ...args, p_secret: INGEST_SECRET }),
  });
  if (!r.ok) throw new Error(`${fn}: ${r.status} ${(await r.text()).slice(0, 200)}`);
  return (await r.json()) as T;
}


/** The country an alert is about, and how its jobs relate to it: "open to" (remote, from=), "for people in" (near=),
 *  "in" (located there, country=). Null for an alert with no country. */
function place(f: Filters): { cc: string; phrase: string } | null {
  if (f.from) return { cc: f.from, phrase: `open to ${countryShort(f.from)}` };
  if (f.near) return { cc: f.near, phrase: `for people in ${countryShort(f.near)}` };
  if (f.country) return { cc: f.country, phrase: `in ${countryShort(f.country)}` };
  return null;
}

const foundAgo = (seen?: string) => (seen && Date.now() - Date.parse(seen) < 48 * 3600_000 ? `Found ${timeAgo(seen)}` : "");

/** "44+ more, from Acme, Globex and 9 other companies". */
function moreLine(n: string, shown: number, rest: Row[]): string {
  const names = [...new Set([...rest].sort((a, b) => Number(Boolean(b.logo_url)) - Number(Boolean(a.logo_url))).map((r) => r.company))];
  const left = Number.parseInt(n, 10) - shown;
  const head = left > 0 ? `${left}${n.endsWith("+") ? "+" : ""} more` : "More";
  if (!names.length) return `${head} on the site.`;
  const others = names.length - 2;
  return `${head}, from ${names.length === 1 ? names[0] : others > 0 ? `${names[0]}, ${names[1]} and ${others} other ${others === 1 ? "company" : "companies"}` : `${names[0]} and ${names[1]}`}.`;
}

/** `count`: how many new jobs there are in all ("37", "50+"); the email lists `jobs`. */
export function render(due: Pick<Due, "id" | "name" | "frequency" | "unsub_token">, f: Filters, jobs: Row[], more: boolean, free: Free | null = null, count?: string, rest: Row[] = []) {
  const unsub = `${SITE}/api/alerts/unsubscribe?id=${due.id}&t=${due.unsub_token}`;
  const line = (j: Row) => {
    const where = j.workplace === 3 && f.from ? eligibilityText(j, f.from) : j.location;
    const pay = salaryText(j);
    return { url: `${SITE}${jobPath(j)}`, title: j.title, sub: [j.company, where, pay].filter(Boolean).join(" · "), where, pay };
  };
  const items = jobs.map(line);
  const instant = due.frequency === "instant";
  const n = count ?? `${jobs.length}${more ? "+" : ""}`;
  const noun = n === "1" ? "job" : "jobs";
  const where = place(f);
  // 20 Dec: "12 new jobs open to Malaysia today" says what's inside better than the alert's long name.
  const subject = (instant
    ? `${named(n, due.name)}. Apply early`
    : where
      ? `${n} new ${noun} ${where.phrase} ${due.frequency === "weekly" ? "this week" : "today"}`
      : `${n} new ${noun}: ${due.name}`).slice(0, 120);
  // Free accounts: their free applies every time; the 7-day pass once, at their own country's price (lib/tiers.ts).
  // Tier 1 gets the $5 week (or the $1 trial while it is on), always with what it renews at. Without a known country the
  // email names no price and links to the plans, which do.
  const tier = tierFor(where?.cc);
  const starter = starterPlan(tier);
  // During the US price test this email can't know which price its reader was shown, so it names none and links to the
  // plans, which do (lib/priceTest.ts).
  const noPrice = !where || (PRICE_TEST && where.cc === "US");
  const passOn = Boolean(free?.pitch && starter);
  const buy = passOn && starter && !noPrice ? checkoutUrl(starter, { origin: SITE, tier, email: free?.email, userId: free?.userId }) : null;
  const passPrice = where && starter && !noPrice ? pricesFor(tier)[starter] : null;
  const freeLine = free ? `You can apply to ${FREE_PER_DAY} jobs a day free: open a job and press Apply.` : "";
  const pitchLine = passOn
    ? noPrice
      ? `Applying to more than ${FREE_PER_DAY}? Members get the apply link to every job.`
      : starter && starter !== "pro_week"
      ? `Applying to more than ${FREE_PER_DAY}? Get the apply link to every job. ${starterTerms(starter, tier)}`
      : `Applying to more than ${FREE_PER_DAY}? The 7-day pass gives you the apply link to every job for a week${passPrice ? ` for ${passPrice}` : ""}, paid once, no renewal.`
    : "";
  const locked = free ? lockedCount(Number.parseInt(n, 10)) : 0;
  const lockedLine = `${locked} more new ${locked === 1 ? "job" : "jobs"} for members`;
  const allUrl = `${SITE}/?${new URLSearchParams(f as Record<string, string>)}`;
  const unlockUrl = `${SITE}/unlock?utm_source=alert&utm_medium=email&utm_campaign=locked`;
  const pitchUrl = noPrice ? `${SITE}/unlock?utm_source=alert&utm_medium=email` : buy ?? `${SITE}/pricing?utm_source=alert&utm_medium=email`;
  // 27 Dec: the daily email links to "Your jobs today" (app/today): the best of the last day across all their alerts.
  const daily = due.frequency === "daily";
  const intro = instant
    ? `New since our last check for "${due.name}". Early applications are often read first, so apply while it's fresh:`
    : `New jobs for "${due.name}" since your last ${due.frequency === "weekly" ? "weekly" : "daily"} alert:`;
  const text = [
    intro,
    "",
    ...(locked ? [`${lockedLine}: ${unlockUrl}`, ""] : []),
    ...items.flatMap((i) => [`${i.title}`, `${i.sub}`, i.url, ""]),
    more ? `More: ${SITE}/?${new URLSearchParams(f as Record<string, string>)}` : "",
    ...(daily ? [`Your best new jobs today, with a fit score: ${TODAY_URL}`] : []),
    "",
    ...(freeLine ? [freeLine] : []),
    ...(pitchLine ? [pitchLine, pitchUrl, ""] : freeLine ? [""] : []),
    `Manage alerts: ${SITE}/account`,
    `Stop this alert: ${unsub}`,
  ].join("\n");
  // Counted over every new job found, not only the ones listed.
  const every = [...jobs, ...rest];
  const remote = f.wp === "remote" || f.from ? 0 : every.filter((j) => j.workplace === 3).length;
  const pays = every.filter((j) => salaryText(j)).length;
  const facts = locked ? "" : [remote ? `${remote} remote` : "", pays ? `${pays} with pay shown` : ""].filter(Boolean).join(" and ");
  const html = mailShell({
    preview: items.slice(0, 3).map((i) => shortTitle(i.title)).join(", "),
    title: subject.replace(/\. Apply early$/, ""),
    body: `<p style="font-size:15px;line-height:1.5;color:#66666e;margin:0">${esc(facts && every.length > 1 ? `Including ${facts}. New since your last email.` : "New since your last email.")}</p>
${locked ? `${mailLocked(locked, lockedLine, unlockUrl, `Get all ${locked + jobs.length} by email`)}
<p style="font-size:15px;font-weight:600;margin:28px 0 -6px">${jobs.length} picked for you, free</p>` : ""}
${mailJobs(items.map((i, k) => ({ url: i.url, title: shortTitle(i.title), company: jobs[k].company, logo: jobs[k].logo_url, sub: [jobs[k].company, i.where, i.pay ? "" : foundAgo(jobs[k].first_seen)].filter(Boolean).join(" · "), pay: i.pay, tag: i.pay ? foundAgo(jobs[k].first_seen) : "" })))}
${more && free ? `<p style="margin:6px 0 0;padding-top:18px;border-top:1px solid #e9e9ec;font-size:15px">${mailLink(allUrl, `Search all ${n} on the site`, "#111113")}</p>` : more ? mailMore(rest.map((x) => ({ company: x.company, logo: x.logo_url })), moreLine(n, jobs.length, rest), `${SITE}/?${new URLSearchParams(f as Record<string, string>)}`, `See all ${n} jobs`) : ""}
${daily ? `<p style="margin:20px 0 0;font-size:15px">${mailLink(TODAY_URL, "Your best new jobs today, with a fit score", "#111113")}</p>` : ""}
${freeLine && !pitchLine ? `<p style="color:#66666e;font-size:14px;margin:20px 0 0">${esc(freeLine)}</p>` : ""}
${pitchLine
  ? `<div style="background:#f6f6f8;border-radius:12px;padding:20px;margin:26px 0 0">${mailText(freeLine)}${mailText(pitchLine, true)}${mailButton(pitchUrl, noPrice ? "See the plans" : starter ? starterLabel(starter, tier) : "See the plans", true)}</div>`
  : ""}`,
    foot: `You get this ${instant ? "as new jobs appear" : due.frequency} because you saved this search on IsItRemote. ${mailLink(`${SITE}/account`, "Manage alerts")} · ${mailLink(unsub, "Stop this alert")}`,
  });
  return { subject, text, html, unsub, pitched: Boolean(pitchLine) };
}

let quota = "", usedToday: string | null = null; // Resend names what is used of the daily and monthly limit on every answer
async function send(to: string, mail: ReturnType<typeof render>) {
  const r = await fetch("https://api.resend.com/emails", {
    method: "POST",
    headers: { authorization: `Bearer ${RESEND}`, "content-type": "application/json" },
    body: JSON.stringify({
      from: FROM, to, subject: mail.subject, text: mail.text, html: mail.html,
      headers: { "List-Unsubscribe": `<${mail.unsub}>`, "List-Unsubscribe-Post": "List-Unsubscribe=One-Click" },
    }),
  });
  usedToday = r.headers.get("x-resend-daily-quota");
  quota = ["daily", "monthly"].map((k) => [k, r.headers.get(`x-resend-${k}-quota`)]).filter(([, v]) => v).map(([k, v]) => `${k} ${v}`).join(", ");
  if (!r.ok) throw new Error(`resend ${r.status} ${(await r.text()).slice(0, 200)}`);
}

/** --quota: one email to Resend's own test inbox, to read how much of the plan is used. */
async function quotaCheck() {
  const mail = { subject: "Quota check", text: "Quota check", html: "<p>Quota check</p>", unsub: SITE, pitched: false };
  await send("delivered@resend.dev", mail).catch((e) => console.error((e as Error).message));
  console.log(`emails used on the Resend plan: ${quota || "not reported"}`);
}

async function main() {
  if (process.argv.includes("--quota")) return quotaCheck();
  if (!URL_ || !KEY || !SECRET || !INGEST || !INGEST_SECRET)
    throw new Error("Need NEXT_PUBLIC_SUPABASE_URL, NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY, ALERTS_SECRET, INGEST_URL and INGEST_SECRET.");
  const instant = process.argv.includes("--instant");
  const due = pickDue(await rpc<Due[]>("alert_queue", { p_secret: SECRET }), instant);
  let sent = 0, empty = 0, failed = 0;
  for (const d of due) {
    if (instant && sent >= INSTANT_CAP) {
      console.log(`::warning::instant alerts reached the limit of ${INSTANT_CAP} emails a run; the rest wait for the next check`);
      break;
    }
    if (quotaReached(usedToday, instant)) {
      console.log(`::warning::${usedToday} emails used today: alerts stop here so sign-in emails have room; the rest go first tomorrow`);
      break;
    }
    const f = cleanFilters(d.params ?? {});
    delete f.page;
    f.sort = "new";
    // The employer's date only keeps old postings out (a newly added company brings years of them).
    f.posted = d.frequency === "weekly" ? "7" : "3";
    try {
      const res = await ingest<{ has_more: boolean; rows: Row[] }>("search_jobs", { ...searchArgs(f, { limit: 50 }), p_seen_after: d.last_sent_at });
      const fresh = newSince(res.rows, d.last_sent_at);
      if (!fresh.length) {
        empty++;
        if (!DRY) await rpc("alert_sent", { p_secret: SECRET, p_id: d.id }); // nothing new: wait for the next window
        continue;
      }
      delete f.posted;
      // Free accounts (member === false) see their free applies; the pass is pitched in the first email only.
      const free = d.member === false ? { pitch: d.pitched === false, email: d.email, userId: d.user_id } : null;
      const capped = res.has_more && fresh.length === res.rows.length; // the search stopped at 50: there are more
      const best = spread(bestFirst(fresh, f));
      const max = free ? FREE_JOBS : MAX_JOBS;
      const mail = render(d, f, best.slice(0, max), fresh.length > max || res.has_more, free, `${fresh.length}${capped ? "+" : ""}`, free ? [] : best.slice(max));
      if (DRY) console.log(`[dry] #${d.id} ${fresh.length} jobs${mail.pitched ? " + 7-day pass" : ""} → ${mail.subject}`);
      else {
        await send(d.email, mail);
        await rpc("alert_sent", { p_secret: SECRET, p_id: d.id });
        if (mail.pitched) await rpc("alert_pitched", { p_secret: SECRET, p_id: d.id }).catch((e) => console.error(`#${d.id} pitched: ${(e as Error).message}`));
      }
      sent++;
      await new Promise((r) => setTimeout(r, 600)); // Resend allows 2 requests a second
    } catch (e) {
      failed++;
      console.error(`#${d.id}: ${(e as Error).message.replace(/[^\s@"'<>]+@[^\s@"'<>]+/g, "<email>")}`); // logs are public (crawler repo)
      if (/quota_exceeded/.test((e as Error).message)) break; // every later one would fail too
    }
  }
  console.log(`${instant ? "instant " : ""}alerts: ${due.length} due, ${sent} ${DRY ? "would send" : "sent"}, ${empty} with nothing new, ${failed} failed${!RESEND ? " (no RESEND_API_KEY: dry run)" : ""}`);
  if (quota) console.log(`emails used on the Resend plan: ${quota}`);
  if (failed && failed === due.length) process.exit(1);
}

if (import.meta.url === `file://${process.argv[1]}`) main().catch((e) => { console.error(e); process.exit(1); });
