/**
 * Leboncoin, port of `backend/rent/connectors/leboncoin.py`. The website's own search API (POST
 * api.leboncoin.fr/finder/search), sent from the user's real browser: its own TLS, cookies and DataDome token. The
 * Python edition has to pass for the iPhone app instead (`PhoneClient`); a real browser has nothing to fake.
 *
 * Places (regle.md §3, 22/11): Paris (department) + towns by postcode in ONE request; a circle (lat/lng/radius) only
 * ever in a request of its own: a circle in the same request makes Leboncoin answer for the circles only.
 * Drawn zones need the shapes of the arrondissements and communes (not in the engine yet): the crawl plan can pass
 * precomputed places in `override.locations`.
 */
import { mostlyNew, olderThan, pause } from "../base";
import { cleanText, parisDatetime, parseFrDate, parseIntFr, parseNumber } from "../parsing";
import { ConnectorError, listing, type Commune, type Connector, type Env, type ListingData, type SearchQuery } from "../types";

export const FINDER = "https://api.leboncoin.fr/finder/search";
export const PAGE_SIZE = 35;
export const MAX_PAGES = 4;
/** department -> region (Île-de-France = 12), as lbc's Department enum */
const REGIONS: Record<string, string> = { "75": "12", "77": "12", "78": "12", "91": "12", "92": "12", "93": "12", "94": "12", "95": "12" };

export type Place = Record<string, unknown>;

export function department(dep: string): Place {
  const region = REGIONS[dep];
  return { locationType: "department", department_id: dep, ...(region ? { region_id: region } : {}) };
}

/** A commune the way the website names it, "Clichy (92110)": one place per postcode. */
export function town(c: Commune): Place[] {
  const name = c.name || "";
  const dep = c.dep || String(c.code || "").slice(0, 2);
  if (!name || !dep) return [];
  const { locationType: _, ...dept } = department(dep);
  return (c.postal_codes || []).map((pc) => ({ locationType: "city", city: name, zipcode: pc, label: `${name} (${pc})`, ...dept }));
}

export function circle(lat: number, lng: number, radiusM: number, label = ""): Place {
  return { locationType: "city", area: { lat, lng, radius: Math.trunc(radiusM) }, city: label, label: label || null };
}

const same = (a: Place, b: Place) => JSON.stringify(a) === JSON.stringify(b);

/** Where to search, as the requests Leboncoin really answers in full: named places together, circles apart. */
export function places(query: SearchQuery): Place[][] {
  if (Array.isArray(query.override.locations)) return query.override.locations;
  const named: Place[] = [];
  const circles: Place[] = [];
  const add = (p: Place, to: Place[]) => { if (!to.some((x) => same(x, p))) to.push(p); };
  if (query.postal_codes.some((pc) => pc.startsWith("75"))
    || (!query.communes.length && !query.zones.length && query.city.toLowerCase() === "paris")) add(department("75"), named);
  for (const c of query.communes.slice(0, 15)) {
    const found = town(c);
    found.forEach((p) => add(p, named));
    if (!found.length && c.center) add(circle(c.center[1], c.center[0], 3000, c.name || ""), circles);
  }
  for (const z of query.zones.slice(0, 10)) { // no shapes in the engine yet: a zone is a circle of its own
    const ring = z.ring || [];
    if (ring.length < 3) continue;
    const lons = ring.map((p) => p[0]);
    const lats = ring.map((p) => p[1]);
    const halfKm = Math.max((Math.max(...lats) - Math.min(...lats)) * 111, (Math.max(...lons) - Math.min(...lons)) * 73) / 2;
    add(circle((Math.min(...lats) + Math.max(...lats)) / 2, (Math.min(...lons) + Math.max(...lons)) / 2,
      Math.min(Math.max(halfKm, 1), 30) * 1000, z.name || ""), circles);
  }
  if (!named.length && !circles.length) {
    if (query.bbox) {
      const b = query.bbox;
      const halfKm = Math.max(Math.abs(b.lat_max - b.lat_min) * 111, Math.abs(b.lon_max - b.lon_min) * 73) / 2;
      circles.push(circle((b.lat_min + b.lat_max) / 2, (b.lon_min + b.lon_max) / 2, Math.min(Math.max(halfKm, 2), 30) * 1000, query.city));
    } else named.push(department("75"));
  }
  return [named, circles].filter((g) => g.length);
}

/** The search body, the same as lbc's `build_search_payload_with_args` + rent's places. */
export function payload(query: SearchQuery, locations: Place[], page = 1): Record<string, unknown> {
  const coloc = query.kind === "room_in_coloc";
  const enums: Record<string, string[]> = { ad_type: ["offer"] };
  if (!coloc) enums.real_estate_type = ["1", "2"]; // house, apartment (no parking / garage)
  const ranges: Record<string, { min: number; max: number }> = {};
  if (query.max_rent) ranges.price = { min: 0, max: Math.trunc(query.max_rent) };
  if (query.min_surface && !coloc) ranges.square = { min: Math.trunc(query.min_surface), max: 1000 };
  return {
    filters: {
      category: { id: coloc ? "11" : "10" }, enums, keywords: { text: null }, location: { locations },
      ...(Object.keys(ranges).length ? { ranges } : {}),
    },
    limit: PAGE_SIZE, limit_alu: 3, offset: PAGE_SIZE * (page - 1), disable_total: true, extend: true,
    listing_source: page === 1 ? "direct-search" : "pagination", sort_by: "time", sort_order: "desc",
  };
}

function attrs(raw: any): Map<string, any> {
  return new Map((raw.attributes || []).map((a: any) => [a.key, a]));
}

