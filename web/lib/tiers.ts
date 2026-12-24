// Price tiers by country (20 Dec 2026: keep high prices for tier 1 countries). $15 a month is a small
// purchase in the US and a large one in Malaysia, the Philippines or Nigeria, so membership has four price lists:
//   usd  Tier 1, every country not listed below (US, Canada, UK, Western Europe, Australia, Singapore, Gulf…)
//   t2   upper-middle income: Latin America, Central and Eastern Europe outside the euro core, Türkiye, China,
//        Malaysia, Thailand, South Africa
//   t3   lower-middle and low income: South and Southeast Asia, Africa, Egypt, Ukraine, poorer Latin America
//   inr  India: its own rupee products (since 14 Dec)
//   us29 Tier 1 with the monthly membership at $29, for half of new US visitors (lib/priceTest.ts, 24 Dec); never
//        picked from a country, only by lib/billing.ts tierFor
// Each tier is its own set of Dodo products (lib/billing.ts). A tier whose products are not set yet falls back to
// Tier 1, so prices on the site always match the checkout. Pure data: safe in the browser (components/UnlockButton.tsx).

export type Tier = "usd" | "inr" | "t2" | "t3" | "us29";

const T2 = new Set(
  (
    "AR BR CL CO CR DO EC MX PA PE UY JM TT " + // Latin America and the Caribbean
    "PL RO HU BG HR RS BA MK AL ME XK MD GE AM AZ BY RU KZ TR " + // Central and Eastern Europe, Caucasus, Türkiye
    "CN MY TH " + // East and Southeast Asia
    "ZA BW NA MU " + // Southern Africa
    "JO LB IQ" // Middle East outside the Gulf
  ).split(" "),
);

const T3 = new Set(
  (
    "PH ID VN KH LA MM BD PK LK NP AF MN UZ KG TJ TM BT MV " + // South, Southeast and Central Asia
    "NG GH KE UG TZ RW ET ZM ZW MW MZ CM SN CI BJ TG BF ML NE TD CD CG AO SD SS SO SL LR GM GN GW MG ER DJ BI CF " + // Africa
    "LS SZ CV ST KM " +
    "EG MA DZ TN LY " + // North Africa
    "UA " +
    "BO PY VE NI HN GT SV HT CU " + // poorer Latin America and the Caribbean
    "PS YE SY" // Middle East
  ).split(" "),
);

/** The price list for a country (ISO code). Unknown or missing countries pay Tier 1. */
export function tierOf(country: string | null | undefined): Tier {
  const cc = (country || "").toUpperCase();
  if (cc === "IN") return "inr";
  if (T2.has(cc)) return "t2";
  if (T3.has(cc)) return "t3";
  return "usd";
}

// Browser fallback when no country is saved (components/UnlockButton.tsx): the main timezone of the larger
// countries outside Tier 1. A timezone shared by several countries is left out; those visitors see Tier 1 until the
// page itself, which knows their country, shows their price.
const ZONES: Record<string, string> = {
  "Asia/Kolkata": "IN", "Asia/Calcutta": "IN", "Asia/Kuala_Lumpur": "MY", "Asia/Kuching": "MY", "Asia/Manila": "PH",
  "Africa/Lagos": "NG", "Asia/Jakarta": "ID", "Asia/Ho_Chi_Minh": "VN", "Asia/Saigon": "VN", "Asia/Dhaka": "BD",
  "Asia/Karachi": "PK", "Asia/Colombo": "LK", "Asia/Kathmandu": "NP", "Africa/Nairobi": "KE", "Africa/Accra": "GH",
  "Africa/Cairo": "EG", "Africa/Johannesburg": "ZA", "Africa/Casablanca": "MA", "Africa/Addis_Ababa": "ET",
  "Africa/Kampala": "UG", "Africa/Dar_es_Salaam": "TZ", "Asia/Bangkok": "TH", "Asia/Shanghai": "CN",
  "Europe/Istanbul": "TR", "Europe/Warsaw": "PL", "Europe/Bucharest": "RO", "Europe/Kyiv": "UA", "Europe/Kiev": "UA",
  "America/Sao_Paulo": "BR", "America/Mexico_City": "MX", "America/Argentina/Buenos_Aires": "AR", "America/Buenos_Aires": "AR",
  "America/Bogota": "CO", "America/Lima": "PE", "America/Santiago": "CL",
};

/** The country a browser timezone points to, when it points to one. */
export function zoneCountry(tz: string | undefined): string | null {
  return (tz && ZONES[tz]) || null;
}
