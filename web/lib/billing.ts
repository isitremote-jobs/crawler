// IsItRemote Pro and featured jobs, sold through Dodo Payments (merchant of record).
// NEXT_PUBLIC_DODO_MODE: "soon" = no checkout yet (waitlist), "test" = Dodo test checkout, "live" = real.
// Product IDs are public (they appear in the checkout URL).

import { sees29, testRuns } from "./priceTest.ts";
import { tierOf, type Tier } from "./tiers.ts";

export type { Tier };
export type Plan = "pro_week" | "pro_weekly" | "pro_trial" | "pro_monthly" | "pro_quarterly" | "pro_pass" | "pro_yearly" | "featured" | "sponsor" | "home_week" | "home_month" | "shortlist";

const MODE = (process.env.NEXT_PUBLIC_DODO_MODE || "soon") as "soon" | "test" | "live";

// One Dodo product per plan and price tier (lib/tiers.ts). NEXT_PUBLIC_ names are spelled out so Next inlines them.
const PRODUCTS: Record<Plan, Record<Tier, string>> = {
  // 18 Dec: a small first purchase, one-time, 7 days of access (database: private.settings 'week_products').
  pro_week: {
    usd: process.env.NEXT_PUBLIC_DODO_PRO_WEEK || "",
    inr: process.env.NEXT_PUBLIC_DODO_PRO_WEEK_INR || "",
    t2: process.env.NEXT_PUBLIC_DODO_PRO_WEEK_T2 || "",
    t3: process.env.NEXT_PUBLIC_DODO_PRO_WEEK_T3 || "",
    us29: "",
  },
  // 24 Dec: the monthly membership with a first week for $1 (a Dodo paid trial: 7 days, then the monthly price until
  // cancelled). Tier 1 only; the other tiers keep their one-time 7-day pass.
  pro_trial: { usd: process.env.NEXT_PUBLIC_DODO_PRO_TRIAL || "", inr: "", t2: "", t3: "", us29: process.env.NEXT_PUBLIC_DODO_PRO_TRIAL_US29 || "" },
  // 27 Dec: a membership billed $5 every week ($9 until 29 Dec), for people who expect a job within weeks. Tier 1
  // only, both price-test groups; never a fallback for cheaper countries, where $5 a week is more than their month.
  pro_weekly: { usd: process.env.NEXT_PUBLIC_DODO_PRO_WEEKLY || "", inr: "", t2: "", t3: "", us29: process.env.NEXT_PUBLIC_DODO_PRO_WEEKLY || "" },
  pro_monthly: {
    usd: process.env.NEXT_PUBLIC_DODO_PRO_MONTHLY || "",
    inr: process.env.NEXT_PUBLIC_DODO_PRO_MONTHLY_INR || "",
    t2: process.env.NEXT_PUBLIC_DODO_PRO_MONTHLY_T2 || "",
    t3: process.env.NEXT_PUBLIC_DODO_PRO_MONTHLY_T3 || "",
    us29: process.env.NEXT_PUBLIC_DODO_PRO_MONTHLY_US29 || "",
  },
  pro_quarterly: {
    usd: process.env.NEXT_PUBLIC_DODO_PRO_QUARTERLY || "",
    inr: process.env.NEXT_PUBLIC_DODO_PRO_QUARTERLY_INR || "",
    t2: process.env.NEXT_PUBLIC_DODO_PRO_QUARTERLY_T2 || "",
    t3: process.env.NEXT_PUBLIC_DODO_PRO_QUARTERLY_T3 || "",
    us29: "",
  },
  // No longer sold (replaced by quarterly on 14 Dec 2026); kept so payments for it are still recognised.
  // The 3-month pass is a one-time payment; its IDs are also listed in the database (private.settings 'pass_products').
  pro_pass: { usd: process.env.NEXT_PUBLIC_DODO_PRO_PASS || "", inr: process.env.NEXT_PUBLIC_DODO_PRO_PASS_INR || "", t2: "", t3: "", us29: "" },
  pro_yearly: {
    usd: process.env.NEXT_PUBLIC_DODO_PRO_YEARLY || "",
    inr: process.env.NEXT_PUBLIC_DODO_PRO_YEARLY_INR || "",
    t2: process.env.NEXT_PUBLIC_DODO_PRO_YEARLY_T2 || "",
    t3: process.env.NEXT_PUBLIC_DODO_PRO_YEARLY_T3 || "",
    us29: "",
  },
  featured: { usd: process.env.NEXT_PUBLIC_DODO_FEATURED || "", inr: "", t2: "", t3: "", us29: "" },
  // 20 Dec: a sponsor slot for a product (lib/sponsors.ts), one-time, 30 days. Filled by hand after payment.
  sponsor: { usd: process.env.NEXT_PUBLIC_DODO_SPONSOR || "", inr: "", t2: "", t3: "", us29: "" },
  // 27 Dec: the "Your app here" box at the top of the home page (lib/sponsors.ts, spot "home"), one-time, 7 or 30 days.
  home_week: { usd: process.env.NEXT_PUBLIC_DODO_HOME_WEEK || "", inr: "", t2: "", t3: "", us29: "" },
  home_month: { usd: process.env.NEXT_PUBLIC_DODO_HOME_MONTH || "", inr: "", t2: "", t3: "", us29: "" },
  // 26 Dec: a list of 20 jobs made for one person (/shortlist), one-time. Off until the product id is set.
  shortlist: { usd: process.env.NEXT_PUBLIC_DODO_SHORTLIST || "", inr: "", t2: "", t3: "", us29: "" },
};

