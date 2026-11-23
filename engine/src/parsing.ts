/** Shared parsing helpers for French listings (port of `backend/rent/connectors/parsing.py`). */
import he from "he";

const MONTHS_FR: Record<string, number> = {
  janvier: 1, "février": 2, fevrier: 2, mars: 3, avril: 4, mai: 5, juin: 6, juillet: 7, "août": 8, aout: 8,
  septembre: 9, octobre: 10, novembre: 11, "décembre": 12, decembre: 12,
};

// built from code points: invisible characters never sit in the source
const NBSP = new RegExp(String.fromCharCode(0xa0), "g");
const NNBSP = new RegExp(String.fromCharCode(0x202f), "g");
const LINE_BREAKS = new RegExp("\\r\\n|[\\n\\r\\v\\f\\x1c-\\x1e\\x85" + String.fromCharCode(0x2028, 0x2029) + "]");

/** Python's str.strip(): every whitespace character, both ends. */
const strip = (s: string) => s.replace(/^\s+|\s+$/gu, "");

export function cleanText(value: string | null | undefined): string {
  if (!value) return "";
  const text = he.decode(String(value)).replace(NBSP, " ").replace(NNBSP, " ");
  return strip(text.replace(/\r\n?/g, "\n").replace(/[ \t]+/g, " "));
}

export function stripTags(value: string | null | undefined): string {
  if (!value) return "";
  return cleanText(value.replace(/<br\s*\/?>|<\/p>/gi, "\n").replace(/<[^>]+>/g, " "));
}

/** '1 200,50 €' -> 1200.5 ; '13 m²' -> 13 */
export function parseNumber(value: unknown): number | null {
  if (value === null || value === undefined) return null;
  const text = cleanText(String(value));
  const m = /\d[\d\s.]*(?:,\d+)?/u.exec(text);
  if (!m) return null;
  let num = m[0].replace(/ /g, "");
  if (num.includes(",")) num = num.replace(/\./g, "").replace(",", ".");
  else if ((num.match(/\./g) || []).length > 1 || /\.\d{3}$/.test(num)) num = num.replace(/\./g, "");
  const n = Number(strip(num));
  return Number.isFinite(n) && strip(num) !== "" ? n : null;
}

export function parseIntFr(value: unknown): number | null {
  const n = parseNumber(value);
  return n === null ? null : Math.trunc(n);
}

// Python's \b is Unicode-aware, JavaScript's is not: "Paris 5è arrondissement" needs a Unicode boundary
const POSTAL_RE = /(?<![\p{L}\p{N}_])(75\d{3}|77\d{3}|78\d{3}|9[1-5]\d{3}|\d{5})(?![\p{L}\p{N}_])/u;
const PARIS_ARR_RE = /paris\s*(\d{1,2})\s*(?:e|er|ème|eme|è)(?![\p{L}\p{N}_])/iu;

export function findPostalCode(...texts: (string | null | undefined)[]): string | null {
  for (const t of texts) {
    if (!t) continue;
    const m = POSTAL_RE.exec(t);
    if (m) return m[1];
  }
  for (const t of texts) { // "Paris 18E" / "Paris 1er" -> 75018 / 75001
    const m = PARIS_ARR_RE.exec(t || "");
    if (m && Number(m[1]) >= 1 && Number(m[1]) <= 20) return `750${String(Number(m[1])).padStart(2, "0")}`;
  }
  return null;
}

