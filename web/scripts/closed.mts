// "Closed on you" emails: when a job someone saved, applied to or is interviewing for disappears from the
// company's careers page, tell them once, with similar open jobs. Run after the daily crawl by .github/workflows/alerts.yml:
//   node --experimental-strip-types scripts/closed.mts [--dry-run]
// Env: same as scripts/alerts.mts (ALERTS_SECRET, INGEST_URL, INGEST_SECRET, RESEND_API_KEY; without the key it is a dry run).
// Since 18 Dec 2026: closed_watch (Supabase) lists tracked job ids, closed_jobs (D1, ingest/worker.js) says which
// closed in the last 3 days, closed_queue (Supabase) groups them by person.
import { readFileSync } from "node:fs";
import { jobPath } from "../lib/format.ts";
import { roleLabel } from "../lib/facts.ts";

const SITE = "https://isitremote.com";

type Job = { id: number; title: string; company: string; role: string | null; status: string; closed_at: string; workplace: number };
type Due = { user_id: string; email: string; token: string; jobs: Job[] };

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
  const t = await r.text();
  return (t ? JSON.parse(t) : null) as T;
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
  const body = await r.text(); // void functions reply with an empty body
  return (body ? JSON.parse(body) : null) as T;
}

const esc = (s: string) => s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);
const STATUS: Record<string, string> = { saved: "you saved", applied: "you applied to", interviewing: "you're interviewing for" };

export function renderClosed(due: Pick<Due, "user_id" | "token" | "jobs">) {
  const unsub = `${SITE}/api/alerts/unsubscribe?kind=closed&u=${due.user_id}&t=${due.token}`;
  const jobs = due.jobs.slice(0, 10);
  const roles = [...new Set(jobs.map((j) => j.role).filter((r): r is string => !!r && r !== "other"))].slice(0, 3);
  const similar = roles.map((r) => ({ label: `Open ${roleLabel(r)} jobs`, url: `${SITE}/jobs/${r}${jobs.some((j) => j.workplace === 3) ? "?wp=remote" : ""}` }));
  const subject =
    jobs.length === 1 ? `Closed: ${jobs[0].title} at ${jobs[0].company}`.slice(0, 120) : `${jobs.length} jobs you're tracking just closed`;
  const line = (j: Job) => ({ title: `${j.title} at ${j.company}`, sub: `The job ${STATUS[j.status] ?? "you saved"} is gone from ${j.company}'s careers page.`, url: `${SITE}${jobPath(j)}` });
  const items = jobs.map(line);
  const text = [
    jobs.length === 1 ? "A job you're tracking just closed:" : "Jobs you're tracking just closed:",
    "",
    ...items.flatMap((i) => [i.title, i.sub, i.url, ""]),
    similar.length ? "Similar jobs that are still open:" : "",
    ...similar.map((s) => `${s.label}: ${s.url}`),
    "",
    `Your tracker: ${SITE}/tracker`,
    `Stop these emails: ${unsub}`,
  ].join("\n");
  const html = `<!doctype html><html><body style="margin:0;background:#f6f1ea;font-family:-apple-system,Segoe UI,sans-serif;color:#1d1a16">
<div style="max-width:560px;margin:0 auto;padding:28px 20px">
<div style="font-size:13px;letter-spacing:.12em;text-transform:uppercase;color:#E8502A">Closed on you</div>
<h1 style="font-family:Georgia,serif;font-weight:500;font-size:24px;margin:6px 0 18px">${jobs.length === 1 ? "A job you're tracking just closed" : `${jobs.length} jobs you're tracking just closed`}</h1>
${items
  .map(
    (i) => `<div style="background:#fffdf9;border:1px solid #e6ddd0;border-radius:12px;padding:14px 16px;margin:0 0 10px">
<a href="${esc(i.url)}" style="color:#1d1a16;font-weight:600;text-decoration:none;font-size:16px">${esc(i.title)}</a>
<div style="color:#6b6359;font-size:14px;margin-top:4px">${esc(i.sub)}</div></div>`,
  )
  .join("\n")}
${similar.length ? `<p style="margin:18px 0 6px">Similar jobs that are still open:</p>${similar.map((s) => `<a href="${esc(s.url)}" style="color:#E8502A;display:block;margin:4px 0">${esc(s.label)}</a>`).join("")}` : ""}
<p style="color:#8a8177;font-size:12px;margin-top:24px">You get this because these jobs are in your IsItRemote tracker.
<a href="${SITE}/tracker" style="color:#8a8177">Your tracker</a> · <a href="${esc(unsub)}" style="color:#8a8177">Stop these emails</a></p>
</div></body></html>`;
  return { subject, text, html, unsub };
}

async function main() {
  if (!URL_ || !KEY || !SECRET || !INGEST || !INGEST_SECRET)
    throw new Error("Need NEXT_PUBLIC_SUPABASE_URL, NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY, ALERTS_SECRET, INGEST_URL and INGEST_SECRET.");
  const watched = (await rpc<number[]>("closed_watch", { p_secret: SECRET })) ?? [];
  const closed: Job[] = [];
  for (let i = 0; i < watched.length; i += 1000) closed.push(...(await ingest<Job[]>("closed_jobs", { p_ids: watched.slice(i, i + 1000), p_days: 3 })));
  const due = closed.length ? ((await rpc<Due[]>("closed_queue", { p_secret: SECRET, p_closed: closed })) ?? []) : [];
  console.log(`closed: ${watched.length} tracked jobs, ${closed.length} closed in the last 3 days`);
  let sent = 0, failed = 0;
  for (const d of due) {
    const mail = renderClosed(d);
    try {
      if (DRY) console.log(`[dry] ${d.jobs.length} closed → ${mail.subject}`);
      else {
        const r = await fetch("https://api.resend.com/emails", {
          method: "POST",
          headers: { authorization: `Bearer ${RESEND}`, "content-type": "application/json" },
          body: JSON.stringify({
            from: FROM, to: d.email, subject: mail.subject, text: mail.text, html: mail.html,
            headers: { "List-Unsubscribe": `<${mail.unsub}>`, "List-Unsubscribe-Post": "List-Unsubscribe=One-Click" },
          }),
        });
        if (!r.ok) throw new Error(`resend ${r.status} ${(await r.text()).slice(0, 200)}`);
        await rpc("closed_sent", { p_secret: SECRET, p_user: d.user_id, p_jobs: d.jobs.map((j) => j.id) });
        await new Promise((res) => setTimeout(res, 600));
      }
      sent++;
    } catch (e) {
      failed++;
      console.error(`closed email failed: ${(e as Error).message.replace(/[^\s@"'<>]+@[^\s@"'<>]+/g, "<email>")}`); // logs are public (crawler repo)
    }
  }
  console.log(`closed: ${due.length} people, ${sent} ${DRY ? "would send" : "sent"}, ${failed} failed${!RESEND ? " (no RESEND_API_KEY: dry run)" : ""}`);
  if (failed && failed === due.length) process.exit(1);
}

if (import.meta.url === `file://${process.argv[1]}`) main().catch((e) => { console.error(e); process.exit(1); });