// List prices per tier (lib/tiers.ts). Tier 1 keeps the full price. In every tier quarterly is about two months
// and yearly about five months of that tier's monthly, as in Tier 1. Employer products (featured, sponsor) are USD only.
export const PRICES: Record<Tier, Record<Plan, string>> = {
  usd: { pro_week: "$3", pro_weekly: "$5", pro_trial: "$1", pro_monthly: "$15", pro_quarterly: "$29", pro_pass: "$29", pro_yearly: "$79", featured: "$49", sponsor: "$29", home_week: "$29", home_month: "$89", shortlist: "$49" },
  inr: { pro_week: "₹99", pro_weekly: "$5", pro_trial: "$1", pro_monthly: "₹399", pro_quarterly: "₹799", pro_pass: "₹799", pro_yearly: "₹1,999", featured: "$49", sponsor: "$29", home_week: "$29", home_month: "$89", shortlist: "$49" },
  t2: { pro_week: "$2", pro_weekly: "$5", pro_trial: "$1", pro_monthly: "$8", pro_quarterly: "$16", pro_pass: "$29", pro_yearly: "$42", featured: "$49", sponsor: "$29", home_week: "$29", home_month: "$89", shortlist: "$49" },
  t3: { pro_week: "$1.50", pro_weekly: "$5", pro_trial: "$1", pro_monthly: "$5", pro_quarterly: "$10", pro_pass: "$29", pro_yearly: "$25", featured: "$49", sponsor: "$29", home_week: "$29", home_month: "$89", shortlist: "$49" },
  // The price test. Yearly stays $79 for both groups, so only the monthly price differs; the 3-month plan is left out
  // (hasPlan), because it costs $29, the same as one month here.
  us29: { pro_week: "$3", pro_weekly: "$5", pro_trial: "$1", pro_monthly: "$29", pro_quarterly: "$29", pro_pass: "$29", pro_yearly: "$79", featured: "$49", sponsor: "$29", home_week: "$29", home_month: "$89", shortlist: "$49" },
};

/** Products for businesses (featured jobs, sponsor spots): USD only, straight to Dodo, never a membership. */
export const isEmployerPlan = (plan: Plan) => plan === "featured" || plan === "sponsor" || plan === "home_week" || plan === "home_month";

/** True while half of new US visitors are shown $29 a month (lib/priceTest.ts). */
export const PRICE_TEST = MODE !== "soon" && testRuns({
  monthly: process.env.NEXT_PUBLIC_DODO_PRO_MONTHLY_US29,
  trial: process.env.NEXT_PUBLIC_DODO_PRO_TRIAL_US29,
  trial15: process.env.NEXT_PUBLIC_DODO_PRO_TRIAL,
  off: process.env.NEXT_PUBLIC_DODO_PRICE_TEST,
});

