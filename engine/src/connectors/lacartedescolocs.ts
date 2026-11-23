/**
 * La Carte des Colocs, port of `backend/rent/connectors/lacartedescolocs.py`. A Rails app:
 *   1. GET  /colocations/fr/<region>/<city>   -> <meta name=csrf-token> and data-viewport-json
 *   2. POST /listing_search/list_results      -> {"results": "<json string>", "featured": "...", "results_count": N}
 * Newest first by publication, batches of 30 (filters.offset), read back to the last complete crawl.
 * The CSRF token belongs to the session cookie the city page set: the browser keeps it in its own cookie jar.
 */
import { jsonOf, mostlyNew, olderThan, pause } from "../base";
import { cleanText, findPostalCode, parisDatetime, parseFrDate, parseNumber, slugify } from "../parsing";
import { ConnectorError, listing, type Connector, type Env, type ListingData, type SearchQuery } from "../types";
import he from "he";

export const BASE = "https://www.lacartedescolocs.fr";
const CITY_PATHS: Record<string, string> = { paris: "/colocations/fr/ile-de-france/paris" };
const SORT = "published_at DESC";
const MAX_BATCHES = 10;
const LODGING_TYPES: Record<string, string> = { flat: "apartment", house: "house", room: "room", studio: "studio" };

export function parseResult(item: any): ListingData {
  const lt = item.listing_type || "";
  const lodging = item.lodging_type || "";
  let listingType: string;
  if (lt === "sublet") listingType = "sublet";
  else if (["flatshare", "flatsharing", "room", "colocation"].includes(lt) || (item.housemates || 0) > 0) listingType = "coloc";
  else listingType = LODGING_TYPES[lodging] ?? "coloc";
  const street = cleanText(item.address_street);
  const city = cleanText(item.address_city);
  const description = cleanText(item.description_truncated || item.description);
  let price = item.cost_total_rent ?? null;
  if (price === null && item.rent_html) price = parseNumber(String(item.rent_html).replace(/<[^>]+>/g, " "));
  const surface = item.lodging_surface || parseNumber(item.lodging_surface_string ?? null);
  let title = cleanText(item.main_title || item.main_title_short);
  if (title && city && !title.toLowerCase().includes(city.toLowerCase())) title = `${title} · ${city}`;
  return listing({
    source: "lacartedescolocs",
    source_id: String(item.id),
    url: BASE + item.relative_url,
    title: title || "Colocation",
    description,
    listing_type: listingType,
    price,
    charges_included: price ? true : null,
    surface,
    furnished: item.furnished ?? null,
    housemates: item.housemates ?? null,
    city: city || null,
    postal_code: findPostalCode(street, description),
    address: [street, city].filter(Boolean).join(", ") || null,
    available_from: parseFrDate(String(item.lodging_availability || "").slice(0, 10)),
    published_at: parisDatetime(item.published_at ?? null),
    owner_type: item.company_name ? "pro" : "private",
    owner_name: item.company_name ?? null,
    images: item.thumb_url ? [String(item.thumb_url).replace("/small.", "/large.")] : [],
    extra: {
      listing_kind: lt || (item.listing_type_string ?? null),
      lodging_type: lodging,
      featured: "rent_html" in item && !("cost_total_rent" in item),
      lodging_size: item.lodging_size_string ?? null,
      washing_machine: item.washing_machine ?? null,
      url_token: item.url_token ?? null,
    },
    raw: item,
  });
}

export function cityPaths(query: SearchQuery): string[] {
  const one = (): string => {
    if (query.override.path) return query.override.path;
    if (query.override.url) return String(query.override.url).replace(/^https?:\/\/[^/]+/, "");
    const path = CITY_PATHS[query.city.toLowerCase()];
    if (!path) throw new ConnectorError(`La Carte des Colocs: unknown city ${query.city}`, "unsupported");
    return path;
  };
  if (query.override.path || query.override.url || !query.communes.length) return [one()];
  const paths: string[] = [];
  if (query.postal_codes.some((pc) => pc.startsWith("75")) || (query.city.toLowerCase() === "paris" && !query.communes.length)) {
    paths.push(CITY_PATHS.paris);
  }
  for (const c of query.communes.slice(0, 8)) paths.push(`/colocations/fr/ile-de-france/${slugify(c.name || "")}`);
  return paths;
}

