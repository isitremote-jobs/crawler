// City pages: "jobs in Bangalore" (/jobs/in/india/bangalore) and "software engineer jobs in Bangalore"
// (/jobs/in/india/bangalore/software-engineer). The catalog has no city column, only the location text each company
// wrote ("Bengaluru, KA, India", "bangalore, , India"), so a job is in a city when it is located in the city's country
// and its location text contains one of the phrases, and none of the `not` phrases. Letters A–Z match in either case,
// other letters only as written (that is how SQLite's LIKE compares), so the same test runs in SQL for the list
// (lib/jobsDb.ts) and in the ingest Worker for the counts (lib/titles.ts tallyLocal): the number in the page title is
// the number of jobs on the page.
// Keep phrases lowercase, with no % or _ (LIKE wildcards), and long enough not to sit inside another place name
// ("essen" is inside "Hessen"). Slugs are unique within a country and never equal a role or job-title slug.
// This file has no imports: the ingest Worker bundles it as is.

export type City = { slug: string; name: string; country: string; match: string[]; not?: string[] };

const c = (country: string, name: string, match?: string[], not?: string[]): City => ({
  slug: name.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, ""),
  name,
  country,
  match: match ?? [name.toLowerCase()],
  ...(not ? { not } : {}),
});

export const CITIES: City[] = [
  c("IN", "Bangalore", ["bengaluru", "bangalore"]), c("IN", "Mumbai"), c("IN", "Pune"), c("IN", "Hyderabad"), c("IN", "Chennai"),
  c("IN", "Gurgaon", ["gurugram", "gurgaon"]), c("IN", "Noida"), c("IN", "Delhi"), c("IN", "Kolkata"), c("IN", "Ahmedabad"),
  c("IN", "Jaipur"), c("IN", "Coimbatore"), c("IN", "Kochi", ["kochi", "cochin"]), c("IN", "Chandigarh"), c("IN", "Indore"),
  c("IN", "Thiruvananthapuram", ["thiruvananthapuram", "trivandrum"]),
  c("US", "New York", ["new york", "nyc", "manhattan", "brooklyn"], ["new york state"]), c("US", "San Francisco"), c("US", "Los Angeles"),
  c("US", "Chicago", ["chicago"], ["north chicago"]), c("US", "Austin"), c("US", "Boston"), c("US", "Seattle"),
  c("US", "Washington DC", ["washington, dc", "washington dc", "washington, d.c", "washington d.c", "district of columbia"]),
  c("US", "Dallas"), c("US", "Houston"), c("US", "Atlanta"), c("US", "Denver"), c("US", "San Diego"), c("US", "San Jose"), c("US", "Miami"),
  c("US", "Phoenix"), c("US", "Philadelphia"), c("US", "Minneapolis"), c("US", "Charlotte"), c("US", "Nashville"), c("US", "Detroit"),
  c("US", "Salt Lake City"), c("US", "Raleigh"), c("US", "Pittsburgh"), c("US", "Las Vegas"), c("US", "Orlando"), c("US", "Tampa"),
  c("US", "Indianapolis"), c("US", "Kansas City"), c("US", "St. Louis", ["st. louis", "st louis", "saint louis"]), c("US", "Sacramento"),
  c("US", "San Antonio"), c("US", "Baltimore"), c("US", "Cincinnati"), c("US", "Cleveland"), c("US", "Portland", ["portland, or"]),
  c("GB", "London", ["london"], ["ontario"]), c("GB", "Manchester"), c("GB", "Birmingham"), c("GB", "Leeds"), c("GB", "Bristol"),
  c("GB", "Glasgow"), c("GB", "Edinburgh"), c("GB", "Cambridge"), c("GB", "Liverpool"), c("GB", "Belfast"), c("GB", "Newcastle"),
  c("GB", "Nottingham"), c("GB", "Sheffield"), c("GB", "Cardiff"), c("GB", "Oxford"),
  c("DE", "Berlin"), c("DE", "Munich", ["munich", "münchen", "muenchen"]), c("DE", "Hamburg"), c("DE", "Frankfurt"),
  c("DE", "Cologne", ["köln", "cologne", "koeln"]), c("DE", "Stuttgart"), c("DE", "Düsseldorf", ["düsseldorf", "dusseldorf", "duesseldorf"]),
  c("DE", "Leipzig"), c("DE", "Dresden"), c("DE", "Hanover", ["hannover", "hanover"]), c("DE", "Nuremberg", ["nürnberg", "nuremberg", "nuernberg"]),
  c("DE", "Bremen"), c("DE", "Dortmund"), c("DE", "Karlsruhe"),
  c("CA", "Toronto"), c("CA", "Vancouver"), c("CA", "Montreal", ["montreal", "montréal"]), c("CA", "Ottawa"), c("CA", "Calgary"),
  c("AU", "Sydney"), c("AU", "Melbourne"), c("AU", "Brisbane"), c("AU", "Perth"),
  c("FR", "Paris"), c("FR", "Lyon"),
  c("NL", "Amsterdam"), c("NL", "Rotterdam"), c("NL", "Utrecht"), c("NL", "Eindhoven"),
  c("ES", "Madrid"), c("ES", "Barcelona"), c("ES", "Valencia"), c("ES", "Málaga", ["málaga", "malaga"]),
  c("PT", "Lisbon", ["lisbon", "lisboa"]), c("PT", "Porto"),
  c("PL", "Warsaw", ["warsaw", "warszawa"]), c("PL", "Kraków", ["kraków", "krakow", "cracow"]), c("PL", "Wrocław", ["wrocław", "wroclaw"]),
  c("PL", "Gdańsk", ["gdańsk", "gdansk"]), c("PL", "Poznań", ["poznań", "poznan"]),
  c("RO", "Bucharest", ["bucharest", "bucurești", "bucuresti"]), c("RO", "Cluj-Napoca", ["cluj"]),
  c("UA", "Kyiv", ["kyiv", "kiev"]), c("UA", "Lviv"),
  c("IE", "Dublin"), c("IE", "Cork"),
  c("TR", "Istanbul", ["istanbul", "i̇stanbul"]), c("TR", "Ankara"),
  c("AE", "Dubai"), c("AE", "Abu Dhabi"),
  c("IL", "Tel Aviv", ["tel aviv", "tel-aviv"]),
  c("JP", "Tokyo"), c("JP", "Osaka"),
  c("PH", "Manila", ["manila", "makati", "taguig", "pasig", "quezon city"]), c("PH", "Cebu"),
  c("PK", "Karachi"), c("PK", "Lahore"), c("PK", "Islamabad"),
  c("NG", "Lagos"), c("NG", "Abuja"),
  c("KE", "Nairobi"),
  c("ZA", "Cape Town"), c("ZA", "Johannesburg"),
  c("EG", "Cairo"),
  c("BD", "Dhaka"),
  c("LK", "Colombo"),
  c("NP", "Kathmandu"),
  c("ID", "Jakarta"),
  c("VN", "Ho Chi Minh City", ["ho chi minh", "hcmc", "saigon"]), c("VN", "Hanoi", ["hanoi", "ha noi", "hà nội"]),
  c("MY", "Kuala Lumpur"), c("MY", "Penang"),
  c("BR", "São Paulo", ["são paulo", "sao paulo"]), c("BR", "Rio de Janeiro"),
  c("MX", "Mexico City", ["mexico city", "ciudad de méxico", "ciudad de mexico", "cdmx"]), c("MX", "Guadalajara"), c("MX", "Monterrey"),
  c("AR", "Buenos Aires"),
  c("CO", "Bogotá", ["bogotá", "bogota"]), c("CO", "Medellín", ["medellín", "medellin"]),
  c("CL", "Santiago"),
  c("PE", "Lima"),
  c("NZ", "Auckland"), c("NZ", "Wellington"),
];

const BY_COUNTRY = new Map<string, City[]>();
for (const x of CITIES) BY_COUNTRY.set(x.country, [...(BY_COUNTRY.get(x.country) ?? []), x]);

export const citiesOf = (country?: string | null): City[] => BY_COUNTRY.get(String(country ?? "").toUpperCase()) ?? [];
export const cityOf = (country: string | null | undefined, slug?: string | null) => citiesOf(country).find((x) => x.slug === slug) ?? null;
/** Lowercase A–Z only, the way SQLite's LIKE ignores case. */
const asciiLower = (s: string) => s.replace(/[A-Z]/g, (m) => m.toLowerCase());
/** The cities of `country` this location text names. */
export function matchCities(country: string | null | undefined, location: string | null | undefined): City[] {
  const list = citiesOf(country);
  if (!list.length || !location) return [];
  const s = asciiLower(location);
  return list.filter((x) => x.match.some((m) => s.includes(m)) && !(x.not ?? []).some((m) => s.includes(m)));
}
