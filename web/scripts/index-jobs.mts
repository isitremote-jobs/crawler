// Tell Google about the newest job pages through its Indexing API, the one Google offers for pages with job posting
// data (https://developers.google.com/search/apis/indexing-api/v3/quickstart). 24 Dec 2026: Google crawled only 20 to
// 80 of our pages a day, so new jobs closed before Google ever read them.
//
//   node --experimental-strip-types scripts/index-jobs.mts [--limit 200] [--dry-run]
//
// The job addresses come from the site's own sitemap of newest jobs, so nothing here needs the database.
// GOOGLE_TOKEN is a short-lived access token (scope .../auth/indexing) for a service account that is an owner of the
// Search Console property. The daily limit is 200 addresses; sending one twice does no harm.
const SITE = process.env.SITE_URL || "https://isitremote.com";
const API = "https://indexing.googleapis.com/v3/urlNotifications:publish";
export const DAILY_LIMIT = 200;

/** The first `limit` job page addresses of a sitemap, in its own order (newest first), each once. */
export function jobUrls(xml: string, limit: number, site = SITE): string[] {
  const out: string[] = [];
  for (const m of xml.matchAll(/<loc>([^<]+)<\/loc>/g)) {
    const url = m[1].trim().replace(/&amp;/g, "&");
    if (!url.startsWith(`${site}/job/`) || out.includes(url)) continue;
    out.push(url);
    if (out.length >= limit) break;
  }
  return out;
}

/** --limit, kept between 1 and the daily limit. */
export function limitOf(argv: string[]): number {
  const i = argv.indexOf("--limit");
  const n = i >= 0 ? Math.floor(Number(argv[i + 1])) : DAILY_LIMIT;
  return Number.isFinite(n) && n >= 1 ? Math.min(n, DAILY_LIMIT) : DAILY_LIMIT;
}

/** The sitemap's text. The site answers 503 for a moment now and then (29 Dec, 1 Jan), which failed the whole day's run,
 *  so a server error or a dropped connection is tried again after each wait. Any other answer fails at once. */
export async function readSitemap(url: string, waits = [10_000, 30_000, 60_000], get: typeof fetch = fetch): Promise<string> {
  for (let i = 0; ; i++) {
    let why: string;
    try {
      const res = await get(url, { headers: { "user-agent": "isitremote-indexing" }, signal: AbortSignal.timeout(30_000) });
      if (res.ok) return await res.text();
      why = `sitemap answered ${res.status}`;
      if (res.status < 500 && res.status !== 429) i = waits.length;
    } catch (e) {
      why = `sitemap: ${(e as Error).message}`;
    }
    if (i >= waits.length) throw new Error(why);
    console.log(`${why}, trying again in ${waits[i] / 1000}s`);
    await new Promise((r) => setTimeout(r, waits[i]));
  }
}

async function main() {
  const dry = process.argv.includes("--dry-run");
  const limit = limitOf(process.argv);
  const urls = jobUrls(await readSitemap(`${SITE}/sitemap/jobs-1.xml`), limit);
  if (!urls.length) throw new Error("no job addresses in the sitemap");
  if (dry) {
    console.log(`[dry] would send ${urls.length} job pages, first ${urls[0]}`);
    return;
  }
  const token = process.env.GOOGLE_TOKEN;
  if (!token) throw new Error("GOOGLE_TOKEN is not set");
  let sent = 0;
  for (const url of urls) {
    const r = await fetch(API, {
      method: "POST",
      headers: { authorization: `Bearer ${token}`, "content-type": "application/json" },
      body: JSON.stringify({ url, type: "URL_UPDATED" }),
    });
    if (r.ok) {
      sent++;
      continue;
    }
    const why = ((await r.json().catch(() => null)) as { error?: { message?: string } } | null)?.error?.message ?? "";
    // 429 = today's quota is used up: what went out so far counts, the rest waits for tomorrow.
    if (r.status === 429 && sent > 0) {
      console.log(`quota reached after ${sent}`);
      break;
    }
    throw new Error(`Google answered ${r.status} after ${sent} sent: ${why}`);
  }
  console.log(`sent ${sent} of ${urls.length} job pages to Google`);
}

if (import.meta.url === `file://${process.argv[1]}`) main().catch((e) => { console.error(e); process.exit(1); });
