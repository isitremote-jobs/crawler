// Apply keys (20 Dec 2026): every apply link costs one key, and keys refill every day, so a free account is a
// reason to come back daily. No account: ANON_KEYS a day. Free account: ACCOUNT_KEYS a day, and WELCOME_KEYS a day
// for its first WELCOME_DAYS days (the "sign up today" gift). Members have no limit.
// Keys are counted per browser (the signed ir_fa cookie, lib/freeApplies.ts), not per account: a second free account
// in the same browser starts from the same count, so making many accounts adds nothing (the worry about
// unlimited-apply trials). Pure data and math: safe in the browser.
// 23 Dec: cut from 3 / 5 / 10. Almost nobody reached the paywall (2 header unlock clicks in 48 h), so the
// free taste is now one apply a day; a free account still adds more, so sign-ups keep a reason.
// 24 Dec: most visitors applied once without an account and left. Applying now needs a free account: no
// account means 0 keys, and the gate (/go) sends them to sign in and then straight on to the job.
// 27 Dec: except their very first job, which opens without an account and uses no key (lib/firstFree.ts).
export const ANON_KEYS = 0;
export const ACCOUNT_KEYS = 2;
export const WELCOME_KEYS = 3;
export const WELCOME_DAYS = 3;

/** Keys a day for this visitor: null = no account; createdAt = the account's creation time (ISO). */
export function keysPerDay(account: { createdAt: string | null } | null, now = Date.now()): number {
  if (!account) return ANON_KEYS;
  const age = account.createdAt ? now - Date.parse(account.createdAt) : NaN;
  return age >= 0 && age < WELCOME_DAYS * 86_400_000 ? WELCOME_KEYS : ACCOUNT_KEYS;
}

/** One line for every sign-up box. */
export const KEYS_PITCH = `Sign up free and get ${WELCOME_KEYS} apply keys a day for your first ${WELCOME_DAYS} days, then ${ACCOUNT_KEYS} a day, every day.`;
