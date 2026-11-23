/** Crawl-depth rules shared by the connectors (port of `backend/rent/connectors/base.py`, regle.md §3). */
import type { Env, ListingData } from "./types";

/** An anti-bot challenge page (Cloudflare "Just a moment..."), not the page asked for and not a real rate limit. */
export function isChallenge(status: number, text: string): boolean {
  return [403, 429, 503].includes(status) && (text.slice(0, 3000).includes("Just a moment") || text.includes("challenge-platform"));
}

/** Half the page or more is listings never stored. Only a fallback for the very first crawl of a list. */
export function mostlyNew(items: ListingData[], known: Set<string>): boolean {
  if (!items.length) return false;
  return 2 * items.filter((i) => !known.has(i.source_id)).length >= items.length;
}

/** A list sorted newest first by the platform's own date: this page already goes back before `since`. */
export function olderThan(dates: (string | null)[], since: Date | null): boolean {
  const known = dates.filter((d): d is string => d !== null).map((d) => Date.parse(d));
  return since !== null && known.length > 0 && Math.min(...known) < since.getTime();
}

/** A list without dates (PAP): true once this page holds `run` listings that were next to each other, in the same
 *  order, in the previous crawl's list. Promoted cards and gaps of a listing or two are tolerated. */
export function reachedPrevious(ids: string[], previous: string[], run = 3): boolean {
  const counts = new Map<string, number>();
  for (const sid of previous) counts.set(sid, (counts.get(sid) || 0) + 1);
  const pos = new Map<string, number>();
  previous.forEach((sid, i) => { if (counts.get(sid) === 1) pos.set(sid, i); });
  let chain = 0;
  let last: number | null = null;
  for (const sid of ids) {
    const p = pos.get(sid);
    if (p === undefined) continue;
    chain = last !== null && p - last > 0 && p - last <= 3 ? chain + 1 : 1;
    last = p;
    if (chain >= run) return true;
  }
  return false;
}

/** A pause of `min`..`max` seconds, like a person reading a page. */
export function pause(env: Env, min: number, max: number): Promise<void> {
  return env.sleep((min + env.random() * (max - min)) * 1000);
}

export function jsonOf(text: string): any {
  try {
    return JSON.parse(text);
  } catch {
    return undefined;
  }
}
