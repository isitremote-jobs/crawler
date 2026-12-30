// Places people type in the search box beyond the city pages of lib/cities.ts: US states, Canadian provinces and more
// cities (27 Dec 2026: people typed "montana" and "Winnipeg", which searched job titles and found nothing useful).
// They work like a city filter (?country=US&city=montana); only the states and provinces have pages of their own. The ingest Worker packs a set
// for each into the job index, so a new place works only after that Worker is deployed and has rebuilt the index.
//
// Phrases are tested on the location text with a comma added at its end, so " mt," finds "Billings, MT", "Billings MT"
// and "Billings, MT, United States" but not "mtn". Same rules as in cities.ts: lowercase, no % or _, at most 8 (4 `not`).
// Only cities.ts and facts.ts here (neither imports anything): the ingest Worker bundles this file.
import { CITIES, cityOf, type City } from "./cities.ts";
import { US_STATES } from "./facts.ts";

export type Place = City;

const slug = (name: string) => name.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");

/** The ways a state or province is written: "Montana", ", MT", "MT - ", "US-MT-Billings". */
const region = (country: string, code: string, name: string, names = [name.toLowerCase()], not?: string[]): City => {
  const x = code.toLowerCase();
  // "or", "in" and "on" are also words: "San Jose, CA, or remote" is not in Oregon.
  const loose = /^(or|in|on)$/.test(x) ? [] : [` ${x} -`, `, ${x} `];
  return { slug: slug(name), name, country, match: [...names, ` ${x},`, `-${x}-`, `, ${x};`, ...loose], ...(not ? { not } : {}) };
};

// Names that also sit inside another place's name.
const STATE_NAMES: Record<string, string[]> = { WA: [", washington", "washington state"], NY: ["new york"] };
const STATE_NOT: Record<string, string[]> = {
  VA: ["west virginia"], KS: ["arkansas", "kansas city, mo", "kansas city mo"], WA: ["washington, d", "washington d"],
  MT: ["mt vernon", "mt juliet", "mt pleasant", "mt laurel"],
};
const STATES = US_STATES.filter((s) => s.code !== "DC").map((s) =>
  region("US", s.code, s.code === "NY" ? "New York State" : s.code === "WA" ? "Washington State" : s.name, STATE_NAMES[s.code], STATE_NOT[s.code]),
);
const PROVINCES = [
  region("CA", "ON", "Ontario"), region("CA", "QC", "Quebec", ["quebec", "québec"]), region("CA", "BC", "British Columbia"),
  region("CA", "AB", "Alberta"), region("CA", "MB", "Manitoba"), region("CA", "SK", "Saskatchewan"), region("CA", "NS", "Nova Scotia"),
  region("CA", "NB", "New Brunswick"), region("CA", "NL", "Newfoundland and Labrador", ["newfoundland"]),
];

const c = (country: string, name: string, match = [name.toLowerCase()], not?: string[]): City => ({ slug: slug(name), name, country, match, ...(not ? { not } : {}) });
const each = (country: string, names: string) => names.split(", ").map((n) => c(country, n));
// The places with the most open jobs that have no city page (counted 27 Dec 2026).
const MORE = [
  ...each("US", "Arlington, Sunnyvale, Bellevue, Costa Mesa, Louisville, Palo Alto, Huntsville, Richmond, Irvine, Long Beach, Redmond, Santa Clara, Jacksonville, Milwaukee, Norfolk, Mountain View, McLean, Memphis, Fort Worth, Lexington, San Mateo, Herndon, Plano, Chantilly, Albuquerque, Omaha, Torrance, Virginia Beach, Grand Rapids, Oklahoma City, Colorado Springs, Knoxville, Tempe, Tucson, Reston, Buffalo, Scottsdale, Charleston, Tulsa, Fort Collins, Durham, Chattanooga, New Orleans, Fremont, Oakland, Wichita, Charlottesville, Bethesda, Alexandria, Honolulu, Redwood City, Pasadena, Chandler, Alpharetta, Syracuse, Boise, Ann Arbor, El Paso, Overland Park, Fort Lauderdale, Greensboro, Sioux Falls, Savannah, Little Rock, Des Moines, Anchorage, Fort Wayne, Boulder, Beaverton, Jersey City, Baton Rouge, Frisco, Pensacola, Fort Myers, Rockville, Gainesville, Boca Raton, Hartford, Fresno, Bakersfield, Spokane, Tacoma, Tallahassee"),
  c("US", "Columbus", ["columbus"], ["columbus circle"]), c("US", "Reno", ["reno, n", "reno n"]), c("US", "Santa Monica"),
  ...each("CA", "Winnipeg, Edmonton, Mississauga, Halifax, Kitchener, Saskatoon, Brampton, Markham, Burnaby"),
  c("CA", "Quebec City", ["quebec city", "québec city", "ville de québec"]), c("CA", "Hamilton", ["hamilton"]), c("CA", "Regina"),
  ...each("GB", "Brighton, Southampton, Leicester, Coventry, Milton Keynes, Aberdeen"),
  ...each("IN", "Nagpur, Surat, Lucknow, Bhubaneswar, Vadodara, Nashik"),
  c("IN", "Mysore", ["mysore", "mysuru"]), c("IN", "Visakhapatnam", ["visakhapatnam", "vizag"]),
  ...each("AU", "Adelaide, Canberra"),
];

/** Every place with a set in the job index: the cities with pages first, then the ones only search knows. */
export const PLACES: City[] = [...CITIES, ...STATES, ...PROVINCES, ...MORE];
const EXTRA = new Map([...STATES, ...PROVINCES, ...MORE].map((x) => [`${x.country}/${x.slug}`, x]));

// States and provinces have pages too since 30 Dec 2026 (/jobs/in/united-states/texas/customer-support).
const REGIONS: City[] = [...STATES, ...PROVINCES];
export const regionsOf = (country?: string | null): City[] => REGIONS.filter((x) => x.country === String(country ?? "").toUpperCase());
/** The city, state or province a page address names; the other search places have no page. */
export const pagePlaceOf = (country: string | null | undefined, s?: string | null): City | null => cityOf(country, s) ?? regionsOf(country).find((x) => x.slug === s) ?? null;
/** The states or provinces of `country` this location text names (same test as the list filter). */
export function matchRegions(country: string | null | undefined, location: string | null | undefined): City[] {
  if ((country !== "US" && country !== "CA") || !location) return [];
  const s = `${location.replace(/[A-Z]/g, (m) => m.toLowerCase())},`;
  return (country === "US" ? STATES : PROVINCES).filter((x) => x.match.some((m) => s.includes(m)) && !(x.not ?? []).some((m) => s.includes(m)));
}

/** The place a ?country=&city= filter names. */
export const placeOf = (country: string | null | undefined, s?: string | null): City | null =>
  cityOf(country, s) ?? EXTRA.get(`${String(country ?? "").toUpperCase()}/${s}`) ?? null;

/** The US state code of a state place, or null. */
export const stateCodeOf = (p: City): string | null => (p.country === "US" && STATES.includes(p) ? US_STATES.filter((s) => s.code !== "DC")[STATES.indexOf(p)].code : null);
