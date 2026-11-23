/**
 * One crawl of one platform: the queries of the crawl plan, read back to the last complete crawl (regle.md §3).
 * The browser edition's counterpart of `worker.run_source` (without the database: what it found is returned, the
 * caller stores it). Runtime-neutral: everything comes through `Env`.
 */
import { CONNECTORS } from "./connectors";
import { ConnectorError, searchQuery, type Env, type ListingData, type SearchQuery } from "./types";

/** A query of the crawl plan, as JSON (Sets and Dates are added here). */
export type PlannedQuery = Partial<Omit<SearchQuery, "known" | "since" | "incomplete">>;

export interface CrawlReport {
  platform: string;
  started_at: string;
  ms: number;
  ok: boolean;
  kind?: string;
  error?: string;
  queries: number;
  found: number;
  new: number;
  incomplete: boolean;
  /** how many listings came from each postcode: WHERE the answers come from, not only how many (regle.md §3) */
  postcodes: Record<string, number>;
  ids: string[];
  sample: { id: string; title: string; price: number | null; postal_code: string | null; published_at: string | null; url: string }[];
}

const KNOWN_CAP = 4000;
/** read back this much before the start of the last complete crawl */
const MARGIN_MS = 3 * 3600_000;

export interface CrawlOptions {
  /** first crawl of a platform (nothing caught up yet): read back this many hours on dated lists. null = as deep as
   *  the connector goes (the Python edition's first crawl). */
  firstSinceHours?: number | null;
}

export async function crawlPlatform(env: Env, platform: string, plan: PlannedQuery[], opts: CrawlOptions = {}): Promise<{ report: CrawlReport; items: ListingData[] }> {
  const connector = CONNECTORS[platform];
  if (!connector) throw new Error(`unknown platform ${platform}`);
  const started = env.now();
  const knownList = (await env.store.get<string[]>(`known:${platform}`)) || [];
  const known = new Set(knownList);
  const caughtUp = await env.store.get<string>(`caught_up:${platform}`);
  const first = opts.firstSinceHours ?? null;
  const since = caughtUp ? new Date(Date.parse(caughtUp) - MARGIN_MS)
    : first !== null ? new Date(started.getTime() - first * 3600_000) : null;
  const items = new Map<string, ListingData>();
  let incomplete = false;
  let failure: unknown = null;
  for (const planned of plan.length ? plan : [{}]) {
    const query = searchQuery({ ...planned, known, since });
    try {
      for (const item of await connector.discover(env, query)) items.set(item.source_id, item);
    } catch (exc) {
      failure = exc;
      break;
    }
    incomplete ||= query.incomplete;
  }
  const list = [...items.values()];
  const fresh = list.filter((i) => !known.has(i.source_id));
  const postcodes: Record<string, number> = {};
  for (const i of list) postcodes[i.postal_code || "?"] = (postcodes[i.postal_code || "?"] || 0) + 1;
  const ok = failure === null;
  if (list.length) {
    const merged = [...knownList.filter((id) => !items.has(id)), ...list.map((i) => i.source_id)];
    await env.store.set(`known:${platform}`, merged.slice(-KNOWN_CAP));
  }
  if (ok && !incomplete) await env.store.set(`caught_up:${platform}`, started.toISOString());
  const report: CrawlReport = {
    platform,
    started_at: started.toISOString(),
    ms: env.now().getTime() - started.getTime(),
    ok,
    ...(ok ? {} : {
      kind: failure instanceof ConnectorError ? failure.kind : "error",
      error: failure instanceof Error ? failure.message : String(failure),
    }),
    queries: plan.length || 1,
    found: list.length,
    new: fresh.length,
    incomplete,
    postcodes,
    ids: list.map((i) => i.source_id),
    sample: fresh.slice(0, 5).map((i) => ({
      id: i.source_id, title: i.title.slice(0, 90), price: i.price, postal_code: i.postal_code,
      published_at: i.published_at, url: i.url,
    })),
  };
  return { report, items: list };
}