function safeDate(y: number, m: number, d: number): string | null {
  if (y < 1 || y > 9999 || m < 1 || m > 12 || d < 1) return null;
  const days = new Date(Date.UTC(y, m, 0)).getUTCDate();
  if (d > days) return null;
  return `${String(y).padStart(4, "0")}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
}

/** '09/11/2026', '9 novembre 2026', '2026-11-09', '11/2026' (-> 1st of month) -> 'YYYY-MM-DD' */
export function parseFrDate(value: string | null | undefined): string | null {
  if (!value) return null;
  const text = cleanText(value).toLowerCase();
  let m = /(\d{4})-(\d{2})-(\d{2})/.exec(text);
  if (m) return safeDate(+m[1], +m[2], +m[3]);
  m = /(\d{1,2})\/(\d{1,2})\/(\d{4})/.exec(text);
  if (m) return safeDate(+m[3], +m[2], +m[1]);
  m = /(\d{1,2})(?:er)?\s+([a-zéû]+)\s+(\d{4})/.exec(text);
  if (m && m[2] in MONTHS_FR) return safeDate(+m[3], MONTHS_FR[m[2]], +m[1]);
  m = /(?<![\p{L}\p{N}_])(\d{1,2})\/(\d{4})(?![\p{L}\p{N}_])/u.exec(text);
  if (m) return safeDate(+m[2], +m[1], 1);
  return null;
}

const PARIS_PARTS = new Intl.DateTimeFormat("en-US", {
  timeZone: "Europe/Paris", hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit",
  hour: "2-digit", minute: "2-digit", second: "2-digit",
});

/** Paris's offset from UTC (ms) at the instant `utcMs`. */
function parisOffset(utcMs: number): number {
  const p: Record<string, number> = {};
  for (const part of PARIS_PARTS.formatToParts(new Date(utcMs))) if (part.type !== "literal") p[part.type] = +part.value;
  return Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second) - Math.floor(utcMs / 1000) * 1000;
}

/** A wall-clock time in Paris -> the UTC instant (ms), like Python's zoneinfo with fold=0: the autumn hour that
 *  happens twice = the first one (summer time), the spring hour that never happens = the offset before the change. */
export function parisToUtc(y: number, mo: number, d: number, h = 0, mi = 0, s = 0): number {
  const wall = Date.UTC(y, mo - 1, d, h, mi, s);
  const summer = wall - 2 * 3600_000;
  const winter = wall - 3600_000;
  if (parisOffset(summer) === 2 * 3600_000) return summer;
  return winter;
}

export function isoUtc(ms: number): string {
  return new Date(Math.floor(ms / 1000) * 1000).toISOString().replace(".000Z", "Z");
}

const ISO_RE = /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2})(?::?(\d{2})(?::?(\d{2})(?:[.,](\d+))?)?)?)?\s*(Z|[+-]\d{2}(?::?\d{2})?)?$/;

/** '2026-11-09 23:50:36' (Paris local) or ISO with an offset -> UTC 'YYYY-MM-DDTHH:MM:SSZ' */
export function parisDatetime(value: string | null | undefined): string | null {
  if (!value) return null;
  const m = ISO_RE.exec(strip(value));
  if (m) {
    const [y, mo, d, h, mi, s] = [+m[1], +m[2], +m[3], +(m[4] || 0), +(m[5] || 0), +(m[6] || 0)];
    if (!safeDate(y, mo, d) || h > 23 || mi > 59 || s > 59) return null;
    if (!m[8]) return isoUtc(parisToUtc(y, mo, d, h, mi, s));
    let offset = 0;
    if (m[8] !== "Z") {
      const sign = m[8][0] === "-" ? -1 : 1;
      const digits = m[8].slice(1).replace(":", "");
      offset = sign * (+digits.slice(0, 2) * 60 + +(digits.slice(2, 4) || 0)) * 60_000;
    }
    return isoUtc(Date.UTC(y, mo - 1, d, h, mi, s) - offset);
  }
  const day = parseFrDate(value);
  if (!day) return null;
  const [y, mo, d] = day.split("-").map(Number);
  return isoUtc(parisToUtc(y, mo, d, 12, 0));
}

export function furnishedFromText(text: string | null | undefined): boolean | null {
  if (!text) return null;
  const t = text.toLowerCase();
  if (/non[ -]meubl/.test(t) || /\bvide\b/.test(t)) return false;
  if (t.includes("meubl") || t.includes("furnished")) return true;
  return null;
}

/** Python's str.capitalize(): first character upper, the rest lower. */
export function capitalize(s: string): string {
  return s ? s[0].toUpperCase() + s.slice(1).toLowerCase() : s;
}

/** Python's str.splitlines() (no trailing empty line). */
export function splitlines(s: string): string[] {
  const parts = s.split(LINE_BREAKS);
  if (parts.length && parts[parts.length - 1] === "") parts.pop();
  return parts;
}

/** A name without accents or punctuation: "Saint-Ouen-sur-Seine" -> "saintouensurseine". */
export function nameKey(text: string): string {
  return text.normalize("NFKD").replace(/[^\x00-\x7f]/g, "").toLowerCase().replace(/[^a-z0-9]/g, "");
}

export function slugify(name: string): string {
  return name.normalize("NFKD").replace(/[^\x00-\x7f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
}
