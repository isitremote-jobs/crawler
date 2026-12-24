// Brand outreach email (roundup pitches, press, creators): sends each message in a JSON file from
// "IsItRemote team <hello@isitremote.com>" through Resend, never from a personal address (owner-hidden rule).
//   node --experimental-strip-types scripts/outreach.mts <file.json> [--dry-run] [--quiet]
// --quiet prints counts only, no addresses: use it in the public repo, whose logs anyone can read.
// File: [{ "to": "...", "subject": "...", "text": "..." }, ...]. Run by .github/workflows/outreach.yml (by hand).
// Env: RESEND_API_KEY (without it, a dry run).
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";

const RESEND = process.env.RESEND_API_KEY || "";
const FROM = "IsItRemote team <hello@isitremote.com>";
const file = process.argv[2];
const DRY = process.argv.includes("--dry-run") || !RESEND;
const QUIET = process.argv.includes("--quiet");

type Msg = { to: string; subject: string; text: string };

async function main() {
  if (!file) throw new Error("usage: outreach.mts <file.json> [--dry-run]");
  const msgs = JSON.parse(readFileSync(file, "utf8")) as Msg[];
  if (!Array.isArray(msgs) || msgs.length > 20) throw new Error("expect a list of at most 20 messages");
  // Check them all before the first one goes out.
  msgs.forEach((m, i) => {
    if (!/^[^\s@]+@[^\s@]+\.[a-z]{2,}$/i.test(m.to) || !m.subject || !m.text) throw new Error(`bad message ${i + 1}${QUIET ? "" : `: ${JSON.stringify(m).slice(0, 120)}`}`);
  });
  let sent = 0;
  for (const [i, m] of msgs.entries()) {
    const who = QUIET ? `message ${i + 1}` : m.to;
    if (DRY) {
      console.log(`[dry] ${who}${QUIET ? "" : `: ${m.subject}`} (${m.text.length} chars)`);
      continue;
    }
    const r = await fetch("https://api.resend.com/emails", {
      method: "POST",
      headers: { authorization: `Bearer ${RESEND}`, "content-type": "application/json", "idempotency-key": createHash("sha256").update(`${m.to}\n${m.subject}`).digest("hex") }, // a re-run within 24 h sends nothing twice
      body: JSON.stringify({ from: FROM, to: m.to, reply_to: "hello@isitremote.com", subject: m.subject, text: m.text }),
    });
    const body = await r.text();
    if (!r.ok) throw new Error(`resend ${r.status} for ${who}, ${sent} sent before it${QUIET ? "" : `: ${body.slice(0, 200)}`}`);
    sent++;
    console.log(`sent ${who}: ${JSON.parse(body).id}`);
    await new Promise((res) => setTimeout(res, 600)); // Resend allows 2 requests a second
  }
  console.log(`${sent} of ${msgs.length} sent`);
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
