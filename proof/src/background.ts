/**
 * rent engine proof: does the browser itself read the five platforms, with no server?
 * Every 10 minutes the extension's background runs the engine's crawl of each platform with the user's real crawl
 * plan (plan.json, made from the Python edition), READ-ONLY: it never opens a form, never sends anything. Each run and
 * each request is kept (counts, statuses, timings, postcodes: never page text) for the proof page.
 */
import { crawlPlatform, type CrawlReport, type PlannedQuery } from "../../engine/src/crawl";
import { ConnectorError, type Env, type HttpRequest, type HttpResponse, type KeyValue } from "../../engine/src/types";
import planJson from "../plan.json";

const PLATFORMS = ["crous", "lokaviz", "pap", "lacartedescolocs", "leboncoin"] as const;
const PLAN = planJson as unknown as Record<string, PlannedQuery[]>;
const INTERVAL_MIN = 10;
const RUNS_CAP = 600;
const REQUESTS_CAP = 2500;
const TIMEOUT_MS = 30_000;

/** What each platform's own website would send: host -> its origin. */
const SITES: Record<string, string> = {
  "trouverunlogement.lescrous.fr": "https://trouverunlogement.lescrous.fr",
  "www.lokaviz.fr": "https://www.lokaviz.fr",
  "www.pap.fr": "https://www.pap.fr",
  "www.lacartedescolocs.fr": "https://www.lacartedescolocs.fr",
  "api.leboncoin.fr": "https://www.leboncoin.fr",
};

// ------------------------------------------------------------------ storage
const store: KeyValue = {
  async get<T>(key: string) {
    const k = `engine:${key}`;
    return (await chrome.storage.local.get(k))[k] as T | undefined;
  },
  async set(key: string, value: unknown) {
    await chrome.storage.local.set({ [`engine:${key}`]: value });
  },
};

async function append(key: string, rows: unknown[], cap: number): Promise<void> {
  const list = ((await chrome.storage.local.get(key))[key] as unknown[]) || [];
  list.push(...rows);
  await chrome.storage.local.set({ [key]: list.slice(-cap) });
}

// ------------------------------------------------------------------ headers the way the website sends them
/** An extension's request carries Origin: chrome-extension://… (or moz-extension://) and no Referer. The website's
 *  own requests carry the site's origin (POST) and a page of the site. Session rules for requests that come from no
 *  tab (this background) only: what the user does in their tabs is never touched. */
async function headerRules(): Promise<void> {
  const rules: chrome.declarativeNetRequest.Rule[] = [];
  let id = 1;
  for (const [host, origin] of Object.entries(SITES)) {
    rules.push({
      id: id++, priority: 1,
      action: { type: "modifyHeaders" as chrome.declarativeNetRequest.RuleActionType, requestHeaders: [{ header: "origin", operation: "remove" as chrome.declarativeNetRequest.HeaderOperation }] },
      condition: { requestDomains: [host], tabIds: [-1], requestMethods: ["get" as chrome.declarativeNetRequest.RequestMethod] },
    });
    rules.push({
      id: id++, priority: 1,
      action: {
        type: "modifyHeaders" as chrome.declarativeNetRequest.RuleActionType, requestHeaders: [
          { header: "origin", operation: "set" as chrome.declarativeNetRequest.HeaderOperation, value: origin },
          { header: "referer", operation: "set" as chrome.declarativeNetRequest.HeaderOperation, value: `${origin}/` },
        ],
      },
      condition: { requestDomains: [host], tabIds: [-1], requestMethods: ["post" as chrome.declarativeNetRequest.RequestMethod] },
    });
  }
  const old = await chrome.declarativeNetRequest.getSessionRules();
  await chrome.declarativeNetRequest.updateSessionRules({ removeRuleIds: old.map((r) => r.id), addRules: rules });
}

const REFERRER_RULE = 100;

