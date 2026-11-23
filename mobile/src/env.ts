/**
 * The engine's world on a phone (Capacitor, Android and iPhone): what the extension's background is for the browser
 * edition (`proof/src/background.ts`).
 * - Requests are NATIVE (CapacitorHttp: Android's / iOS' own HTTP stack), so no browser CORS rule applies; the cookie
 *   jar is shared with the app's WebViews (CapacitorCookies), sent with the phone browser's user-agent.
 * - Storage: Capacitor Preferences (a small key/value store kept by the system).
 * Not here yet: a hidden WebView of a site for the platforms that only answer one of their own pages (Lokaviz:
 * Anubis, Leboncoin: DataDome, measured in the browser edition): `passChallenge` is undefined, so those report
 * "blocked" instead of guessing. Measuring which ones need it on a phone is what this first version is for.
 */
import { Capacitor, CapacitorHttp } from "@capacitor/core";
import { Preferences } from "@capacitor/preferences";
import { ConnectorError, type Env, type HttpRequest, type HttpResponse, type KeyValue } from "../../engine/src/types";

export interface RequestRow {
  at: string;
  platform: string;
  method: string;
  host: string;
  path: string;
  status: number;
  ms: number;
  bytes?: number;
  challenge?: boolean;
  datadome?: boolean;
  error?: string;
}

export const store: KeyValue = {
  async get<T>(key: string) {
    const { value } = await Preferences.get({ key: `engine:${key}` });
    if (value === null) return undefined;
    try {
      return JSON.parse(value) as T;
    } catch {
      return undefined;
    }
  },
  async set(key: string, value: unknown) {
    await Preferences.set({ key: `engine:${key}`, value: JSON.stringify(value) });
  },
};

const TIMEOUT_MS = 30_000;

/** Native HTTP takes JSON as an object, other bodies as text. */
function bodyFor(init: HttpRequest): unknown {
  const type = Object.entries(init.headers || {}).find(([k]) => k.toLowerCase() === "content-type")?.[1] || "";
  if (init.body !== undefined && type.includes("json")) {
    try {
      return JSON.parse(init.body);
    } catch {
      return init.body;
    }
  }
  return init.body;
}

export function makeEnv(state: { platform: string; requests: RequestRow[]; events: Record<string, unknown>[] }): Env {
  const userAgent = navigator.userAgent;
  return {
    async fetch(url: string, init: HttpRequest = {}): Promise<HttpResponse> {
      const u = new URL(url);
      const t0 = Date.now();
      const row: RequestRow = {
        at: new Date().toISOString(), platform: state.platform, method: init.method || "GET", host: u.host,
        path: u.pathname.slice(0, 120), status: 0, ms: 0,
      };
      try {
        if (!Capacitor.isNativePlatform()) {
          throw new Error("native requests only run in the app (a desktop browser blocks them: CORS)");
        }
        const headers: Record<string, string> = { "User-Agent": userAgent, "Accept-Language": "fr-FR,fr;q=0.9", ...(init.headers || {}) };
        if (init.referrer) headers.Referer = init.referrer;
        if (init.referrer && init.method === "POST") headers.Origin = new URL(init.referrer).origin;
        const r = await CapacitorHttp.request({
          url, method: init.method || "GET", headers, data: bodyFor(init), responseType: "text",
          connectTimeout: TIMEOUT_MS, readTimeout: TIMEOUT_MS,
        });
        const text = typeof r.data === "string" ? r.data : JSON.stringify(r.data ?? "");
        const head = text.slice(0, 5000);
        Object.assign(row, {
          status: r.status, ms: Date.now() - t0, bytes: text.length,
          challenge: /Just a moment|challenge-platform/.test(head) || (/anubis/i.test(head) && /pas un robot|not a bot/i.test(head)),
          datadome: /captcha-delivery|datadome/i.test(head.slice(0, 3000)) && r.status >= 400,
        });
        return { status: r.status, text, url: r.url || url };
      } catch (exc) {
        row.ms = Date.now() - t0;
        row.error = String(exc).slice(0, 200);
        throw new ConnectorError(`${u.host}: ${exc}`, navigator.onLine === false ? "offline" : "network");
      } finally {
        state.requests.push(row);
      }
    },
    sleep: (ms) => new Promise((r) => setTimeout(r, ms)),
    random: Math.random,
    now: () => new Date(),
    store,
    log: (event, data) => state.events.push({ at: new Date().toISOString(), platform: state.platform, event, ...data }),
  };
}
