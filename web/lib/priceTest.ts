// Price test (24 Dec 2026): half of new US visitors see the monthly membership at $15, half at $29. Pure logic, used by the
// pages, the checkout route and the browser. lib/priceAssign.ts picks the group (worker.ts). Tests: tests/priceTest.test.mts.
//
// The group lives in one first-party cookie, set by the server with the first page, so every page and the checkout agree:
//   15, 29    in the test: counted, and every checkout is recorded under it
//   15x, 29x  the same prices but not counted: people who saw a price before the test reached them (they were here
//             before, arrived signed in, or came from an email or article that names a price)
// Someone's group never changes, also when they travel inside Tier 1. Other tiers keep their own price list.

export const PRICE_COOKIE = "ir_price";
export type PriceGroup = "15" | "29";
export type Mark = PriceGroup | "15x" | "29x";

type TestEnv = { monthly?: string; trial?: string; trial15?: string; off?: string };
/** The test runs while the $29 products exist and NEXT_PUBLIC_DODO_PRICE_TEST isn't "off". To end it once someone pays $29,
 *  use "off" and keep the product IDs: without them the site no longer recognises those members' renewals. */
export function testRuns(e: TestEnv): boolean {
  // Where the $1 trial is sold, both groups need one, or the $29 group would be offered a different way in.
  return Boolean(e.monthly && (e.trial || !e.trial15)) && e.off !== "off";
}

export const markIn = (cookies: string | null | undefined): Mark | null =>
  (new RegExp(`(?:^|;\\s*)${PRICE_COOKIE}=(15x?|29x?)(?:;|$)`).exec(cookies || "")?.[1] as Mark) ?? null;

/** True when this browser is shown the $29 price list. */
export const sees29 = (cookies: string | null | undefined): boolean => Boolean(markIn(cookies)?.startsWith("29"));

/** The group to count this browser under; null outside the test. */
export function countedGroup(cookies: string | null | undefined): PriceGroup | null {
  const m = markIn(cookies);
  return m === "15" || m === "29" ? m : null;
}

// Pages whose HTML names our monthly price and is kept in the edge cache. lib/edgeCache.ts keeps a separate copy of these
// for the $29 group; everything else is the same for both. The test checks that no other cached page asks for the group.
const PRICED = /^\/(?:pricing|alerts|blog|answers|compare)(?:\/|$)/;
export const namesPrice = (path: string): boolean => PRICED.test(path);

/** Our own prices inside an article, for the $29 group; null when the text can't be put right by swapping prices. */
export function articleFor29(html: string): string | null {
  const out = html
    .replace(/\$15 a month \(\$29 a quarter, \$79 a year\)/g, "$$29 a month ($$79 a year)")
    .replace(/\$15 a month, \$29 (?:a quarter|every 3 months),? or \$79 a year/g, "$$29 a month or $$79 a year")
    .replace(/\$15 a month or \$29 (?:every 3|for three) months/g, "$$29 a month")
    .replace(/\$15 a month(?! against|, \$29)/g, "$$29 a month");
  return /\$15(?![0-9.])/.test(out) ? null : out;
}