/** The exact page a request comes from (La Carte des Colocs' city page): a rule for the next request to that host. */
async function setReferrer(host: string, referrer: string): Promise<void> {
  await chrome.declarativeNetRequest.updateSessionRules({
    removeRuleIds: [REFERRER_RULE],
    addRules: [{
      id: REFERRER_RULE, priority: 2,
      action: {
        type: "modifyHeaders" as chrome.declarativeNetRequest.RuleActionType, requestHeaders: [
          { header: "origin", operation: "set" as chrome.declarativeNetRequest.HeaderOperation, value: SITES[host] || new URL(referrer).origin },
          { header: "referer", operation: "set" as chrome.declarativeNetRequest.HeaderOperation, value: referrer },
        ],
      },
      condition: { requestDomains: [host], tabIds: [-1], requestMethods: ["post" as chrome.declarativeNetRequest.RequestMethod] },
    }],
  });
}

// ------------------------------------------------------------------ the engine's world, in an extension
let requestLog: Record<string, unknown>[] = [];
let eventLog: Record<string, unknown>[] = [];
let current = "";

// ------------------------------------------------------------------ requests from a tab of the site
/** Some sites only answer a request made FROM one of their pages (measured 23/11 in Chromium):
 *  - Lokaviz: Anubis' pass is a partitioned cookie, sent only when the top page is lokaviz.fr;
 *  - Leboncoin: DataDome's cookie is SameSite=Lax, so never sent from the extension's background (t=it), while the
 *    same search sent from a leboncoin.fr tab answers 200.
 *  For those, the request runs inside a background tab of the site, in the page itself (world MAIN): the browser sends
 *  exactly what the website would. Any other host that refuses the background is switched to a tab the same way. */
const TAB_SITES: Record<string, string> = {
  "www.lokaviz.fr": "https://www.lokaviz.fr/",
  "api.leboncoin.fr": "https://www.leboncoin.fr/",
  "www.pap.fr": "https://www.pap.fr/",
  "www.lacartedescolocs.fr": "https://www.lacartedescolocs.fr/",
  "trouverunlogement.lescrous.fr": "https://trouverunlogement.lescrous.fr/",
};
const ALWAYS_TAB = new Set(["www.lokaviz.fr", "api.leboncoin.fr"]);
const siteTabs = new Map<string, number>();

const CHALLENGE_TITLE = /just a moment|un instant|making sure|not a bot|pas un robot|oh non|anubis/;

function refused(status: number, text: string): boolean {
  const head = text.slice(0, 5000);
  return ([403, 429, 503].includes(status) && /Just a moment|challenge-platform|captcha-delivery|datadome/i.test(head))
    || /anubis/i.test(head.slice(0, 4000)) && /pas un robot|not a bot|oh non|anubis_challenge/i.test(head.slice(0, 4000));
}

async function viaTab(host: string): Promise<boolean> {
  if (ALWAYS_TAB.has(host)) return true;
  const learned = ((await store.get<string[]>("via_tab")) || []);
  return learned.includes(host);
}

async function learnViaTab(host: string): Promise<void> {
  const learned = ((await store.get<string[]>("via_tab")) || []);
  if (!learned.includes(host)) await store.set("via_tab", [...learned, host]);
  eventLog.push({ at: new Date().toISOString(), platform: current, event: "switch_to_tab", host });
}

/** A background tab of the site, loaded and past its anti-bot page (the browser passes it by itself). */
async function siteTab(site: string, reload = false): Promise<number | null> {
  const t0 = Date.now();
  let id = siteTabs.get(site);
  if (id !== undefined && !(await chrome.tabs.get(id).catch(() => null))) id = undefined;
  if (id === undefined) {
    id = (await chrome.tabs.create({ url: site, active: false })).id!;
    siteTabs.set(site, id);
  } else if (reload) {
    await chrome.tabs.reload(id);
  } else {
    return id;
  }
  let passed = false;
  for (let i = 0; i < 45; i++) {
    await new Promise((r) => setTimeout(r, 1000));
    const t = await chrome.tabs.get(id).catch(() => null);
    if (!t) break;
    if (t.status === "complete" && t.title && !CHALLENGE_TITLE.test(t.title.toLowerCase())) {
      passed = true;
      break;
    }
  }
  await new Promise((r) => setTimeout(r, 1500));
  eventLog.push({ at: new Date().toISOString(), platform: current, event: "site_tab", site, passed, ms: Date.now() - t0 });
  return id;
}

async function closeSiteTabs(): Promise<void> {
  for (const id of siteTabs.values()) await chrome.tabs.remove(id).catch(() => undefined);
  siteTabs.clear();
}

