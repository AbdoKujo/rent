/**
 * Crous (trouverunlogement.lescrous.fr), port of `backend/rent/connectors/crous.py`.
 * The site's own JSON API: GET /api/fr/tools (active campaigns), POST /api/fr/search/{tool} (a bounding box).
 * Never hard-code the tool id (an expired one answers an empty list); an unexpected schema is an error, never "0".
 */
import { cleanText, findPostalCode, stripTags } from "../parsing";
import { ConnectorError, listing, type Bbox, type Connector, type Env, type ListingData, type SearchQuery } from "../types";

export const BASE = "https://trouverunlogement.lescrous.fr";
export const PARIS_BBOX: Bbox = { lat_min: 48.8, lat_max: 48.91, lon_min: 2.22, lon_max: 2.47 };

/** Python f"{x}" of a value read with dict.get(key, default): a key present with null prints "None". */
function pyStr(obj: any, key: string, fallback = ""): string {
  if (!obj || !(key in obj)) return fallback;
  const v = obj[key];
  return v === null || v === undefined ? "None" : String(v);
}

function rentOf(item: any, kind: string): [number | null, Record<string, number>] {
  const modes: Record<string, number> = {};
  for (const mode of item.occupationModes || []) {
    const rent = (mode || {}).rent || {};
    const value = rent.min !== null && rent.min !== undefined ? rent.min : rent.max;
    if (value !== null && value !== undefined) modes[mode.type ?? "?"] = value / 100;
  }
  const values = Object.values(modes);
  if (!values.length) return [null, modes];
  const preferred = kind === "room_in_coloc" ? "house_sharing" : "alone";
  return [preferred in modes ? modes[preferred] : Math.min(...values), modes];
}

export function parseItem(item: any, toolId: number, kind = "solo_apartment"): ListingData {
  if (item.id === undefined) throw new ConnectorError("unexpected Crous schema: no id", "schema");
  const accId = item.id;
  const residence = item.residence || {};
  const loc = residence.location || {};
  const address = cleanText(residence.address);
  const [price, modes] = rentOf(item, kind);
  const area = item.area || {};
  const medias = [...(item.medias || []), ...(residence.medias || [])].map((m: any) => m.src).filter(Boolean);
  const title = cleanText(item.label) || "Logement Crous";
  const resLabel = cleanText(residence.label);
  const transports = (residence.publicTransports || []).map((t: any) =>
    cleanText(`${pyStr(t.publicTransport || {}, "name")} ${pyStr(t, "description")}`));
  const booking = ((item.bookingData || {}).amount || 0) / 100;
  return listing({
    source: "crous",
    source_id: String(accId),
    url: `${BASE}/tools/${toolId}/accommodations/${accId}`,
    title: resLabel ? `${title} — ${resLabel}` : title,
    description: stripTags(item.description || residence.description || ""),
    listing_type: "residence",
    price,
    charges_included: true,
    surface: area.min || (area.max ?? null),
    rooms: item.roomCount ?? null,
    bedrooms: item.bedroomCount ?? null,
    furnished: true,
    city: null,
    postal_code: findPostalCode(address),
    address,
    lat: loc.lat ?? null,
    lon: loc.lon ?? null,
    owner_type: "crous",
    owner_name: resLabel || null,
    images: medias.slice(0, 8).map((src: string) => `${BASE}/medias/${src}`),
    extra: {
      tool_id: toolId,
      geo_type: "exact",
      occupation_modes: modes,
      booking_fee: booking || null,
      high_demand: item.highDemand ?? null,
      low_stock: item.lowStock ?? null,
      available: item.available ?? null,
      pmr: item.adaptedPmr ?? null,
      equipments: (item.equipments || []).map((e: any) => e.label ?? null),
      transports,
      region: (residence.entity || {}).name ?? null,
      special_conditions: item.specialConditions ?? null,
    },
    raw: item,
  });
}

function failure(what: string, status: number): ConnectorError {
  return new ConnectorError(`${what} HTTP ${status}`, [403, 429].includes(status) ? "blocked" : "network");
}

const JSON_HEADERS = { Accept: "application/json" };

async function activeTools(env: Env): Promise<any[]> {
  const r = await env.fetch(`${BASE}/api/fr/tools`, { headers: JSON_HEADERS });
  if (r.status !== 200) throw failure("tools endpoint", r.status);
  let body: any;
  try {
    body = JSON.parse(r.text);
  } catch {
    throw new ConnectorError("tools endpoint: not JSON", "schema");
  }
  const now = env.now().getTime();
  const tools = (Array.isArray(body) ? body : []).filter((t: any) => t.enabled && !(t.endDate && Date.parse(t.endDate) < now));
  if (!tools.length) throw new ConnectorError("no active Crous search tool (campaign closed?)", "schema");
  return tools;
}

async function search(env: Env, tool: any, bbox: Bbox, pageSize = 200): Promise<any[]> {
  const items: any[] = [];
  for (let page = 1; ; page++) {
    const payload = {
      idTool: tool.id, need_aggregation: false, page, pageSize, sector: null, occupationModes: [],
      location: [{ lon: bbox.lon_min, lat: bbox.lat_max }, { lon: bbox.lon_max, lat: bbox.lat_min }],
      residence: null, precision: 6, equipment: [], price: { max: 10_000_000 },
      toolMechanism: tool.mechanism || "residual",
    };
    const r = await env.fetch(`${BASE}/api/fr/search/${tool.id}`, {
      method: "POST", headers: { ...JSON_HEADERS, "Content-Type": "application/json" }, body: JSON.stringify(payload),
    });
    if (r.status !== 200) throw failure("search", r.status);
    let batch: any[];
    let total: number;
    try {
      const results = JSON.parse(r.text).results;
      batch = results.items;
      total = typeof results.total === "object" && results.total ? results.total.value : results.total ?? 0;
      if (!Array.isArray(batch)) throw new Error("items is not a list");
    } catch (exc) {
      throw new ConnectorError(`unexpected Crous schema: ${exc}`, "schema");
    }
    items.push(...batch);
    if (page * pageSize >= (total || 0) || !batch.length || page >= 5) return items;
  }
}

export const crous: Connector = {
  name: "crous",
  label: "Crous (trouverunlogement)",
  async discover(env: Env, query: SearchQuery): Promise<ListingData[]> {
    const bbox: Bbox = query.override.bbox || query.bbox || PARIS_BBOX;
    const out: ListingData[] = [];
    for (const tool of await activeTools(env)) {
      for (const item of await search(env, tool, bbox)) {
        if (item.available === false || item.inUnavailabilityPeriod) continue;
        const data = parseItem(item, tool.id, query.kind);
        data.extra.tool_name = tool.name ?? null;
        out.push(data);
      }
    }
    return out;
  },
};
