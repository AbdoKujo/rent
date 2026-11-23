/**
 * PAP, port of `backend/rent/connectors/pap.py`. Server-rendered HTML.
 * ONE query for every kind of search: `locations-appartement-…` (studios, flats and "colocation-…" cards), the widest
 * budget, Paris (g439) + the communes as PAP place ids (asked once from PAP's search box, kept in the store).
 * Cards have no date: a crawl reads down to where the previous complete crawl's list starts again (`reachedPrevious`).
 */
import { isChallenge, jsonOf, mostlyNew, pause, reachedPrevious } from "../base";
import { parseHtml, rawTextOf, textOf } from "../html";
import {
  capitalize, cleanText, findPostalCode, furnishedFromText, nameKey, parisDatetime, parseFrDate, parseIntFr,
  parseNumber, slugify,
} from "../parsing";
import { ConnectorError, listing, type Commune, type Connector, type Env, type ListingData, type SearchQuery } from "../types";
import he from "he";

export const BASE = "https://www.pap.fr";
const ID_RE = /-r(\d{6,})/;
const NOT_HOUSING = ["garage", "parking", "bureau", "local", "terrain", "boutique", "commerce", "cave", "entrepot"];
const PARIS: [number, string] = [439, "paris-75"];
export const MAX_PAGES = 12;
const ORDERS_KEY = "pap:orders";
const PLACES_KEY = "pap:places";

export function listingTypeFromSlug(href: string, rooms: number | null): string {
  const slug = href.split("/").pop() || "";
  if (slug.startsWith("colocation")) return "coloc";
  if (slug.startsWith("chambre")) return "room";
  if (slug.startsWith("maison")) return "house";
  if (slug.startsWith("divers")) return "other";
  if (slug.startsWith("studio") || rooms === 1) return "studio";
  return "apartment";
}

function tags(values: string[]): { rooms?: number | null; bedrooms?: number | null; surface?: number | null } {
  const out: { rooms?: number | null; bedrooms?: number | null; surface?: number | null } = {};
  for (const v of values) {
    const t = cleanText(v).toLowerCase();
    if (t.includes("pièce") || t.includes("piece")) out.rooms = parseIntFr(t);
    else if (t.includes("chambre")) out.bedrooms = parseIntFr(t);
    else if (t.includes("m²") || t.includes("m2")) out.surface = parseNumber(t);
  }
  return out;
}