export function parseAd(raw: any): ListingData {
  const a = attrs(raw);
  const val = (k: string): string | null => a.get(k)?.value ?? null;
  const label = (k: string): string | null => (a.has(k) ? a.get(k).value_label ?? null : null);
  const category = String(raw.category_id || "");
  const ret = val("real_estate_type");
  let listingType = "other";
  if (category === "11") listingType = "coloc";
  else if (ret === "1") listingType = "house";
  else if (ret === "2") listingType = parseIntFr(val("rooms")) === 1 ? "studio" : "apartment";
  const furnishedV = val("furnished");
  const chargesInc = val("charges_included");
  const owner = raw.owner || {};
  const energy = (val("energy_rate") || "").toUpperCase() || null;
  const loc = raw.location || {};
  let price: number | null = raw.price_cents ? raw.price_cents / 100 : null;
  const charges = parseNumber(val("monthly_charges"));
  if (chargesInc === "2" && price !== null && charges) price += charges; // store the total monthly cost
  return listing({
    source: "leboncoin",
    source_id: String(raw.list_id),
    url: raw.url,
    title: cleanText(raw.subject),
    description: cleanText(raw.body),
    listing_type: listingType,
    price,
    charges,
    charges_included: chargesInc === "1" ? true : chargesInc === "2" ? false : null,
    deposit: parseNumber(val("security_deposit")),
    surface: parseNumber(val("square")),
    rooms: parseIntFr(val("rooms")),
    bedrooms: parseIntFr(val("bedrooms")),
    furnished: furnishedV === "1" ? true : furnishedV === "2" ? false : null,
    city: loc.city ?? null,
    postal_code: loc.zipcode ?? null,
    address: loc.city_label ?? null,
    lat: loc.lat ?? null,
    lon: loc.lng ?? null,
    available_from: parseFrDate(val("available_date")),
    published_at: parisDatetime(raw.first_publication_date ?? null),
    owner_type: owner.type === "pro" ? "pro" : owner.type ? "private" : null,
    owner_name: owner.name ?? null,
    images: ((raw.images || {}).urls_large || []).slice(0, 10),
    dpe: energy && energy.length === 1 ? energy : null,
    building_year: parseIntFr(val("building_year")),
    extra: {
      has_phone: raw.has_phone ?? null,
      rent_excluding_charges: parseNumber(val("rent_excluding_charges")),
      is_public_rent_control: val("is_public_rent_control") === "true",
      rent_supplement: parseNumber(val("rent_supplement")),
      ges: (val("ges") || "").toUpperCase() || null,
      floor: label("floor_display"),
      elevator: val("elevator") === "1",
      specificities: label("specificities"),
      lease_type: val("lease_type"),
      geo_type: loc.is_shape ? "area" : loc.type ?? null,
    },
    raw,
  });
}

/** What a refused answer says: DataDome's captcha page names its kind (t=it interstitial, t=bv banned). */
function refusal(status: number, text: string): ConnectorError {
  const m = /[?&]t=(\w+)/.exec(text) || /"t":"(\w+)"/.exec(text);
  const datadome = /datadome|captcha-delivery/i.test(text);
  return new ConnectorError(`leboncoin HTTP ${status}${datadome ? ` DataDome${m ? ` t=${m[1]}` : ""}` : ""}`, "blocked");
}

async function find(env: Env, body: Record<string, unknown>): Promise<any[]> {
  const r = await env.fetch(FINDER, {
    method: "POST",
    headers: { Accept: "application/json", "Content-Type": "application/json" },
    body: JSON.stringify(body),
    referrer: "https://www.leboncoin.fr/recherche",
  });
  if (r.status === 403 || r.status === 429) throw refusal(r.status, r.text);
  if (r.status !== 200) throw new ConnectorError(`leboncoin HTTP ${r.status}`, "network");
  let data: any;
  try {
    data = JSON.parse(r.text);
  } catch {
    throw new ConnectorError("leboncoin: answer is not JSON (captcha page?)", "blocked");
  }
  return Array.isArray(data.ads) ? data.ads : [];
}

export const leboncoin: Connector = {
  name: "leboncoin",
  label: "Leboncoin",
  async discover(env: Env, query: SearchQuery): Promise<ListingData[]> {
    const out: ListingData[] = [];
    const seen = new Set(query.known);
    const returned = new Set<string>();
    const groups = places(query);
    for (let g = 0; g < groups.length; g++) {
      if (g) await pause(env, 3, 6);
      for (let page = 1; page <= MAX_PAGES; page++) {
        if (page > 1) await pause(env, 3, 6); // one page at a time, like a person scrolling
        let ads: any[];
        try {
          ads = await find(env, payload(query, groups[g], page));
        } catch (exc) {
          if (out.length) {
            env.log("partial", { site: "leboncoin", page, kept: out.length, error: String(exc) });
            query.incomplete = true;
            return out;
          }
          throw exc;
        }
        const items = ads.map(parseAd);
        // sorted by the bump date (index_date): read back to the last complete crawl
        const done = query.since
          ? olderThan(ads.map((x) => parisDatetime(x.index_date ?? null)), query.since)
          : !mostlyNew(items, seen);
        out.push(...items.filter((i) => !returned.has(i.source_id)));
        items.forEach((i) => { returned.add(i.source_id); seen.add(i.source_id); });
        env.log("page", { site: "leboncoin", group: g, page, cards: ads.length, done });
        if (ads.length < PAGE_SIZE || done) break;
      }
    }
    return out;
  },
};
