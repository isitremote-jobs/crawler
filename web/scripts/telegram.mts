// Per-country Telegram channels ("Jobs in India"): after the daily crawl, post the newest jobs someone in each country
// can take: remote jobs open to it plus hybrid and on-site jobs located in it (p_near, since 21 Dec 2026).
//   node --experimental-strip-types scripts/telegram.mts [--dry-run]
// Env: TELEGRAM_BOT_TOKEN (a bot that is admin of each channel), TELEGRAM_CHANNELS (JSON: {"IN":"@isitremote_india", ...}),
// INGEST_URL + INGEST_SECRET (jobs from Cloudflare D1 via ingest/worker.js, since 18 Dec 2026), else
// NEXT_PUBLIC_SUPABASE_URL / NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY (from .env.production). Without the token or
// channels it prints what it would post. Posts at most PER_RUN jobs per channel, each as one short message.
import { readFileSync } from "node:fs";
import { countryShort, eligibilityText } from "../lib/facts.ts";
import { jobPath, salaryText } from "../lib/format.ts";
import { searchArgs } from "../lib/searchArgs.ts";

const SITE = "https://isitremote.com";
const PER_RUN = 8;
const INSTAGRAM_LINE = "one checked job a day on instagram, with the apply link: https://www.instagram.com/isitremote/";

type Row = {
  id: number; title: string; company: string; workplace: number; worldwide: boolean; allowed: string[] | null; posted: string; ats: string | null;
  location?: string | null;
  salary_min: number | null; salary_max: number | null; salary_cur: string | null; salary_period: string | null;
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

const esc = (s: string) => s.replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[c]!);

/** "Remote · open to India", or for an office job "Hybrid · Bengaluru" (first part of its location). */
export function placeText(j: Row, cc: string): string {
  if (j.workplace === 3) return eligibilityText(j, cc);
  const where = (j.location ?? "").split(/[;|/]/)[0].replace(/(,\s*)+,/g, ",").replace(/^[\s,-]+|[\s,-]+$/g, "").slice(0, 60);
  return `${eligibilityText(j, cc)}${where ? ` · ${where}` : ` · ${countryShort(cc)}`}`;
}

export function message(j: Row, cc: string): string {
  const pay = salaryText(j);
  return [
    `<b>${esc(j.title)}</b>`,
    `${esc(j.company)} · ${esc(placeText(j, cc))}${pay ? ` · ${esc(pay)}` : ""}`,
    `${SITE}${jobPath(j)}?utm_source=telegram&utm_medium=channel&utm_campaign=${cc.toLowerCase()}`,
  ].join("\n");
}

async function main() {
  const url = env("NEXT_PUBLIC_SUPABASE_URL");
  const key = env("NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY");
  const token = process.env.TELEGRAM_BOT_TOKEN || "";
  let channels: Record<string, string> = {};
  try {
    channels = JSON.parse(process.env.TELEGRAM_CHANNELS || "{}");
  } catch {
    throw new Error("TELEGRAM_CHANNELS must be JSON like {\"IN\":\"@channel\"}");
  }
  const dry = process.argv.includes("--dry-run") || !token || !Object.keys(channels).length;
  if (dry && !Object.keys(channels).length) channels = { IN: "(dry run)" };
  for (const [cc, chat] of Object.entries(channels)) {
    if (!/^[A-Z]{2}$/.test(cc)) continue;
    const ingest = process.env.INGEST_URL;
    const r = ingest
      ? await fetch(`${ingest.replace(/\/$/, "")}/rpc/latest_open_to`, {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ p_secret: process.env.INGEST_SECRET || "", p_country: cc, p_near: true, p_hours: 24, p_limit: 40 }),
        })
      : await fetch(`${url}/rest/v1/rpc/search_jobs`, {
          method: "POST",
          headers: { apikey: key, authorization: `Bearer ${key}`, "content-type": "application/json" },
          body: JSON.stringify(searchArgs({ near: cc, posted: "1", sort: "new" }, { limit: 40 })),
        });
    if (!r.ok) throw new Error(`${cc}: jobs ${r.status} ${(await r.text()).slice(0, 200)}`);
    const rows = ((await r.json()) as { rows: Row[] }).rows ?? [];
    // Company boards first (aggregator reposts are credited on our page but skipped here), one job per company.
    const seen = new Set<string>();
    const pick = rows.filter((j) => j.ats !== "remoteok" && j.ats !== "himalayas" && !seen.has(j.company.trim().toLowerCase()) && seen.add(j.company.trim().toLowerCase())).slice(0, PER_RUN);
    for (const j of pick) {
      const text = message(j, cc);
      if (dry) {
        console.log(`[dry] ${cc} ${chat}\n${text}\n`);
        continue;
      }
      const res = await fetch(`https://api.telegram.org/bot${token}/sendMessage`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ chat_id: chat, text, parse_mode: "HTML", link_preview_options: { is_disabled: true } }),
      });
      if (!res.ok) console.error(`${cc}: telegram ${res.status} ${(await res.text()).slice(0, 160)}`);
      await new Promise((ok) => setTimeout(ok, 3500)); // channels allow ~20 messages a minute
    }
    // One closing line a run, pointing at the Instagram page (one checked job a day as a reel).
    if (pick.length) {
      if (dry) console.log(`[dry] ${cc} ${chat}\n${INSTAGRAM_LINE}\n`);
      else {
        const res = await fetch(`https://api.telegram.org/bot${token}/sendMessage`, {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ chat_id: chat, text: INSTAGRAM_LINE, link_preview_options: { is_disabled: true } }),
        });
        if (!res.ok) console.error(`${cc}: telegram ${res.status} ${(await res.text()).slice(0, 160)}`);
      }
    }
    console.log(`${cc} (${countryShort(cc)}): ${pick.length} ${dry ? "would post" : "posted"}`);
  }
}

if (import.meta.url === `file://${process.argv[1]}`) main().catch((e) => { console.error(e); process.exit(1); });