export function parseSearch(html: string): ListingData[] {
  const doc = parseHtml(html);
  const out: ListingData[] = [];
  const seen = new Set<string>();
  for (const card of doc.querySelectorAll(".search-list-item-alt")) {
    const link = card.querySelector("a.item-title") || card.querySelector("a[href^='/annonces/']");
    const href = link?.getAttribute("href");
    if (!link || !href) continue;
    const m = ID_RE.exec(href);
    if (!m || seen.has(m[1])) continue;
    const slug = href.split("/").pop() || "";
    if (NOT_HOUSING.some((x) => slug.startsWith(x))) continue;
    seen.add(m[1]);
    const priceEl = card.querySelector(".item-price");
    const locEl = link.querySelector(".h1");
    const t = tags(card.querySelectorAll(".item-tags li").map((li) => textOf(li, " ")));
    const descEl = card.querySelector(".item-description");
    const img = card.querySelector("img");
    const location = locEl ? cleanText(textOf(locEl, " ")) : "";
    const description = descEl ? cleanText(textOf(descEl, " ")) : "";
    const src = img?.getAttribute("src") || "";
    out.push(listing({
      source: "pap",
      source_id: m[1],
      url: BASE + href,
      title: `${capitalize(slug.split("-")[0])} ${location}`.trim(),
      description,
      listing_type: listingTypeFromSlug(href, t.rooms ?? null),
      price: priceEl ? parseNumber(textOf(priceEl, " ")) : null,
      surface: t.surface ?? null,
      rooms: t.rooms ?? null,
      bedrooms: t.bedrooms ?? null,
      furnished: furnishedFromText(description),
      city: location.replace(/\s*\(.*/, "") || null,
      postal_code: findPostalCode(location, href),
      address: location || null,
      owner_type: "private",
      images: src.startsWith("http") ? [src] : [],
      raw: { href, location },
    }));
  }
  return out;
}

export function parseDetail(html: string, url: string): ListingData | null {
  const doc = parseHtml(html);
  const m = ID_RE.exec(url);
  const h1 = doc.querySelector("h1.item-title");
  if (!m || !h1) return null;
  const priceEl = h1.querySelector(".item-price");
  const price = priceEl ? parseNumber(textOf(priceEl, " ")) : null;
  if (priceEl) priceEl.remove();
  const title = cleanText(textOf(h1, " "));
  let product: any = {};
  for (const script of doc.querySelectorAll("script[type='application/ld+json']")) {
    const data = jsonOf(rawTextOf(script));
    if (data && typeof data === "object" && !Array.isArray(data) && data["@type"] === "Product") product = data;
  }
  const descBlock = doc.querySelector(".item-description");
  const locEl = descBlock ? descBlock.querySelector("h2") : null;
  const location = locEl ? cleanText(textOf(locEl, " ")) : "";
  const t = tags(descBlock ? descBlock.querySelectorAll(".item-tags li").map((li) => textOf(li, " ")) : []);
  let description = cleanText(product.description || "");
  if (!description && descBlock) {
    const p = descBlock.querySelector(".margin-bottom-30 p");
    description = p ? cleanText(textOf(p, "\n")) : "";
  }
  const dateEl = doc.querySelector(".item-date");
  let published: string | null = null;
  if (dateEl) {
    const dm = /Publi[ée] le (.+)$/.exec(cleanText(textOf(dateEl, " ")));
    if (dm) published = parisDatetime(parseFrDate(dm[1]) || "");
  }
  let images = product.image || [];
  if (typeof images === "string") images = [images];
  const href = url.replace(BASE, "");
  const fromTitle = furnishedFromText(title);
  return listing({
    source: "pap",
    source_id: m[1],
    url,
    title: cleanText(product.name) || title,
    description,
    listing_type: listingTypeFromSlug(href, t.rooms ?? null),
    price,
    surface: t.surface ?? null,
    rooms: t.rooms ?? null,
    bedrooms: t.bedrooms ?? null,
    furnished: fromTitle !== null ? fromTitle : furnishedFromText(description),
    city: location.replace(/\s*\(.*/, "") || null,
    postal_code: findPostalCode(location, title, url),
    address: location || null,
    published_at: published,
    owner_type: "private",
    images: images.slice(0, 10),
    raw: { title, product },
  });
}

/** How many listings the search holds (its data says the truth, the page says "200 annonces" at most). */
export function totalOf(text: string): number | null {
  const m = /data-infinite-scroll="([^"]+)"/.exec(text);
  if (!m) return null;
  const data = jsonOf(he.decode(m[1]));
  const total = data?.piano?.annonces_total;
  const n = typeof total === "string" ? Number(total) : total;
  return typeof n === "number" && Number.isFinite(n) ? Math.trunc(n) : null;
}

/** PAP's place for a commune: same name, and one of its postcodes ("Clichy (92110)", not "Clichy-sous-Bois"). */
export function pickPlace(found: any[], commune: Commune): any | null {
  const want = nameKey(commune.name || "");
  const codes = new Set(commune.postal_codes || []);
  for (const f of found) {
    const m = /^(.*?)\s*\((\d{5})\)\s*$/.exec(f?.name || "");
    if (m && nameKey(m[1]) === want && (!codes.size || codes.has(m[2]))) return f;
  }
  return null;
}

export function buildUrl(query: SearchQuery, places: [number, string][] | null): string {
  if (query.override.url) return query.override.url;
  const list = places && places.length ? places : [PARIS];
  const geo = `${list[0][1]}-` + list.map(([id]) => `g${id}`).join("");
  let url = `${BASE}/annonce/locations-appartement-${geo}`;
  if (query.max_rent) url += `-jusqu-a-${Math.trunc(query.max_rent)}-euros`;
  return url;
}

function blocked(status: number, text: string): ConnectorError {
  if (isChallenge(status, text)) return new ConnectorError(`PAP: Cloudflare challenge page (HTTP ${status})`, "blocked");
  return new ConnectorError(`PAP HTTP ${status}`, "blocked");
}

/** A GET from the real browser. A challenge page: let the browser pass it in a tab once, then ask again. */
async function browserGet(env: Env, url: string): Promise<{ status: number; text: string; url: string }> {
  let r = await env.fetch(url);
  if (isChallenge(r.status, r.text)) {
    env.log("challenge", { site: "pap", status: r.status });
    if (env.passChallenge && (await env.passChallenge(BASE + "/"))) r = await env.fetch(url);
  }
  return r;
}

