// Unfinished checkout follow-up (23 Dec 2026): a signed-in person who opened checkout and didn't pay gets one short,
// plain email 1 to 72 hours later, at most once a month, never once they are a member. Run daily by
// .github/workflows/alerts.yml:
//   node --experimental-strip-types scripts/checkout-nudge.mts [--dry-run]
// Env: ALERTS_SECRET and RESEND_API_KEY (without the key it is a dry run). Rows: public.checkout_starts, recorded by
// components/BuyButton.tsx, and public.checkout_email_starts for people not signed in who filled the optional email box
// (components/CheckoutEmail.tsx). Without either there is no address: Dodo sends none for an unpaid session.
import { readFileSync } from "node:fs";
import { PRICES, TRIAL_ON, type Plan } from "../lib/billing.ts";
import type { Tier } from "../lib/tiers.ts";

const SITE = "https://isitremote.com";

type Due = { user_id: string | null; email: string; token: string; plan: Plan; tier: Tier | null; started_at: string };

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

const NAMES: Record<string, string> = {
  pro_week: "7-day pass",
  pro_weekly: "weekly membership",
  pro_trial: "7-day trial",
  pro_monthly: "monthly membership",
  pro_quarterly: "3-month membership",
  pro_pass: "pass",
  pro_yearly: "yearly membership",
};
const esc = (s: string) => s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);

export function renderNudge(d: Pick<Due, "user_id" | "token" | "plan" | "tier">) {
  // Rows without an account (the optional email box) unsubscribe by their row token alone.
  const unsub = `${SITE}/api/alerts/unsubscribe?kind=checkout${d.user_id ? `&u=${d.user_id}` : ""}&t=${d.token}`;
  const why = d.user_id ? "you started a checkout on isitremote.com while signed in" : "you gave this email at checkout on isitremote.com";
  // A trial opened before it was switched off can't be bought any more, so that email names no plan and no price.
  const gone = d.plan === "pro_trial" && !TRIAL_ON;
  const name = gone ? "membership" : (NAMES[d.plan] ?? "membership");
  const listed = PRICES[d.tier ?? "usd"]?.[d.plan] ?? PRICES.usd[d.plan];
  const price = d.plan === "pro_trial" ? `${listed} for 7 days, then ${PRICES[d.tier ?? "usd"].pro_monthly} a month` : listed;
  // Opened on another device, the page still shows the price this email names (lib/priceTest.ts).
  const link = `${SITE}/unlock?utm_source=checkout-email${d.tier === "us29" ? "&pg=29x" : !d.tier || d.tier === "usd" ? "&pg=15x" : ""}`;
  const subject = `Your IsItRemote checkout didn't go through`;
  const lines = [
    `You opened checkout for the ${name}${gone ? "" : ` (${price})`} but it wasn't finished.`,
    `If something got in the way (the card, the price, the currency, a payment method you'd rather use), just reply and tell us. We read every reply.`,
    `If you still want it, you can pick up where you left off here:`,
  ];
  const text = [...lines.slice(0, 2), "", lines[2], link, "", "Your free apply keys still refill every day either way.", "", `Stop these emails: ${unsub}`].join("\n");
  const html = `<!doctype html><html><body style="margin:0;background:#f6f1ea;font-family:-apple-system,Segoe UI,sans-serif;color:#1d1a16">
<div style="max-width:520px;margin:0 auto;padding:28px 20px;font-size:15px;line-height:1.55">
<p style="margin:0 0 14px">${esc(lines[0])}</p>
<p style="margin:0 0 14px">${esc(lines[1])}</p>
<p style="margin:0 0 18px">${esc(lines[2])}</p>
<p style="margin:0 0 22px"><a href="${esc(link)}" style="background:#E8502A;color:#fff;text-decoration:none;padding:11px 18px;border-radius:10px;display:inline-block;font-weight:600">Finish checkout</a></p>
<p style="margin:0 0 14px;color:#6b6359">Your free apply keys still refill every day either way.</p>
<p style="color:#8a8177;font-size:12px;margin-top:24px">You get this once because ${why}.
<a href="${esc(unsub)}" style="color:#8a8177">Stop these emails</a></p>
</div></body></html>`;
  return { subject, text, html, unsub };
}

async function main() {
  if (!URL_ || !KEY || !SECRET) throw new Error("Need NEXT_PUBLIC_SUPABASE_URL, NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY and ALERTS_SECRET.");
  const due = (await rpc<Due[]>("checkout_nudge_queue", { p_secret: SECRET })) ?? [];
  let sent = 0, failed = 0;
  for (const d of due) {
    const mail = renderNudge(d);
    try {
      if (DRY) console.log(`[dry] ${d.plan} → ${mail.subject}`);
      else {
        const r = await fetch("https://api.resend.com/emails", {
          method: "POST",
          headers: { authorization: `Bearer ${RESEND}`, "content-type": "application/json" },
          body: JSON.stringify({
            from: FROM, to: d.email, reply_to: "hello@isitremote.com", subject: mail.subject, text: mail.text, html: mail.html,
            headers: { "List-Unsubscribe": `<${mail.unsub}>`, "List-Unsubscribe-Post": "List-Unsubscribe=One-Click" },
          }),
        });
        if (!r.ok) throw new Error(`resend ${r.status} ${(await r.text()).slice(0, 200)}`);
        if (d.user_id) await rpc("checkout_nudge_sent", { p_secret: SECRET, p_user: d.user_id });
        else await rpc("checkout_nudge_sent_email", { p_secret: SECRET, p_email: d.email });
        await new Promise((res) => setTimeout(res, 600));
      }
      sent++;
    } catch (e) {
      failed++;
      console.error(`checkout email failed: ${(e as Error).message.replace(/[^\s@"'<>]+@[^\s@"'<>]+/g, "<email>")}`); // logs are public (crawler repo)
    }
  }
  console.log(`checkout: ${due.length} unfinished, ${sent} ${DRY ? "would send" : "sent"}, ${failed} failed${!RESEND ? " (no RESEND_API_KEY: dry run)" : ""}`);
  if (failed && failed === due.length) process.exit(1);
}

if (import.meta.url === `file://${process.argv[1]}`) main().catch((e) => { console.error(e); process.exit(1); });
