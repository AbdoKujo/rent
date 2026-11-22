// Feed filters: one object, serialised in the URL (shareable, back-button friendly).

export interface FeedFilters {
  profile_id: number | null;
  view: "passed" | "nearly" | "favorite" | "all";
  sort: "newest" | "score" | "price" | "price_m2" | "surface" | "published";
  q: string;
  sources: string[];
  min_price: number | null;
  max_price: number | null;
  min_surface: number | null;
  max_surface: number | null;
  min_rooms: number | null;
  min_bedrooms: number | null;
  types: string[];
  furnished: "" | "yes" | "no";
  owner: string[];
  dpe_max: string;
  published_hours: number | null;
  available_by: string;
  max_scam: number | null;
  rent_cap: "" | "ok" | "not_over";
  max_commute: number | null;
  has_photos: boolean;
  has_phone: boolean;
  postal_codes: string[];
  precision: string[];
  with_application: "" | "yes" | "no";
}

export const DEFAULT_FILTERS: FeedFilters = {
  profile_id: null, view: "passed", sort: "newest", q: "", sources: [], min_price: null, max_price: null,
  min_surface: null, max_surface: null, min_rooms: null, min_bedrooms: null, types: [], furnished: "", owner: [],
  dpe_max: "", published_hours: null, available_by: "", max_scam: null, rent_cap: "", max_commute: null,
  has_photos: false, has_phone: false, postal_codes: [], precision: [], with_application: "",
};

const NUM: (keyof FeedFilters)[] = ["profile_id", "min_price", "max_price", "min_surface", "max_surface", "min_rooms", "min_bedrooms", "published_hours", "max_scam", "max_commute"];
const LIST: (keyof FeedFilters)[] = ["sources", "types", "owner", "postal_codes", "precision"];
const BOOL: (keyof FeedFilters)[] = ["has_photos", "has_phone"];

export function fromParams(sp: URLSearchParams): FeedFilters {
  const f: Record<string, unknown> = { ...DEFAULT_FILTERS };
  for (const key of Object.keys(DEFAULT_FILTERS) as (keyof FeedFilters)[]) {
    const raw = sp.get(key);
    if (raw == null) continue;
    if (NUM.includes(key)) f[key] = raw === "" ? null : Number(raw);
    else if (LIST.includes(key)) f[key] = raw.split(",").filter(Boolean);
    else if (BOOL.includes(key)) f[key] = raw === "1";
    else f[key] = raw;
  }
  return f as unknown as FeedFilters;
}

export function toParams(f: FeedFilters, keep?: URLSearchParams): URLSearchParams {
  const sp = new URLSearchParams();
  keep?.forEach((v, k) => { if (k === "listing" || k === "mode") sp.set(k, v); });
  for (const key of Object.keys(DEFAULT_FILTERS) as (keyof FeedFilters)[]) {
    const v = f[key], d = DEFAULT_FILTERS[key];
    if (JSON.stringify(v) === JSON.stringify(d)) continue;
    sp.set(key, Array.isArray(v) ? v.join(",") : typeof v === "boolean" ? (v ? "1" : "0") : String(v ?? ""));
  }
  return sp;
}

/** Parameters for /api/listings and /api/listings/map. */
export function apiParams(f: FeedFilters, bbox: number[] | null): Record<string, unknown> {
  return {
    profile_id: f.profile_id ?? undefined,
    matched: f.view === "all" ? "all" : f.view === "nearly" ? "nearly" : "passed",
    status: f.view === "favorite" ? "favorite" : undefined,
    q: f.q || undefined,
    source: f.sources.join(",") || undefined,
    min_price: f.min_price ?? undefined, max_price: f.max_price ?? undefined,
    min_surface: f.min_surface ?? undefined, max_surface: f.max_surface ?? undefined,
    min_rooms: f.min_rooms ?? undefined, min_bedrooms: f.min_bedrooms ?? undefined,
    types: f.types.join(",") || undefined,
    furnished: f.furnished || undefined,
    owner: f.owner.join(",") || undefined,
    dpe_max: f.dpe_max || undefined,
    published_hours: f.published_hours ?? undefined,
    available_by: f.available_by || undefined,
    max_scam: f.max_scam ?? undefined,
    rent_cap: f.rent_cap || undefined,
    max_commute: f.max_commute ?? undefined,
    has_photos: f.has_photos || undefined,
    has_phone: f.has_phone || undefined,
    postal_codes: f.postal_codes.join(",") || undefined,
    precision: f.precision.join(",") || undefined,
    with_application: f.with_application || undefined,
    bbox: bbox ? bbox.map((x) => x.toFixed(5)).join(",") : undefined,
  };
}

