// Contact form digest: emails new contact-form messages to hello@isitremote.com once a day, then marks them forwarded.
//   node --experimental-strip-types scripts/contact.mts   (dry run without RESEND_API_KEY)
import { readFileSync } from "node:fs";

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
const TO = process.env.CONTACT_TO || "hello@isitremote.com";

type Msg = { id: number; email: string; message: string; created_at: string };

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

export function digest(msgs: Msg[]) {
  const subject = `${msgs.length} new contact message${msgs.length === 1 ? "" : "s"}`;
  const text = msgs.map((m) => `From: ${m.email}\nAt: ${m.created_at}\n\n${m.message}\n\n---`).join("\n\n");
  return { subject, text };
}

async function main() {
  if (!URL_ || !KEY || !SECRET) throw new Error("Need NEXT_PUBLIC_SUPABASE_URL, NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY and ALERTS_SECRET.");
  const msgs = await rpc<Msg[]>("contact_digest", { p_secret: SECRET });
  if (!msgs.length) return console.log("contact: nothing new");
  const mail = digest(msgs);
  if (!RESEND) return console.log(`contact: ${msgs.length} new (no RESEND_API_KEY: dry run, not marked)`);
  // Single sender, so reply-to only works for one message; each message shows the sender's address instead.
  const r = await fetch("https://api.resend.com/emails", {
    method: "POST",
    headers: { authorization: `Bearer ${RESEND}`, "content-type": "application/json" },
    body: JSON.stringify({ from: FROM, to: TO, subject: mail.subject, text: mail.text, ...(msgs.length === 1 ? { reply_to: msgs[0].email } : {}) }),
  });
  if (!r.ok) throw new Error(`resend ${r.status} ${(await r.text()).slice(0, 200)}`);
  await rpc("contact_forwarded", { p_secret: SECRET, p_ids: msgs.map((m) => m.id) });
  console.log(`contact: forwarded ${msgs.length}`);
}

if (import.meta.url === `file://${process.argv[1]}`) main().catch((e) => { console.error(e); process.exit(1); });
