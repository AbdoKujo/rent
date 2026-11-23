/**
 * The engine's core types. Plain TypeScript with no browser API, so the same code runs in the extension today and in a
 * mobile app later: everything that touches the outside world (network, storage, time, tabs) comes through `Env`.
 * Field names follow the Python edition (`backend/rent/connectors/base.py`) and the dashboard's types.
 */

export interface ListingData {
  source: string;
  source_id: string;
  url: string;
  title: string;
  description: string;
  /** apartment | studio | house | room | coloc | sublet | residence | other */
  listing_type: string;
  /** monthly total including charges when known */
  price: number | null;
  charges: number | null;
  charges_included: boolean | null;
  deposit: number | null;
  agency_fees: number | null;
  surface: number | null;
  rooms: number | null;
  bedrooms: number | null;
  furnished: boolean | null;
  housemates: number | null;
  city: string | null;
  postal_code: string | null;
  address: string | null;
  lat: number | null;
  lon: number | null;
  /** YYYY-MM-DD */
  available_from: string | null;
  available_to: string | null;
  /** UTC, YYYY-MM-DDTHH:MM:SSZ */
  published_at: string | null;
  owner_type: string | null;
  owner_name: string | null;
  phone: string | null;
  images: string[];
  dpe: string | null;
  building_year: number | null;
  extra: Record<string, unknown>;
  raw?: unknown;
}

export function listing(init: Partial<ListingData> & Pick<ListingData, "source" | "source_id" | "url">): ListingData {
  return {
    title: "", description: "", listing_type: "apartment", price: null, charges: null, charges_included: null,
    deposit: null, agency_fees: null, surface: null, rooms: null, bedrooms: null, furnished: null, housemates: null,
    city: null, postal_code: null, address: null, lat: null, lon: null, available_from: null, available_to: null,
    published_at: null, owner_type: null, owner_name: null, phone: null, images: [], dpe: null, building_year: null,
    extra: {},
    ...init,
  };
}

export interface Commune {
  code?: string;
  name?: string;
  postal_codes?: string[];
  /** [lon, lat] */
  center?: [number, number];
  dep?: string;
}

export interface Bbox {
  lat_min: number;
  lat_max: number;
  lon_min: number;
  lon_max: number;
}

/** What a connector searches for: the broad query of a crawl plan (each search's own limits apply in matching). */
export interface SearchQuery {
  kind: string;
  city: string;
  postal_codes: string[];
  communes: Commune[];
  zones: { name?: string; ring: [number, number][] }[];
  bbox: Bbox | null;
  max_rent: number | null;
  min_surface: number | null;
  /** a platform's own search URL / path / filters, or precomputed places */
  override: Record<string, any>;
  /** ids of this platform's listings already stored (first crawl of a list only, see `mostlyNew`) */
  known: Set<string>;
  /** read back to here: the start of the last complete crawl, minus a margin (null = never) */
  since: Date | null;
  /** set by a connector that kept what it had read when a deeper page failed: the crawl is not caught up */
  incomplete: boolean;
}

export function searchQuery(init: Partial<SearchQuery> = {}): SearchQuery {
  return {
    kind: "solo_apartment", city: "Paris", postal_codes: [], communes: [], zones: [], bbox: null, max_rent: null,
    min_surface: null, override: {}, known: new Set(), since: null, incomplete: false,
    ...init,
  };
}

/** kind: network | offline | blocked | schema | auth | unsupported | notfound */
export class ConnectorError extends Error {
  constructor(message: string, public kind: string = "network") {
    super(message);
    this.name = "ConnectorError";
  }
}

export interface HttpRequest {
  method?: "GET" | "POST";
  headers?: Record<string, string>;
  body?: string;
  /** The website page this request is sent from when the site itself sends it (its Referer, and its Origin for a
   *  POST): a browser's fetch can't set those headers, the runtime does (the extension: declarativeNetRequest). */
  referrer?: string;
}

export interface HttpResponse {
  status: number;
  text: string;
  url: string;
}

/** A small persistent key/value store (extension storage, a mobile app's storage, a Map in tests). */
export interface KeyValue {
  get<T>(key: string): Promise<T | undefined>;
  set(key: string, value: unknown): Promise<void>;
}

export interface Env {
  /** One HTTP request. Throws ConnectorError("offline") when there is no internet at all. */
  fetch(url: string, init?: HttpRequest): Promise<HttpResponse>;
  sleep(ms: number): Promise<void>;
  random(): number;
  now(): Date;
  store: KeyValue;
  log(event: string, data?: Record<string, unknown>): void;
  /** The site answered an anti-bot page (Cloudflare, Anubis): let the real browser pass it (open it in a tab).
   *  True when it was passed. Not every runtime can: then undefined, and the connector reports "blocked". */
  passChallenge?(site: string): Promise<boolean>;
}

export interface Connector {
  name: string;
  label: string;
  discover(env: Env, query: SearchQuery): Promise<ListingData[]>;
}
