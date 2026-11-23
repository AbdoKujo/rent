/**
 * Lokaviz (the Crous' listings from private landlords), port of `backend/rent/connectors/lokaviz.py`.
 * Behind Anubis (a proof-of-work page). The Python edition solves it with a headless Chromium; here the user's own
 * browser solves it by itself when the site is opened in a tab (`env.passChallenge`).
 */
import { childElements, parentWithTag, parseHtml, textOf } from "../html";
import { cleanText, findPostalCode, furnishedFromText, parisDatetime, parseFrDate, parseNumber, splitlines } from "../parsing";
import { ConnectorError, listing, type Connector, type Env, type ListingData, type SearchQuery } from "../types";

export const BASE = "https://www.lokaviz.fr";
const COMMUNES: Record<string, [string, string]> = {
  paris: ["18181", "Paris (75)"], creteil: ["18992", "Créteil (94)"], versailles: ["19301", "Versailles (78)"],
};

function typeOf(label: string): string {
  const t = label.toLowerCase();
  if (t.includes("coloc")) return "coloc";
  if (t.includes("chambre")) return "room";
  if (t.includes("studio") || /\bt1/.test(t)) return "studio";
  if (t.includes("maison")) return "house";
  return "apartment";
}

export function parseSearch(html: string): ListingData[] {
  const doc = parseHtml(html);
  const out: ListingData[] = [];
  const seen = new Set<string>();
  for (const a of doc.querySelectorAll("a[href*='logement_id:']")) {
    const href = a.getAttribute("href") || "";
    const m = /logement_id:(\d+)/.exec(href);
    if (!m || seen.has(m[1])) continue;
    const li = parentWithTag(a, "li");
    const content = li ? li.querySelector(".liste_annonces_content") : null;
    if (!li || !content) continue; // links in side boxes / carousels, not result cards
    seen.add(m[1]);
    const typeLabel = cleanText(textOf(content.querySelector(".type .surface") || a, " "));
    const sup = content.querySelector(".superficie");
    const surface = parseNumber(sup ? textOf(sup, " ") : null);
    const left = content.querySelector(".left");
    let features = "";
    for (const p of left ? childElements(left, "p") : []) {
      if (!(p.getAttribute("class") || "").trim()) {
        features = cleanText(textOf(p, " "));
        break;
      }
    }
    const addresses = content.querySelectorAll("p.adresse")
      .filter((p) => cleanText(textOf(p, " ")))
      .map((p) => cleanText(textOf(p, "\n")));
    const address = addresses[0] || "";
    const availEl = left ? left.querySelector("p.date") : null;
    const dates = cleanText(availEl ? textOf(availEl, " ") : "").match(/\d{2}\/\d{2}\/\d{4}/g) || [];
    const rentEl = content.querySelector(".loyer");
    const chargesEl = content.querySelector(".charges");
    const indicator = content.querySelector("#curseur_prix img[src*='actif']");
    const refEl = li.querySelector(".visu_photo .ref");
    const pubEl = li.querySelector(".visu_photo .date strong");
    const img = li.querySelector("td.photos img");
    let ratio: number | null = null;
    if (indicator) {
      const pr = /(\d+\.\d+)/.exec(indicator.getAttribute("alt") || "");
      ratio = pr ? Number(pr[1]) : null;
    }
    const lines = address ? splitlines(address) : [];
    const title = `${typeLabel} ${surface ? Math.trunc(surface) : ""} m² — ${lines.length ? lines[lines.length - 1] : ""}`
      .replace(/ {2}/g, " ").replace(/^[ —]+|[ —]+$/g, "");
    const pub = pubEl ? parseFrDate(textOf(pubEl, " ")) : null;
    const src = img?.getAttribute("src");
    out.push(listing({
      source: "lokaviz",
      source_id: m[1],
      url: BASE + href.split("?")[0],
      title,
      description: features,
      listing_type: typeOf(typeLabel),
      price: rentEl ? parseNumber(textOf(rentEl, " ")) : null,
      charges: chargesEl ? parseNumber(textOf(chargesEl, " ")) : null,
      charges_included: true,
      surface,
      furnished: furnishedFromText(features),
      city: address.toLowerCase().includes("paris") ? "Paris" : null,
      postal_code: findPostalCode(address),
      address: address.replace(/\n/g, ", ") || null,
      available_from: dates.length ? parseFrDate(dates[0]) : null,
      available_to: dates.length > 1 ? parseFrDate(dates[1]) : null,
      published_at: pubEl ? parisDatetime(pub ?? "None") : null,
      owner_type: "private",
      images: src ? [BASE + src.split("?")[0].replace("/169_113/", "/")] : [],
      extra: {
        reference: refEl ? cleanText(textOf(refEl, " ")).replace("Ref.", "").trim() : null,
        type_label: typeLabel,
        price_vs_sector_avg: ratio,
        price_indicator: indicator ? indicator.getAttribute("title") ?? null : null,
      },
      raw: { href },
    }));
  }
  return out;
}

export function buildUrl(query: SearchQuery): string {
  if (query.override.url) return query.override.url;
  const commune = COMMUNES[query.city.toLowerCase()];
  if (!commune) throw new ConnectorError(`Lokaviz: unknown commune ${query.city}; paste a Lokaviz search URL`, "unsupported");
  const [cid, label] = commune;
  return `${BASE}/rechercher-un-logement/fiche-logement/affichage:liste/order:parution%20desc`
    + `?bcomm=1&commune_id=${cid}&comm=${encodeURIComponent(label)}`;
}

export function isAnubis(text: string): boolean {
  const head = text.slice(0, 4000).toLowerCase();
  return head.includes("anubis") && ["not a bot", "pas un robot", "oh non", "anubis_challenge"].some((w) => head.includes(w));
}

async function get(env: Env, url: string): Promise<string> {
  let status = 0;
  for (let attempt = 0; attempt < 2; attempt++) {
    const r = await env.fetch(url);
    status = r.status;
    if (r.status === 200 && !isAnubis(r.text)) return r.text;
    env.log("challenge", { site: "lokaviz", status: r.status, anubis: isAnubis(r.text) });
    if (attempt === 0 && !(env.passChallenge && (await env.passChallenge(BASE + "/")))) break;
  }
  throw new ConnectorError(`Lokaviz still blocked (HTTP ${status})`, "blocked");
}

export const lokaviz: Connector = {
  name: "lokaviz",
  label: "Lokaviz (Crous, particuliers)",
  async discover(env: Env, query: SearchQuery): Promise<ListingData[]> {
    const html = await get(env, buildUrl(query));
    const items = parseSearch(html);
    if (!items.length && !html.includes("liste_annonces") && !html.toLowerCase().includes("aucun")) {
      throw new ConnectorError("Lokaviz: no listing found in page (layout changed?)", "schema");
    }
    return items;
  },
};