export const TYPE_LABELS: Record<string, string> = {
  studio: "Studio", apartment: "Apartment", house: "House", room: "Room", coloc: "Flatshare", sublet: "Sublet", residence: "Student residence",
};
export const OWNER_LABELS: Record<string, string> = { private: "Private landlord", pro: "Agency", crous: "Crous" };
export const PRECISION_LABELS: Record<string, string> = { exact: "Exact address", street: "Street", area: "Area only" };
export const FRESH = [{ h: 1, label: "1 h" }, { h: 6, label: "6 h" }, { h: 24, label: "24 h" }, { h: 72, label: "3 days" }, { h: 168, label: "7 days" }];

const arrLabel = (pc: string) => { const n = pc === "75116" ? 16 : parseInt(pc.slice(3), 10); return `${n}${n === 1 ? "er" : "e"}`; };

/** Human chips for the active-filter bar. Each comes with how to clear it. */
export function activeChips(f: FeedFilters): { key: string; label: string; clear: Partial<FeedFilters> }[] {
  const out: { key: string; label: string; clear: Partial<FeedFilters> }[] = [];
  const range = (a: number | null, b: number | null, unit: string) => (a != null && b != null ? `${a}–${b} ${unit}` : a != null ? `≥ ${a} ${unit}` : `≤ ${b} ${unit}`);
  if (f.min_price != null || f.max_price != null) out.push({ key: "price", label: range(f.min_price, f.max_price, "€"), clear: { min_price: null, max_price: null } });
  if (f.min_surface != null || f.max_surface != null) out.push({ key: "surface", label: range(f.min_surface, f.max_surface, "m²"), clear: { min_surface: null, max_surface: null } });
  if (f.min_rooms) out.push({ key: "rooms", label: `${f.min_rooms}+ rooms`, clear: { min_rooms: null } });
  if (f.min_bedrooms) out.push({ key: "bedrooms", label: `${f.min_bedrooms}+ bedrooms`, clear: { min_bedrooms: null } });
  if (f.types.length) out.push({ key: "types", label: f.types.map((t) => TYPE_LABELS[t] || t).join(", "), clear: { types: [] } });
  if (f.furnished) out.push({ key: "furnished", label: f.furnished === "yes" ? "Furnished" : "Unfurnished", clear: { furnished: "" } });
  if (f.postal_codes.length) out.push({ key: "where", label: f.postal_codes.filter((p) => p !== "75116").map((p) => (p.startsWith("750") ? arrLabel(p) : p)).join(", "), clear: { postal_codes: [] } });
  if (f.owner.length) out.push({ key: "owner", label: f.owner.map((o) => OWNER_LABELS[o]).join(", "), clear: { owner: [] } });
  if (f.dpe_max) out.push({ key: "dpe", label: `DPE ≤ ${f.dpe_max}`, clear: { dpe_max: "" } });
  if (f.published_hours) out.push({ key: "fresh", label: `< ${FRESH.find((x) => x.h === f.published_hours)?.label || `${f.published_hours} h`}`, clear: { published_hours: null } });
  if (f.available_by) out.push({ key: "avail", label: `free by ${new Date(f.available_by).toLocaleDateString("fr-FR")}`, clear: { available_by: "" } });
  if (f.max_scam != null) out.push({ key: "scam", label: "Hide scam risk", clear: { max_scam: null } });
  if (f.rent_cap) out.push({ key: "cap", label: f.rent_cap === "ok" ? "Within rent cap" : "Not over cap", clear: { rent_cap: "" } });
  if (f.max_commute) out.push({ key: "commute", label: `≤ ${f.max_commute} min commute`, clear: { max_commute: null } });
  if (f.has_photos) out.push({ key: "photos", label: "With photos", clear: { has_photos: false } });
  if (f.has_phone) out.push({ key: "phone", label: "With phone", clear: { has_phone: false } });
  if (f.precision.length) out.push({ key: "precision", label: f.precision.map((p) => PRECISION_LABELS[p]).join(", "), clear: { precision: [] } });
  if (f.with_application) out.push({ key: "app", label: f.with_application === "yes" ? "Applied" : "Not applied yet", clear: { with_application: "" } });
  if (f.q) out.push({ key: "q", label: `“${f.q}”`, clear: { q: "" } });
  return out;
}