async function openCity(env: Env, path: string): Promise<[string, any]> {
  const r = await env.fetch(BASE + path);
  if ([403, 429].includes(r.status)) throw new ConnectorError(`HTTP ${r.status}`, "blocked");
  if (r.status === 404) throw new ConnectorError(`no page ${path}`, "notfound");
  if (r.status !== 200) throw new ConnectorError(`HTTP ${r.status}`, "network");
  const csrf = /name="csrf-token" content="([^"]+)"/.exec(r.text);
  const vp = /data-viewport-json="([^"]+)"/.exec(r.text);
  if (!csrf || !vp) throw new ConnectorError("csrf token or viewport not found (layout changed)", "schema");
  return [csrf[1], JSON.parse(he.decode(vp[1]))];
}

async function listResults(env: Env, path: string, csrf: string, viewport: any, query: SearchQuery, offset: number): Promise<any> {
  const filters = { sortBy: SORT, ...(query.override.filters || {}), offset };
  const r = await env.fetch(`${BASE}/listing_search/list_results`, {
    method: "POST",
    headers: {
      Accept: "application/json", "Content-Type": "application/json", "X-Requested-With": "XMLHttpRequest",
      "X-CSRF-Token": csrf,
    },
    body: JSON.stringify({ listing_search: { viewport, filters } }),
    referrer: BASE + path,
  });
  if ([403, 422, 429].includes(r.status)) throw new ConnectorError(`list_results HTTP ${r.status}`, "blocked");
  if (r.status !== 200) throw new ConnectorError(`list_results HTTP ${r.status}`, "network");
  const body = jsonOf(r.text);
  if (body === undefined) throw new ConnectorError("list_results: not JSON", "schema");
  return body;
}

async function readPath(env: Env, path: string, query: SearchQuery): Promise<ListingData[]> {
  const [csrf, viewport] = await openCity(env, path);
  const out: ListingData[] = [];
  const seen = new Set(query.known);
  const returned = new Set<string>();
  let offset = 0;
  for (let batch = 0; batch < MAX_BATCHES; batch++) {
    if (batch) await pause(env, 1.5, 3);
    let body: any;
    try {
      body = await listResults(env, path, csrf, viewport, query, offset);
    } catch (exc) {
      if (!out.length) throw exc;
      env.log("partial", { site: "lacartedescolocs", path, batch: batch + 1, kept: out.length, error: String(exc) });
      query.incomplete = true;
      break;
    }
    let results: any[];
    let featured: any[];
    try {
      results = JSON.parse(body.results);
      featured = batch === 0 ? JSON.parse(body.featured || "[]") : [];
      if (!Array.isArray(results)) throw new Error("results is not a list");
    } catch (exc) {
      throw new ConnectorError(`unexpected schema: ${exc}`, "schema");
    }
    const valid = (i: any) => i.relative_url && i.id !== null && i.id !== undefined;
    const items = [...results, ...featured].filter(valid).map(parseResult);
    const listed = results.filter(valid).map(parseResult);
    const done = query.since ? olderThan(listed.map((i) => i.published_at), query.since) : !mostlyNew(listed, seen);
    out.push(...items.filter((i) => !returned.has(i.source_id)));
    items.forEach((i) => { returned.add(i.source_id); seen.add(i.source_id); });
    offset += results.length;
    const total = body.results_count;
    env.log("page", { site: "lacartedescolocs", path, batch: batch + 1, cards: results.length, done, total });
    if (!results.length || done || (Number.isInteger(total) && offset >= total)) break;
  }
  return out;
}

export const lacartedescolocs: Connector = {
  name: "lacartedescolocs",
  label: "La Carte des Colocs",
  async discover(env: Env, query: SearchQuery): Promise<ListingData[]> {
    const out = new Map<string, ListingData>();
    for (const path of cityPaths(query)) {
      try {
        for (const item of await readPath(env, path, query)) out.set(item.source_id, item);
      } catch (exc) {
        if (!(exc instanceof ConnectorError) || exc.kind !== "notfound") throw exc;
        env.log("no_city_page", { site: "lacartedescolocs", path });
      }
    }
    return [...out.values()];
  },
};