/** 27 Dec 2026: the $1 trial's on/off switch. Off, nothing on the site or in emails offers it and its checkout link leads to
 *  /pricing; people first see the $5 week instead. To sell it again set NEXT_PUBLIC_DODO_TRIAL=on and deploy. The product
 *  IDs stay either way, so a trial already bought keeps being recognised. */
export const TRIAL_ON = process.env.NEXT_PUBLIC_DODO_TRIAL === "on";

/** The tier a visitor from `country` is sold: their own once its products exist in Dodo, Tier 1 until then. With their
 *  cookies, also the price test's group; on a page use lib/visitorTier.ts. */
export function tierFor(country: string | null | undefined, cookies?: string | null): Tier {
  const t = tierOf(country);
  if (t === "usd" && PRICE_TEST && sees29(cookies)) return "us29";
  return t === "usd" || PRODUCTS.pro_monthly[t] ? t : "usd";
}

/** The product sold for a plan in a tier: the tier's own, else Tier 1's. */
export function productFor(plan: Plan, tier: Tier): string {
  if (plan === "pro_trial" && !TRIAL_ON) return "";
  // The trial renews at the Tier 1 monthly price, so it is never a fallback for a cheaper country.
  if (plan === "pro_trial" || plan === "pro_weekly") return PRODUCTS[plan][tier];
  if (tier === "us29" && (plan === "pro_monthly" || plan === "pro_quarterly")) return PRODUCTS[plan].us29;
  return PRODUCTS[plan][tier] || PRODUCTS[plan].usd;
}

/** What each plan costs in a tier: always the price of the product its checkout link sells. */
export function pricesFor(tier: Tier): Record<Plan, string> {
  const out = {} as Record<Plan, string>;
  for (const k of Object.keys(PRODUCTS) as Plan[]) out[k] = PRODUCTS[k][tier] ? PRICES[tier][k] : PRICES.usd[k];
  return out;
}

/** True when this plan has a product to sell in this tier (its own or Tier 1's). */
export function hasPlan(plan: Plan, tier: Tier = "usd"): boolean {
  return Boolean(productFor(plan, tier));
}

export type StarterPlan = "pro_trial" | "pro_weekly" | "pro_week";

/** The plan shown first in a tier: the $1 trial while it is switched on, else the $5 week (Tier 1), else the one-time
 *  7-day pass (every other tier), else none. */
export function starterPlan(tier: Tier): StarterPlan | null {
  return (["pro_trial", "pro_weekly", "pro_week"] as const).find((p) => hasPlan(p, tier)) ?? null;
}

/** What a starter plan costs and when it charges again, for the line next to every button that sells it. */
export function starterTerms(plan: StarterPlan, tier: Tier): string {
  const p = pricesFor(tier);
  if (plan === "pro_weekly") return `${p.pro_weekly} a week until you cancel. Tax is added where it applies.`;
  return plan === "pro_trial"
    ? `${p.pro_trial} today for 7 days, then ${p.pro_monthly} a month until you cancel. Cancel in the first 7 days and you pay nothing more. Tax is added where it applies.`
    : `${p.pro_week} for 7 days, paid once, no renewal.`;
}

/** A starter plan's button text. "Try" only for the trial: the $5 week renews, so it says "a week". */
export function starterLabel(plan: StarterPlan, tier: Tier): string {
  const price = pricesFor(tier)[plan];
  return plan === "pro_trial" ? `Try 7 days for ${price}` : plan === "pro_weekly" ? `All apply links ${price}/week` : `Get 7 days for ${price}`;
}

/** Which plan a Dodo product ID belongs to (for showing a member their plan). */
export function planOf(productId?: string | null): Plan | null {
  if (!productId) return null;
  return (Object.keys(PRODUCTS) as Plan[]).find((k) => Object.values(PRODUCTS[k]).includes(productId)) ?? null;
}

