// Trial reminder (24 Dec 2026): everyone on the $1 trial gets one plain email about 3 days before it becomes the monthly plan,
// with the date, the price and how to stop it. Not marketing, so no unsubscribe: it is about a payment they are due to make.
// Dodo sends its own notice about 2 days before. Run daily by .github/workflows/alerts.yml:
//   node --experimental-strip-types scripts/trial-reminder.mts [--dry-run]
// Env: ALERTS_SECRET and RESEND_API_KEY (without the key it is a dry run). Rows: public.trial_reminder_queue.
import { readFileSync } from "node:fs";
import { BILLING_PORTAL } from "../lib/billing.ts";

type Due = { subscription_id: string; email: string; renews_at: string; cents: number; currency: string; half: boolean };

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
const FROM = process.env.CHECKOUT_FROM || "IsItRemote <hello@isitremote.com>";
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

const esc = (s: string) => s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);
const money = (cents: number, currency: string) =>
  new Intl.NumberFormat("en-US", { style: "currency", currency, minimumFractionDigits: cents % 100 ? 2 : 0, maximumFractionDigits: cents % 100 ? 2 : 0 }).format(cents / 100);

export function renderReminder(d: Pick<Due, "email" | "renews_at" | "cents" | "currency" | "half">) {
  const date = new Date(d.renews_at).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
  const full = money(d.cents, d.currency);
  const now = d.half ? money(Math.round(d.cents / 2), d.currency) : full;
  const subject = `Your IsItRemote trial becomes ${now} a month on ${date}`;
  const lines = [
    `Your 7-day trial ends on ${date}. On that day your card is charged ${now}${d.half ? ` for the first month, then ${full} a month` : ", and the same each month"} until you cancel. Tax is added where it applies.`,
    `If you want to keep it, there is nothing to do.`,
    `If you don't, cancel before ${date} and you pay nothing more. Sign in to billing with this email address (${d.email}):`,
  ];
  const last = "Trouble cancelling? Reply to this email and we'll do it for you.";
  const text = [lines[0], "", lines[1], "", lines[2], BILLING_PORTAL, "", last].join("\n");
  const p = (s: string) => `<p style="margin:0 0 14px">${esc(s)}</p>`;
  const html = `<!doctype html><html><body style="margin:0;background:#f6f1ea;font-family:-apple-system,Segoe UI,sans-serif;color:#1d1a16">
<div style="max-width:520px;margin:0 auto;padding:28px 20px;font-size:15px;line-height:1.55">
${lines.map(p).join("\n")}
<p style="margin:0 0 22px"><a href="${esc(BILLING_PORTAL)}" style="background:#1d1a16;color:#fff;text-decoration:none;padding:11px 18px;border-radius:10px;display:inline-block;font-weight:600">Manage or cancel</a></p>
${p(last)}
<p style="color:#8a8177;font-size:12px;margin-top:24px">You get this once because you started a trial on isitremote.com.</p>
</div></body></html>`;
  return { subject, text, html };
}

async function main() {
  if (!URL_ || !KEY || !SECRET) throw new Error("Need NEXT_PUBLIC_SUPABASE_URL, NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY and ALERTS_SECRET.");
  const due = (await rpc<Due[]>("trial_reminder_queue", { p_secret: SECRET })) ?? [];
  let sent = 0, failed = 0;
  for (const d of due) {
    const mail = renderReminder(d);
    try {
      if (DRY) console.log("[dry] trial reminder");
      else {
        const r = await fetch("https://api.resend.com/emails", {
          method: "POST",
          // Same key for the same trial: if the row below fails to save, the next run can't send it twice within a day.
          headers: { authorization: `Bearer ${RESEND}`, "content-type": "application/json", "idempotency-key": `trial-${d.subscription_id}` },
          body: JSON.stringify({ from: FROM, to: d.email, reply_to: "hello@isitremote.com", subject: mail.subject, text: mail.text, html: mail.html }),
        });
        if (!r.ok) throw new Error(`resend ${r.status} ${(await r.text()).slice(0, 200)}`);
        await rpc("trial_reminder_sent", { p_secret: SECRET, p_subscription: d.subscription_id, p_renews: d.renews_at });
        await new Promise((res) => setTimeout(res, 600));
      }
      sent++;
    } catch (e) {
      failed++;
      console.error(`trial reminder failed: ${(e as Error).message.replace(/[^\s@"'<>]+@[^\s@"'<>]+/g, "<email>")}`); // logs are public (crawler repo)
    }
  }
  console.log(`trial reminders: ${due.length} due, ${sent} ${DRY ? "would send" : "sent"}, ${failed} failed${!RESEND ? " (no RESEND_API_KEY: dry run)" : ""}`);
  if (failed) process.exit(1);
}

if (import.meta.url === `file://${process.argv[1]}`) main().catch((e) => { console.error(e); process.exit(1); });