/** Runs in the site's page (serialised by executeScript: self-contained). */
async function pageFetch(url: string, method: string, headers: Record<string, string> | null, body: string | null) {
  try {
    const r = await fetch(url, { method, headers: headers || {}, body: body ?? undefined, credentials: "include", cache: "no-store" });
    return { status: r.status, text: await r.text(), url: r.url, error: null as string | null };
  } catch (exc) {
    return { status: 0, text: "", url, error: String(exc) };
  }
}

async function tabFetch(host: string, url: string, init: HttpRequest): Promise<HttpResponse & { error: string | null }> {
  const tabId = await siteTab(TAB_SITES[host] || `https://${host}/`);
  if (tabId === null) return { status: 0, text: "", url, error: "no tab" };
  const [res] = await chrome.scripting.executeScript({
    target: { tabId }, world: "MAIN" as chrome.scripting.ExecutionWorld, func: pageFetch,
    args: [url, init.method || "GET", init.headers || null, init.body ?? null], // undefined can't cross into the page
  });
  return (res?.result as HttpResponse & { error: string | null }) || { status: 0, text: "", url, error: "no result" };
}

async function backgroundFetch(url: string, init: HttpRequest): Promise<HttpResponse & { error: string | null }> {
  const u = new URL(url);
  if (init.referrer) {
    try {
      await setReferrer(u.host, init.referrer);
    } catch (exc) {
      eventLog.push({ at: new Date().toISOString(), event: "rule_failed", error: String(exc) });
    }
  }
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), TIMEOUT_MS);
  try {
    const r = await fetch(url, {
      method: init.method || "GET", headers: init.headers, body: init.body, credentials: "include", cache: "no-store",
      redirect: "follow", signal: ctrl.signal,
    });
    return { status: r.status, text: await r.text(), url: r.url, error: null };
  } catch (exc) {
    return { status: 0, text: "", url, error: String(exc) };
  } finally {
    clearTimeout(timer);
  }
}

async function httpFetch(url: string, init: HttpRequest = {}): Promise<HttpResponse> {
  const u = new URL(url);
  const tab = await viaTab(u.host);
  const t0 = Date.now();
  let r = tab ? await tabFetch(u.host, url, init) : await backgroundFetch(url, init);
  let via = tab ? "tab" : "background";
  if (!tab && r.status && refused(r.status, r.text) && TAB_SITES[u.host]) {
    requestLog.push({ at: new Date(t0).toISOString(), platform: current, method: init.method || "GET", host: u.host,
      path: u.pathname.slice(0, 120), via, status: r.status, ms: Date.now() - t0, refused: true });
    await learnViaTab(u.host);
    r = await tabFetch(u.host, url, init);
    via = "tab";
  }
  const head = r.text.slice(0, 5000);
  requestLog.push({
    at: new Date(t0).toISOString(), platform: current, method: init.method || "GET", host: u.host,
    path: u.pathname.slice(0, 120), via, status: r.status, ms: Date.now() - t0, bytes: r.text.length,
    challenge: /Just a moment|challenge-platform/.test(head) || (/anubis/i.test(head) && /pas un robot|not a bot/i.test(head)),
    datadome: /captcha-delivery|datadome/i.test(head.slice(0, 3000)) && r.status >= 400,
    ...(r.error ? { error: r.error.slice(0, 200) } : {}),
  });
  if (r.status === 0) {
    const offline = typeof navigator !== "undefined" && navigator.onLine === false;
    throw new ConnectorError(`${u.host}: ${r.error}`, offline ? "offline" : "network");
  }
  return r;
}

/** A connector still sees an anti-bot page: reload the site's tab and let the browser pass it again. */
async function passChallenge(site: string): Promise<boolean> {
  const host = new URL(site).host;
  await learnViaTab(host);
  const id = await siteTab(TAB_SITES[host] || site, true);
  return id !== null;
}

const env: Env = {
  fetch: httpFetch,
  sleep: (ms) => new Promise((r) => setTimeout(r, ms)),
  random: Math.random,
  now: () => new Date(),
  store,
  log: (event, data) => eventLog.push({ at: new Date().toISOString(), platform: current, event, ...data }),
  passChallenge,
};