/** The price tier a member's product belongs to, so offers to them quote their own prices. */
export function tierOfProduct(productId?: string | null): Tier {
  if (productId) for (const k of Object.keys(PRODUCTS) as Plan[]) for (const t of Object.keys(PRODUCTS[k]) as Tier[]) if (PRODUCTS[k][t] === productId) return t;
  return "usd";
}

/** Dodo's customer portal for the business that sells IsItRemote: members manage or cancel there. */
export const BILLING_PORTAL = MODE === "test" ? "https://test.customer.dodopayments.com/login/bus_0NqRo0FTk5riRiC29UEA6" : "https://customer.dodopayments.com/login/bus_0NqRo0FTk5riRiC29UEA6";

/** Every IsItRemote product ID in use (public). */
export function ourProductIds(): string[] {
  return Object.values(PRODUCTS).flatMap((p) => Object.values(p)).filter(Boolean);
}

/**
 * Webhooks go to every endpoint of the Dodo business (IsItRemote is a brand under Seekframe), so keep
 * only events about our products: subscription.* carry data.product_id, one-time payments list
 * data.product_cart. Subscription payments (each $1 trial, first month and renewal) carry neither, only the brand:
 * without them the sale tracking never sees a subscription sale (24 Dec).
 */
const BRAND_ID = "brnd_0Nu0jbzolaxRMtAQylZsY"; // IsItRemote in Dodo, public
export function isOurEvent(event: unknown, ids: string[] = ourProductIds()): boolean {
  const data = (event as { data?: { product_id?: unknown; product_cart?: unknown; brand_id?: unknown; subscription_id?: unknown } } | null)?.data;
  if (!data || ids.length === 0) return false;
  if (typeof data.product_id === "string" && ids.includes(data.product_id)) return true;
  if (Array.isArray(data.product_cart) && data.product_cart.length > 0)
    return data.product_cart.some((item) => ids.includes((item as { product_id?: string })?.product_id ?? ""));
  return data.product_id == null && typeof data.subscription_id === "string" && data.brand_id === BRAND_ID;
}

/** A refund names only its payment, no product or brand, so the site can't tell whose it is. The database can
 *  (billing_event): it keeps a refund only when the payment is one of ours. */
export function isRefundEvent(event: unknown): boolean {
  const e = event as { type?: unknown; data?: { payment_id?: unknown } } | null;
  return typeof e?.type === "string" && e.type.startsWith("refund.") && typeof e.data?.payment_id === "string";
}

/** The event as we store it. Dodo sends "product_cart": null with subscription payments, and the database function reads
 *  the cart as a list, so a null would fail there (and Dodo would retry for days). No cart at all is fine. */
export function eventToStore(event: unknown): unknown {
  const e = event as { data?: Record<string, unknown> } | null;
  if (!e?.data || e.data.product_cart !== null) return event;
  const data = { ...e.data };
  delete data.product_cart;
  return { ...e, data };
}

/**
 * Founding price: a Dodo discount code capped at 100 uses (the cap lives in Dodo). Shown while
 * NEXT_PUBLIC_FOUNDING_CODE is set; clear it once Dodo shows 100 / 100 used.
 */
export const FOUNDING = {
  code: process.env.NEXT_PUBLIC_FOUNDING_CODE || "",
  off: 40,
  spots: 100,
};

/** A price spread over some months, for "about $6.60 a month": "$79", 12 → "$6.60"; rupees round to whole. */
export function monthlyEquivalent(price: string, months: number): string {
  const sym = price.replace(/[0-9.,]+$/, "");
  const n = Number(price.replace(/[^0-9.]/g, "")) / months;
  return `${sym}${sym === "₹" ? Math.round(n) : n.toFixed(2)}`;
}

export function billingMode() {
  return MODE;
}