async function placeOf(env: Env, commune: Commune, cache: Record<string, any>): Promise<any | null> {
  const code = commune.code || commune.name || "";
  if (code in cache) return cache[code];
  const r = await browserGet(env, `${BASE}/json/ac-geo?q=${encodeURIComponent(commune.name || "")}`);
  if (r.status !== 200) {
    throw new ConnectorError(`PAP place lookup HTTP ${r.status}`, [403, 429, 503].includes(r.status) ? "blocked" : "network");
  }
  const found = jsonOf(r.text);
  if (found === undefined) throw new ConnectorError("PAP place lookup: not JSON (challenge page?)", "blocked");
  const list = Array.isArray(found) ? found : [];
  env.log("pap_place", { commune: commune.name, proposed: list.map((f: any) => f?.name).slice(0, 10) });
  const hit = pickPlace(list, commune);
  cache[code] = hit ? { id: Number(hit.id), slug: slugify(hit.name || "") } : null;
  await env.store.set(PLACES_KEY, cache);
  return cache[code];
}

export async function placesFor(env: Env, query: SearchQuery): Promise<[number, string][]> {
  const paris = query.postal_codes.some((pc) => pc.startsWith("75")) || (!query.communes.length && query.city.toLowerCase() === "paris");
  const places: [number, string][] = paris ? [PARIS] : [];
  const cache = { ...((await env.store.get<Record<string, any>>(PLACES_KEY)) || {}), ...(query.override.pap_places || {}) };
  let failed: ConnectorError | null = null;
  for (const commune of query.communes) {
    const asked = !((commune.code || commune.name || "") in cache);
    try {
      const place = await placeOf(env, commune, cache);
      if (place && !places.some(([id]) => id === place.id)) places.push([place.id, place.slug]);
    } catch (exc) {
      if (!(exc instanceof ConnectorError)) throw exc;
      env.log("pap_place_failed", { commune: commune.name, error: exc.message });
      failed = exc;
    } finally {
      if (asked) await pause(env, 1, 2);
    }
  }
  if (!places.length) throw failed || new ConnectorError(`PAP: no place for ${query.city}`, "unsupported");
  return places.sort((a, b) => a[0] - b[0]); // PAP's own order: no redirect on every page
}

export const pap: Connector = {
  name: "pap",
  label: "PAP",
  async discover(env: Env, query: SearchQuery): Promise<ListingData[]> {
    const url = buildUrl(query, query.override.url ? null : await placesFor(env, query));
    const orders = (await env.store.get<Record<string, string[]>>(ORDERS_KEY)) || {};
    const previous = orders[url];
    const out: ListingData[] = [];
    const order: string[] = [];
    const seen = new Set(query.known);
    const returned = new Set<string>();
    for (let page = 1; page <= MAX_PAGES; page++) {
      const pageUrl = page === 1 ? url : `${url}-${page}`;
      if (page > 1) await pause(env, 1.5, 3);
      let status = 0;
      let text = "";
      try {
        ({ status, text } = await browserGet(env, pageUrl));
      } catch (exc) {
        if (!out.length) throw exc;
      }
      if ([0, 403, 429, 503].includes(status)) {
        if (out.length) { // keep what was read, but this crawl is not caught up
          env.log("partial", { site: "pap", page, status, kept: out.length });
          query.incomplete = true;
          break;
        }
        throw blocked(status, text);
      }
      if (status === 404 && page > 1) break;
      if (status !== 200) throw new ConnectorError(`PAP HTTP ${status}`, "network");
      const items = parseSearch(text);
      if (page === 1 && !items.length && !text.includes("search-list-item")) {
        throw new ConnectorError("PAP: no listing cards found (layout changed or challenge page)", "schema");
      }
      const ids = items.map((i) => i.source_id);
      const done = previous ? reachedPrevious(ids, previous) : !mostlyNew(items, seen);
      out.push(...items.filter((i) => !returned.has(i.source_id)));
      order.push(...ids);
      ids.forEach((id) => { returned.add(id); seen.add(id); });
      const total = totalOf(text);
      env.log("page", { site: "pap", page, cards: items.length, done, total });
      if (!items.length || done || (total !== null && returned.size >= total)) break;
    }
    if (!query.incomplete) { // below what we read, the previous list is still in place
      const mine = new Set(order);
      orders[url] = [...order, ...(previous || []).filter((sid) => !mine.has(sid))].slice(0, 600);
      await env.store.set(ORDERS_KEY, orders);
    }
    return out;
  },
};