// ------------------------------------------------------------------ one round = each platform once
async function runRound(trigger: string): Promise<CrawlReport[]> {
  const lock = (await chrome.storage.local.get("proof:running"))["proof:running"] as number | undefined;
  if (lock && Date.now() - lock < 15 * 60_000) return [];
  await chrome.storage.local.set({ "proof:running": Date.now() });
  // a long round: an extension API call every 20 s keeps the service worker alive
  const keepAlive = setInterval(() => chrome.runtime.getPlatformInfo(), 20_000);
  const reports: CrawlReport[] = [];
  try {
    await headerRules().catch((exc) => eventLog.push({ at: new Date().toISOString(), event: "rules_failed", error: String(exc) }));
    for (const platform of PLATFORMS) {
      current = platform;
      let report: CrawlReport;
      try {
        ({ report } = await crawlPlatform(env, platform, PLAN[platform] || [], { firstSinceHours: 6 }));
      } finally {
        await closeSiteTabs();
      }
      reports.push({ ...report, trigger } as CrawlReport);
      await append("proof:runs", [{ ...report, trigger, ua: navigator.userAgent }], RUNS_CAP);
      await append("proof:requests", requestLog, REQUESTS_CAP);
      await append("proof:events", eventLog, REQUESTS_CAP);
      requestLog = [];
      eventLog = [];
      await new Promise((r) => setTimeout(r, 5000 + Math.random() * 5000));
    }
  } finally {
    clearInterval(keepAlive);
    current = "";
    await chrome.storage.local.remove("proof:running");
  }
  return reports;
}

(globalThis as any).runRound = runRound;

// ------------------------------------------------------------------ what the background's requests really carry
/** Header NAMES and cookie NAMES of the requests this background sends (never a value): did the site's cookies go
 *  with them? A request from no tab has tabId -1. */
const sentHeaders: Record<string, unknown>[] = [];
(globalThis as any).sentHeaders = sentHeaders;
try {
  const listener = (d: chrome.webRequest.WebRequestHeadersDetails) => {
    if (d.tabId !== -1) return;
    const headers = d.requestHeaders || [];
    const cookie = headers.find((h) => h.name.toLowerCase() === "cookie")?.value || "";
    sentHeaders.push({
      at: new Date().toISOString(), method: d.method, host: new URL(d.url).host,
      headers: headers.map((h) => h.name.toLowerCase()),
      origin: headers.find((h) => h.name.toLowerCase() === "origin")?.value ?? null,
      referer: headers.find((h) => h.name.toLowerCase() === "referer")?.value ?? null,
      cookies: cookie ? cookie.split(";").map((c) => c.split("=")[0].trim()) : [],
    });
    if (sentHeaders.length > 200) sentHeaders.shift();
  };
  const filter = { urls: Object.keys(SITES).map((h) => `https://${h}/*`) };
  try {
    chrome.webRequest.onSendHeaders.addListener(listener, filter, ["requestHeaders", "extraHeaders"] as any);
  } catch {
    chrome.webRequest.onSendHeaders.addListener(listener, filter, ["requestHeaders"]); // Firefox has no "extraHeaders"
  }
} catch (exc) {
  console.warn("rent proof: no webRequest", exc);
}

chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === "proof") runRound("schedule");
});

async function schedule(): Promise<void> {
  if (!(await chrome.alarms.get("proof"))) chrome.alarms.create("proof", { periodInMinutes: INTERVAL_MIN, delayInMinutes: 1 });
}

chrome.runtime.onInstalled.addListener(() => { schedule(); });
chrome.runtime.onStartup.addListener(() => { schedule(); });
schedule();

chrome.runtime.onMessage.addListener((msg, _sender, reply) => {
  if (msg?.type === "run") {
    runRound("manual").then((r) => reply({ ok: true, runs: r.length }), (e) => reply({ ok: false, error: String(e) }));
    return true;
  }
  if (msg?.type === "clear") {
    chrome.storage.local.clear().then(() => reply({ ok: true }));
    return true;
  }
  return false;
});

chrome.action.onClicked.addListener(() => {
  chrome.tabs.create({ url: chrome.runtime.getURL("proof.html") });
});