/** Dodo hosted checkout URL, or null while the store isn't open. */
export function checkoutUrl(
  plan: Plan,
  opts: { origin: string; tier?: Tier; email?: string | null; userId?: string | null; checkoutId?: string | null; shortlistId?: string },
): string | null {
  if (MODE === "soon") return null;
  const product = productFor(plan, opts.tier ?? "usd");
  if (!product) return null;
  const host = MODE === "test" ? "test.checkout.dodopayments.com" : "checkout.dodopayments.com";
  const q = new URLSearchParams({ quantity: "1", redirect_url: opts.shortlistId ? `${opts.origin}/shortlist/list/${opts.shortlistId}` : `${opts.origin}/thanks?plan=${plan}` });
  if (opts.email) q.set("email", opts.email);
  if (opts.userId) q.set("metadata_user_id", opts.userId);
  // Comes back in the webhook, so a payment can be matched to the visit and source it started from.
  if (opts.checkoutId) q.set("metadata_checkout_id", opts.checkoutId);
  if (opts.shortlistId) q.set("metadata_shortlist_id", opts.shortlistId);
  if (FOUNDING.code && plan !== "pro_trial" && !isEmployerPlan(plan) && plan !== "shortlist") q.set("showDiscounts", "true");
  return `https://${host}/buy/${product}?${q.toString()}`;
}

// ---- webhook signature (Standard Webhooks, as Dodo documents), WebCrypto so it runs on Workers ----

function b64ToBytes(b64: string): Uint8Array {
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

function bytesToB64(bytes: ArrayBuffer): string {
  let s = "";
  for (const b of new Uint8Array(bytes)) s += String.fromCharCode(b);
  return btoa(s);
}

function safeEqual(a: string, b: string): boolean {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

export async function verifyWebhook(
  secret: string,
  headers: { id: string | null; timestamp: string | null; signature: string | null },
  body: string,
  nowSeconds = Math.floor(Date.now() / 1000),
): Promise<boolean> {
  const { id, timestamp, signature } = headers;
  if (!secret || !id || !timestamp || !signature) return false;
  const ts = Number(timestamp);
  if (!Number.isFinite(ts) || Math.abs(nowSeconds - ts) > 300) return false;
  const keyBytes = b64ToBytes(secret.startsWith("whsec_") ? secret.slice(6) : secret);
  const key = await crypto.subtle.importKey("raw", keyBytes as BufferSource, { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const mac = bytesToB64(await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(`${id}.${timestamp}.${body}`)));
  return signature.split(" ").some((part) => {
    const [version, sig] = part.split(",");
    return version === "v1" && Boolean(sig) && safeEqual(sig, mac);
  });
}

/** Plans a job seeker can buy (the employer products have their own pages). */
export const MEMBER_PLANS: Plan[] = ["pro_trial", "pro_week", "pro_weekly", "pro_monthly", "pro_quarterly", "pro_yearly"];

/** Our own link to checkout: app/checkout/[plan]/route.ts counts it, then sends the person to Dodo. */
export function checkoutPath(plan: Plan, tier: Tier): string | null {
  return MODE === "soon" || !hasPlan(plan, tier) ? null : `/checkout/${plan}?tier=${tier}`;
}

/** A plan that renews by itself: buying another one would charge the same person twice. Passes and cancelled plans may buy. */
export function blocksCheckout(status: string | null | undefined): boolean {
  return status === "active";
}

/** The tax line under a buy button (25 Dec 2026): Dodo adds tax at checkout, so show it before. India's GST is a flat 18%,
 *  so its total is exact; elsewhere sales tax or VAT depends on the buyer's state or country. */
export function taxNote(plan: Plan, tier: Tier): string {
  const price = PRICES[tier]?.[plan] ?? "";
  if (price.startsWith("₹")) {
    const n = Number(price.replace(/[₹,]/g, ""));
    const total = (n * 1.18).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    return `${price} + 18% GST = ₹${total}`;
  }
  return "Plus tax";
}

/** The /shortlist order a paid Dodo event is for, or null. */
export function paidShortlist(event: unknown): { id: string; payment: string } | null {
  const e = event as { type?: string; data?: { payment_id?: string; metadata?: Record<string, string>; product_cart?: { product_id?: string }[] | null } } | null;
  const id = e?.data?.metadata?.shortlist_id ?? "";
  const ours = PRODUCTS.shortlist.usd;
  if (e?.type !== "payment.succeeded" || !ours || !/^[0-9a-f-]{36}$/.test(id)) return null;
  return e.data?.product_cart?.some((x) => x.product_id === ours) ? { id, payment: e.data.payment_id ?? "" } : null;
}
