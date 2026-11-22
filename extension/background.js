// rent browser extension: background worker.
//
// * polls the rent server every 30 s for applications YOU approved (or auto-mode ones),
// * opens each listing in a tab of YOUR browser (your logins, your cookies),
// * the content script fills the form and sends it; on a captcha or a login page it
//   stops, shows a banner and waits for you, then carries on,
// * reports whether you're still logged in on each platform (never your password).
//
// Platform passwords you choose to save stay in this browser (chrome.storage.local),
// they are never sent to the rent server.

if (typeof importScripts === "function" && typeof RENT_PLATFORMS === "undefined") importScripts("common.js");

const POLL_ALARM = "rent-poll";
const JOB_TIMEOUT_MS = 15 * 60 * 1000;   // a job that isn't waiting for you
const WAIT_USER_MS = 12 * 60 * 1000;     // captcha / login / "click send yourself"
const CHECK_TIMEOUT_MS = 30 * 1000;
const PASSIVE_REPORT_MS = 30 * 60 * 1000;

const local = chrome.storage.local;
const sessionStore = chrome.storage.session || chrome.storage.local;

// ------------------------------------------------------------------ state

let lock = Promise.resolve();
/** Serialised read-modify-write of the running state (jobs in progress, login checks). */
function withState(fn) {
  const p = lock.then(async () => {
    const { run } = await sessionStore.get("run");
    const state = run || { jobs: {}, checks: null };
    const out = await fn(state);
    await sessionStore.set({ run: state });
    return out;
  });
  lock = p.catch(() => {});
  return p;
}
const readState = () => withState(() => {}).then(async () => (await sessionStore.get("run")).run || { jobs: {}, checks: null });

async function getConfig() {
  const { config } = await local.get("config");
  return config || null;
}

// ------------------------------------------------------------------ server API

async function api(method, path, body) {
  const cfg = await getConfig();
  if (!cfg) throw new Error("not paired");
  const headers = { Authorization: `Bearer ${cfg.token}`, "X-Rent-Version": RENT_VERSION };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const res = await fetch(`${cfg.server}/api${path}`, { method, headers, body: body === undefined ? undefined : JSON.stringify(body), credentials: "omit" });
  if (res.status === 401) {
    await local.set({ lastError: "This browser was disconnected from rent (device removed?). Pair it again from the popup." });
    await local.remove("config");
    setBadge("!", "#c0392b");
    throw Object.assign(new Error("unpaired"), { status: 401 });
  }
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail || detail; } catch (_) { /* not json */ }
    throw Object.assign(new Error(typeof detail === "string" ? detail : JSON.stringify(detail)), { status: res.status });
  }
  return res.json();
}

function browserName() {
  const ua = navigator.userAgent;
  return ua.includes("Firefox/") ? "firefox" : ua.includes("Edg/") ? "edge" : ua.includes("OPR/") ? "opera" : "chrome";
}

async function pair(server, code) {
  server = server.trim().replace(/\/+$/, "");
  if (!/^https?:\/\//.test(server)) server = `https://${server}`;
  const res = await fetch(`${server}/api/ext/pair`, {
    method: "POST", headers: { "Content-Type": "application/json" }, credentials: "omit",
    body: JSON.stringify({ code, browser: browserName(), version: RENT_VERSION, name: `${browserName()[0].toUpperCase()}${browserName().slice(1)} extension` }),
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try { detail = (await res.json()).detail || detail; } catch (_) { /* */ }
    throw new Error(detail);
  }
  const data = await res.json();
  await local.set({ config: { server, token: data.token, email: data.email, deviceId: data.device_id, pairedAt: Date.now() }, lastError: null });
  await registerBridge(server);
  await ensureAlarm();
  setBadge("", "#2f6f4f");
  poll();
  return { ok: true, email: data.email };
}

/** The dashboard talks to the extension through a tiny content script on the dashboard's origin. */
async function registerBridge(server) {
  let origin;
  try { origin = new URL(server).origin; } catch (_) { return; }
  if (/^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/.test(origin)) return; // declared in the manifest
  const pattern = rentOriginPattern(origin);
  if (!(await chrome.permissions.contains({ origins: [pattern] }))) return;
  try { await chrome.scripting.unregisterContentScripts({ ids: ["rent-bridge"] }); } catch (_) { /* not registered */ }
  const script = { id: "rent-bridge", matches: [pattern], js: ["common.js", "content/bridge.js"], runAt: "document_start" };
  try { await chrome.scripting.registerContentScripts([{ ...script, persistAcrossSessions: true }]); }
  catch (_) { await chrome.scripting.registerContentScripts([script]); }
}

// ------------------------------------------------------------------ polling & jobs

async function ensureAlarm() {
  const existing = await chrome.alarms.get(POLL_ALARM);
  if (!existing) chrome.alarms.create(POLL_ALARM, { periodInMinutes: 0.5, delayInMinutes: 0.05 });
}

let polling = false;
async function poll() {
  if (polling) return;
  polling = true;
  try {
    const cfg = await getConfig();
    if (!cfg) return;
    await flushOutbox();
    await checkTimeouts();
    let data;
    try {
      data = await api("GET", "/ext/poll");
    } catch (e) {
      if (e.status !== 401) await local.set({ lastError: `Can't reach rent: ${e.message}`, lastPollAt: Date.now() });
      return;
    }
    await local.set({ serverSettings: data.settings, lastPollAt: Date.now(), lastError: null });
    setBadge(data.settings.paused ? "II" : "", data.settings.paused ? "#8a8e9b" : "#2f6f4f");
    if (data.check_connections) checkAllConnections();
    await local.set({ applied: data.applied || [] });
    // one application at a time PER PLATFORM (platforms run side by side), with a human-like pause
    // between two sends on the same platform
    const run = await readState();
    const busy = new Set(Object.values(run.jobs).map((j) => j.job.platform));
    const { nextAllowed } = await local.get("nextAllowed");
    // paused = nothing is sent; test runs (fill without sending) still work
    for (const job of data.settings.paused ? data.jobs.filter((j) => j.dry_run) : data.jobs) {
      if (busy.has(job.platform)) continue;
      if (!job.dry_run && (nextAllowed || {})[job.platform] > Date.now()) continue;
      if (await startJob(job, data.settings)) busy.add(job.platform);
    }
    await queueTasks(data, busy);
  } finally {
    polling = false;
  }
}

// ------------------------------------------------------------------ conversation tasks
// replies to send, threads to re-read, platform inboxes to look at: one background tab at a time,
// never while an application is being sent.
// how long a task may stay silent (an inbox scan says "still working" after each conversation)
const TASK_TIMEOUT_MS = { reply: 6 * 60 * 1000, sync: 60 * 1000, inbox: 90 * 1000 };

async function queueTasks(data, busy = new Set()) {
  const tasks = [
    ...(data.settings.paused ? [] : (data.replies || []).map((r) => ({ kind: "reply", ...r }))),
    ...(data.sync || []).map((t) => ({ kind: "sync", ...t })),
    ...(data.inbox || []).map((t) => ({ kind: "inbox", ...t })),
  ].filter((t) => !busy.has(t.platform)); // not on a platform where an application is being sent
  if (!tasks.length || !(await sitesAllowed())) return;
  const start = await withState((run) => {
    if (run.tasks && run.tasks.current) return false;
    run.tasks = { queue: tasks, current: null, tabId: null, since: Date.now() };
    return true;
  });
  if (start) nextTask();
}

async function nextTask() {
  const task = await withState((run) => {
    if (!run.tasks) return null;
    const t = run.tasks.queue.shift() || null;
    run.tasks.current = t;
    run.tasks.tabId = null;
    run.tasks.since = Date.now();
    run.tasks.waiting = false;
    if (!t) run.tasks = null;
    return t;
  });
  if (!task) return;
  if (task.kind === "reply") {
    try { await api("POST", `/ext/replies/${task.id}/claim`); } catch (_) { return nextTask(); }
  }
  await openTracked(task.url, false, (tabId) => withState((run) => { if (run.tasks && run.tasks.current) run.tasks.tabId = tabId; }));
}

async function finishTask(tabId, { close = true } = {}) {
  const done = await withState((run) => {
    if (!run.tasks || run.tasks.tabId !== tabId) return false;
    run.tasks.current = null;
    run.tasks.tabId = null;
    return true;
  });
  if (!done) return;
  if (close && tabId != null) chrome.tabs.remove(tabId).catch(() => {});
  nextTask();
}

const recentThreads = new Map(); // url -> last report (passive reports while you browse)

async function postThread(report) {
  try { return await api("POST", "/ext/threads", report); } catch (_) { return { ok: false }; }
}

/** Open a tab and remember it BEFORE the page loads (a fast page asks "what do I do here?" right away). */
async function openTracked(url, active, remember) {
  const tab = await chrome.tabs.create({ url: "about:blank", active });
  await remember(tab.id);
  await keepCookiesSmall(url);
  await chrome.tabs.update(tab.id, { url });
  return tab;
}

/** Firefox can install the extension without access to the rental sites: then nothing could run there. */
const sitesAllowed = () => chrome.permissions.contains({ origins: RENT_PLATFORM_ORIGINS }).catch(() => true);

async function startJob(job, settings) {
  if (!(await sitesAllowed())) {
    await local.set({ lastError: "The extension isn't allowed on the rental sites yet: click the rent icon → Allow." });
    setBadge("!", "#c0392b");
    return false;
  }
  let claimed;
  try {
    claimed = await api("POST", `/ext/jobs/${job.id}/claim`);
  } catch (_) {
    return false; // taken by another browser, cancelled, or sending paused
  }
  await openTracked(claimed.listing.url, !settings.open_in_background, (tabId) => withState((run) => {
    run.jobs[claimed.id] = { job: claimed, tabId, phase: "open", startedAt: Date.now(), waitingSince: null, settings, loginTried: false };
  }));
  return true;
}

function jobByTab(run, tabId) {
  return Object.values(run.jobs).find((j) => j.tabId === tabId) || null;
}

async function finishJob(jobId, status, detail, loggedIn, threadUrl, extra = {}) {
  const entry = await withState((run) => {
    const j = run.jobs[jobId];
    delete run.jobs[jobId];
    return j;
  });
  if (!entry) return;
  // which text was in the box (a shorter version when the full one didn't fit), also when the tab died after Send
  const chosen = entry.chosen && !extra.version && ["sent", "uncertain"].includes(status)
    ? { version: entry.chosen.version, ...(entry.chosen.text !== entry.job.message ? { text: entry.chosen.text } : {}) } : {};
  const report = {};
  for (const k of ["version", "text", "limit", "limit_source", "reason"]) if (extra[k] != null) report[k] = extra[k];
  await deliverResult(jobId, { status, detail: (detail || "").slice(0, 900), logged_in: loggedIn ?? null, thread_url: threadUrl || "",
                               ...chosen, ...report });
  const label = RENT_PLATFORMS[entry.job.platform]?.label || entry.job.platform;
  if (status === "sent" && !entry.job.dry_run) { // breathe before the next send on this platform: 30-75 s
    const { nextAllowed } = await local.get("nextAllowed");
    await local.set({ nextAllowed: { ...(nextAllowed || {}), [entry.job.platform]: Date.now() + 30000 + Math.random() * 45000 } });
    setTimeout(poll, 80000);
  }
  if (status === "sent" || status === "already_contacted") {
    notify(status === "sent" ? `Sent on ${label}` : `Already in contact on ${label}: not sent twice`, entry.job.listing.title);
    if (entry.settings.open_in_background) setTimeout(() => chrome.tabs.remove(entry.tabId).catch(() => {}), 4000);
  } else if (status !== "dry_run_ok") {
    notify(`${label}: ${status}`, detail || entry.job.listing.title);
  }
  setTimeout(poll, 3000);
}

// A result must never get lost (the dashboard would show "sending…" forever): retry a few
// times, then keep it in a queue that every poll flushes until the server has it.
const SETTLED = [401, 404, 409]; // the job is gone / already finished: nothing left to deliver

async function deliverResult(jobId, body) {
  for (const wait of [0, 800, 2500]) {
    if (wait) await new Promise((r) => setTimeout(r, wait));
    try {
      await api("POST", `/ext/jobs/${jobId}/result`, body);
      return true;
    } catch (e) {
      if (SETTLED.includes(e.status)) return true;
    }
  }
  const { outbox } = await local.get("outbox");
  await local.set({ outbox: [...(outbox || []).filter((x) => x.jobId !== jobId), { jobId, body, at: Date.now() }].slice(-50) });
  return false;
}

async function flushOutbox() {
  const { outbox } = await local.get("outbox");
  if (!outbox || !outbox.length) return;
  const left = [];
  for (const item of outbox) {
    try {
      await api("POST", `/ext/jobs/${item.jobId}/result`, item.body);
    } catch (e) {
      if (!SETTLED.includes(e.status) && Date.now() - item.at < 3 * 86400000) left.push(item);
    }
  }
  await local.set({ outbox: left });
}

async function checkTimeouts() {
  const run = await readState();
  const now = Date.now();
  for (const [id, j] of Object.entries(run.jobs)) {
    if (j.waitingSince && now - j.waitingSince > WAIT_USER_MS) {
      await finishJob(id, "failed", "Timed out waiting for you (captcha, login or the Send click). The tab is still open.");
    } else if (!j.waitingSince && now - j.startedAt > JOB_TIMEOUT_MS) {
      await finishJob(id, j.phase === "send_clicked" ? "uncertain" : "failed", "The page didn't finish in time.");
    }
  }
  if (run.checks && run.checks.current && now - run.checks.since > CHECK_TIMEOUT_MS) {
    await recordCheck(run.checks.current, "unknown", run.checks.tabId);
  }
  const t = run.tasks && run.tasks.current;
  if (t && !run.tasks.waiting && now - run.tasks.since > (TASK_TIMEOUT_MS[t.kind] || 60000)) {
    try { await api("POST", "/ext/log", { event: "task_timeout", platform: t.platform, kind: t.kind, version: RENT_VERSION }); } catch (_) { /* */ }
    if (t.kind === "reply") {
      try { await api("POST", `/ext/replies/${t.id}/result`, { status: "failed", detail: "The conversation page didn't load in time." }); } catch (_) { /* */ }
    }
    await finishTask(run.tasks.tabId, { close: t.kind !== "reply" });
  } else if (t && run.tasks.waiting && now - run.tasks.since > WAIT_USER_MS) {
    await finishTask(run.tasks.tabId, { close: false });
  }
}

async function focusTab(tabId) {
  try {
    const tab = await chrome.tabs.update(tabId, { active: true });
    await chrome.windows.update(tab.windowId, { focused: true, drawAttention: true });
  } catch (_) { /* tab gone */ }
}

function notify(title, message) {
  try {
    chrome.notifications.create({ type: "basic", iconUrl: chrome.runtime.getURL("icons/icon128.png"), title: `rent · ${title}`, message: message || "" });
  } catch (_) { /* notifications not allowed */ }
}

function setBadge(text, color) {
  try {
    chrome.action.setBadgeText({ text });
    if (color) chrome.action.setBadgeBackgroundColor({ color });
  } catch (_) { /* */ }
}

// ------------------------------------------------------------------ login status

async function credentialsFor(platform) {
  const { creds } = await local.get("creds");
  const all = creds || {};
  // Crous and Lokaviz share the same MSE (messervices.etudiant.gouv.fr) account
  return all[platform] || (platform === "lokaviz" ? all.crous : platform === "crous" ? all.lokaviz : null) || null;
}

async function reportConnection(platform, status, extra = {}) {
  if (!RENT_PLATFORMS[platform]) return;
  const { connections } = await local.get("connections");
  const all = connections || {};
  const prev = all[platform];
  all[platform] = { status, at: Date.now(), account_label: extra.account_label || prev?.account_label || "" };
  await local.set({ connections: all });
  if (extra.passive && prev && prev.status === status && Date.now() - (prev.reportedAt || 0) < PASSIVE_REPORT_MS) return;
  all[platform].reportedAt = Date.now();
  await local.set({ connections: all });
  try {
    await api("POST", "/ext/connections", [{
      platform, status, account_label: all[platform].account_label, has_saved_login: !!(await credentialsFor(platform)),
      error: extra.error || null,
    }]);
  } catch (_) { /* offline: next report */ }
}

async function checkAllConnections() {
  const started = await withState((run) => {
    if (run.checks) return false;
    run.checks = { queue: Object.keys(RENT_PLATFORMS), current: null, tabId: null, since: Date.now() };
    return true;
  });
  if (started) nextCheck();
}

async function nextCheck() {
  const platform = await withState((run) => {
    if (!run.checks) return null;
    const p = run.checks.queue.shift() || null;
    run.checks.current = p;
    run.checks.since = Date.now();
    if (!p) run.checks = null;
    return p;
  });
  if (!platform) return;
  await openTracked(RENT_PLATFORMS[platform].checkUrl, false, (tabId) => withState((run) => { if (run.checks) run.checks.tabId = tabId; }));
}

async function recordCheck(platform, status, tabId) {
  const isCurrent = await withState((run) => run.checks && run.checks.current === platform);
  if (!isCurrent) return;
  await reportConnection(platform, status);
  if (tabId) chrome.tabs.remove(tabId).catch(() => {});
  nextCheck();
}

// ------------------------------------------------------------------ cookies too big
// A site refuses every page ("Size of a request header field exceeds server limit") once the cookies it
// stored in this browser outgrow what its own server accepts. PAP gets there by itself: it keeps the list of
// the listings you contacted (`a_ete_contacte`) and your last message in cookies, so every application makes
// them bigger. The biggest cookies are such lists, not your session: they go first, the rest only if needed.
const COOKIES_WARN = 6000;  // bytes sent with every request; servers refuse around 8000
const COOKIES_KEEP = 3500;  // what is left after a clean-up
const COOKIE_FIX_WINDOW_MS = 10 * 60 * 1000;

const cookieBytes = (c) => new TextEncoder().encode(`${c.name}=${c.value}; `).length;
const cookiesTotal = (cookies) => cookies.reduce((n, c) => n + cookieBytes(c), 0);

/** The cookies the browser sends to this address (null when the browser doesn't let us read them). */
async function cookiesSentTo(url, storeId) {
  if (!chrome.cookies) return null;
  const base = storeId ? { url, storeId } : { url };
  // Firefox: also the cookies kept apart per site (isolation, partitions); Chrome refuses the options it doesn't know
  for (const extra of [{ firstPartyDomain: null, partitionKey: {} }, { partitionKey: {} }, {}]) {
    try { return await chrome.cookies.getAll({ ...base, ...extra }); } catch (_) { /* next form */ }
  }
  return null;
}

async function removeCookie(c) {
  const details = { url: `http${c.secure ? "s" : ""}://${c.domain.replace(/^\./, "")}${c.path}`, name: c.name };
  if (c.storeId) details.storeId = c.storeId;
  if (c.firstPartyDomain !== undefined) details.firstPartyDomain = c.firstPartyDomain;
  if (c.partitionKey) details.partitionKey = c.partitionKey;
  try { return !!(await chrome.cookies.remove(details)); } catch (_) { return false; }
}

/** Make a site's cookies small again: the biggest first until little is left, or all of them. */
async function slimCookies(url, { all = false, storeId } = {}) {
  const cookies = await cookiesSentTo(url, storeId);
  if (!cookies) return null;
  const before = cookiesTotal(cookies);
  let after = before;
  const removed = [];
  for (const c of [...cookies].sort((a, b) => cookieBytes(b) - cookieBytes(a))) {
    if (!all && after <= COOKIES_KEEP) break;
    if (await removeCookie(c)) { after -= cookieBytes(c); removed.push(`${c.name.slice(0, 40)}:${cookieBytes(c)}`); }
  }
  return { before, after, removed };
}

/** Cookie names and sizes only, never their content. */
async function logCookies(event, url, r, extra = {}) {
  let host = "";
  try { host = new URL(url).hostname; } catch (_) { /* */ }
  try {
    await api("POST", "/ext/log", { event, platform: rentPlatformOf(host), host, before: r ? r.before : null, after: r ? r.after : null,
                                    removed: r ? r.removed.slice(0, 8).join(" ") : "", version: RENT_VERSION, ...extra });
  } catch (_) { /* */ }
}

/** Before rent opens a page: cookies close to the limit are slimmed first, so the page isn't refused. */
async function keepCookiesSmall(url) {
  try {
    if (!rentIsPlatformHost(new URL(url).hostname)) return;
    const cookies = await cookiesSentTo(url);
    if (!cookies || cookiesTotal(cookies) < COOKIES_WARN) return;
    const r = await slimCookies(url);
    if (r && r.removed.length) await logCookies("cookies_slimmed", url, r, { before_page: true });
  } catch (_) { /* never blocks the page */ }
}

/** A page of a rental site answered "request headers too large": clean up, the page reloads itself after. */
async function fixCookiesTooBig(tab) {
  const url = tab.url || "";
  let host = "";
  try { host = new URL(url).hostname; } catch (_) { /* */ }
  if (!rentIsPlatformHost(host)) return { fixed: false };
  const { cookieFix } = await local.get("cookieFix");
  const all = cookieFix || {};
  const tries = (all[host] || []).filter((t) => Date.now() - t < COOKIE_FIX_WINDOW_MS);
  if (tries.length >= 2) { // slimmed, then emptied, and the site still refuses: not something we can repair
    await logCookies("cookies_stuck", url, null);
    return { fixed: false };
  }
  let everything = tries.length > 0;
  let r = await slimCookies(url, { all: everything, storeId: tab.cookieStoreId });
  if (r && !r.removed.length && !everything) { // already small: the big ones aren't where we thought
    everything = true;
    r = await slimCookies(url, { all: true, storeId: tab.cookieStoreId });
  }
  if (!r || !r.removed.length) {
    await logCookies("cookies_stuck", url, r);
    return { fixed: false };
  }
  await local.set({ cookieFix: { ...all, [host]: [...tries, Date.now()] } });
  await withState((run) => { // the page loads again: give its task the time it had
    if (run.tasks && run.tasks.tabId === tab.id) run.tasks.since = Date.now();
    if (run.checks && run.checks.tabId === tab.id) run.checks.since = Date.now();
  });
  await logCookies("cookies_slimmed", url, r, { everything });
  const label = RENT_PLATFORMS[rentPlatformOf(host)]?.label || host;
  notify(`${label}: cookies cleaned`, everything
    ? "The site refused your browser because its cookies were too big. They were all removed: log in again if it asks."
    : "The site refused your browser because its cookies were too big. rent removed the biggest ones.");
  return { fixed: true, everything, removed: r.removed.length };
}

// ------------------------------------------------------------------ messages

function originOf(url) {
  try { return new URL(url).origin; } catch (_) { return ""; }
}

async function handle(msg, sender) {
  const tabId = sender.tab ? sender.tab.id : null;
  // the popup (or the popup opened as a tab): its URL is inside this extension; content scripts' URL never is
  const fromExtensionPage = sender.id === chrome.runtime.id && (sender.url || "").startsWith(chrome.runtime.getURL(""));

  switch (msg.type) {
    // ---- content script on a platform page
    case "context": {
      const run = await readState();
      const j = tabId != null ? jobByTab(run, tabId) : null;
      if (j) {
        return { mode: "job", job: j.job, phase: j.phase, settings: j.settings, loginTried: j.loginTried,
                 hasCreds: !!(await credentialsFor(j.job.platform)) };
      }
      if (run.checks && run.checks.tabId === tabId) return { mode: "check", platform: run.checks.current };
      const { applied } = await local.get("applied");
      if (run.tasks && run.tasks.current && run.tasks.tabId === tabId) return { mode: run.tasks.current.kind, task: run.tasks.current, applied };
      return { mode: "idle", applied };
    }
    case "phase": {
      await withState((run) => {
        const j = jobByTab(run, tabId);
        if (!j) return;
        j.phase = msg.phase;
        if (msg.chosen !== undefined) j.chosen = msg.chosen; // the text in the box (version + text)
        if (msg.loginTried) j.loginTried = true;
        if (msg.phase === "logging_in") j.loginSteps = (j.loginSteps || 0) + 1;
        if (j.loginSteps > 5) j.loginTried = true; // login pages looping: hand over to you
        j.waitingSince = msg.waiting ? (j.waitingSince || Date.now()) : null;
      });
      return { ok: true };
    }
    case "progress": {
      const run = await readState();
      const j = jobByTab(run, tabId);
      if (!j) return { ok: false };
      const waiting = ["captcha", "needs_login", "needs_click"].includes(msg.status);
      await withState((r) => {
        const x = r.jobs[j.job.id];
        if (x) x.waitingSince = waiting ? (x.waitingSince || Date.now()) : null;
      });
      const serverStatus = msg.status === "needs_click" ? "working" : msg.status;
      try { await api("POST", `/ext/jobs/${j.job.id}/progress`, { status: serverStatus, detail: (msg.detail || "").slice(0, 400) }); } catch (_) { /* */ }
      if (waiting && !msg.heartbeat) {
        focusTab(tabId);
        const label = RENT_PLATFORMS[j.job.platform]?.label || j.job.platform;
        notify(msg.status === "captcha" ? `Captcha on ${label}` : msg.status === "needs_login" ? `Log in to ${label}` : "Your turn", msg.detail || "");
      }
      if (msg.status === "needs_login") reportConnection(j.job.platform, "logged_out");
      return { ok: true };
    }
    case "result": {
      const run = await readState();
      const j = jobByTab(run, tabId);
      if (!j) return { ok: false };
      await finishJob(j.job.id, msg.status, msg.detail, msg.loggedIn, msg.threadUrl, msg.extra || {}); // the result first, then the rest
      if (msg.loggedIn) await reportConnection(j.job.platform, "connected");
      return { ok: true };
    }
    case "thread": {
      const report = msg.report || {};
      const run = await readState();
      const isTask = run.tasks && run.tasks.tabId === tabId && run.tasks.current;
      if (!isTask) { // passive (you're browsing): at most once a minute per thread
        const last = recentThreads.get(report.url) || 0;
        if (Date.now() - last < 60000) return { ok: true, skipped: true };
        recentThreads.set(report.url, Date.now());
      }
      const r = await postThread(report);
      if (isTask && run.tasks.current.kind === "sync") await finishTask(tabId);
      return r;
    }
    case "ext_log": { // a short activity log to your rent server (no message text)
      const { type: _t, ...detail } = msg;
      try { await api("POST", "/ext/log", { ...detail, version: RENT_VERSION, task: (await readState()).tasks?.current?.kind || null }); } catch (_) { /* */ }
      return { ok: true };
    }
    case "task_alive":
      await withState((run) => { if (run.tasks && run.tasks.tabId === tabId) run.tasks.since = Date.now(); });
      return { ok: true };
    case "thread_link_found": // a conversation of the inbox matched one of your applications: link it now
      try { await api("POST", "/ext/thread-links", { platform: msg.platform, links: msg.links || [] }); } catch (_) { /* */ }
      return { ok: true };
    case "thread_links": {
      try { await api("POST", "/ext/thread-links", { platform: msg.platform, links: msg.links || [] }); } catch (_) { /* */ }
      await finishTask(tabId);
      return { ok: true };
    }
    case "inbox_cache": { // which listing each conversation of an inbox is about (so it's opened only once)
      const { inboxCache } = await local.get("inboxCache");
      const all = inboxCache || {};
      if (msg.learned) {
        all[msg.platform] = { ...(all[msg.platform] || {}), ...msg.learned };
        await local.set({ inboxCache: all });
      }
      return { known: all[msg.platform] || {} };
    }
    case "task_done":
      // a conversation that couldn't be read: tell rent, so it waits before retrying instead of blocking the queue
      if (msg.failed && msg.conversation_id) {
        try { await api("POST", `/ext/threads/${msg.conversation_id}/unreadable`); } catch (_) { /* */ }
      }
      await finishTask(tabId);
      return { ok: true };
    case "task_waiting": {
      await withState((run) => { if (run.tasks && run.tasks.tabId === tabId) { run.tasks.waiting = true; run.tasks.since = Date.now(); } });
      focusTab(tabId);
      notify("Captcha", "Solve it in the open tab: your reply goes out right after.");
      return { ok: true };
    }
    case "reply_result": {
      const x = msg.extra || {};
      const more = {};
      for (const k of ["reason", "limit", "limit_source"]) if (x[k] != null) more[k] = x[k];
      try { await api("POST", `/ext/replies/${msg.id}/result`, { status: msg.status, detail: (msg.detail || "").slice(0, 400), ...more }); } catch (_) { /* */ }
      if (msg.status !== "sent") notify("Reply not confirmed", msg.detail || "Check the conversation on the platform.");
      await finishTask(tabId, { close: msg.status === "sent" });
      return { ok: true };
    }
    case "debug_dom": {
      // the page layout (no text) once per platform/page/version, again when nothing could be read (max daily)
      const key = `${msg.platform}:${msg.page}:${RENT_VERSION}${msg.empty ? ":empty" : ""}`;
      const { debugSent } = await local.get("debugSent");
      const sent = debugSent || {};
      if (sent[key] && (!msg.empty || Date.now() - sent[key] < 86400000)) return { ok: true, skipped: true };
      sent[key] = Date.now();
      await local.set({ debugSent: sent });
      try { await api("POST", "/ext/debug-dom", { platform: msg.platform, page: msg.page, path: msg.path || "", outline: msg.outline || "" }); } catch (_) { /* */ }
      return { ok: true };
    }
    case "credentials": {
      // only to a page of that platform (or the shared MSE login page)
      const host = sender.tab ? new URL(sender.tab.url).hostname : "";
      const p = RENT_PLATFORMS[msg.platform];
      if (!p || !p.hosts.some((h) => host === h || host.endsWith(`.${h}`))) return { creds: null };
      return { creds: await credentialsFor(msg.platform) };
    }
    case "login_state":
      if (msg.platform && RENT_PLATFORMS[msg.platform]) await reportConnection(msg.platform, msg.status, { passive: true, account_label: msg.account_label });
      return { ok: true };
    case "check_result":
      await recordCheck(msg.platform, msg.status, tabId);
      return { ok: true };
    case "cookies_too_big": // the site refuses the page: its cookies outgrew what its server accepts
      if (!sender.tab) return { fixed: false };
      return fixCookiesTooBig(sender.tab);

    // ---- the dashboard (bridge content script on the rent origin)
    case "bridge":
      return bridge(msg, sender);

    // ---- popup
    case "popup_status": {
      if (!fromExtensionPage) return { error: "forbidden" };
      const { config, connections, creds, lastPollAt, lastError, serverSettings } = await local.get(
        ["config", "connections", "creds", "lastPollAt", "lastError", "serverSettings"]);
      const run = await readState();
      return {
        paired: !!config, server: config?.server, email: config?.email, lastPollAt, lastError, settings: serverSettings,
        connections: connections || {}, saved: Object.fromEntries(Object.entries(creds || {}).map(([k, v]) => [k, v.username])),
        running: Object.values(run.jobs).map((j) => ({ id: j.job.id, title: j.job.listing.title, platform: j.job.platform, phase: j.phase })),
        checking: !!run.checks, sitesAllowed: await sitesAllowed(),
      };
    }
    case "popup_pair":
      if (!fromExtensionPage) return { error: "forbidden" };
      return pair(msg.server, msg.code);
    case "popup_unpair":
      if (!fromExtensionPage) return { error: "forbidden" };
      await local.remove(["config", "connections"]);
      try { await chrome.scripting.unregisterContentScripts({ ids: ["rent-bridge"] }); } catch (_) { /* */ }
      return { ok: true };
    case "popup_check":
      if (!fromExtensionPage) return { error: "forbidden" };
      checkAllConnections();
      return { ok: true };
    case "popup_poll":
      if (!fromExtensionPage) return { error: "forbidden" };
      await poll();
      return { ok: true };
    case "popup_save_creds":
    case "popup_delete_creds":
      if (!fromExtensionPage) return { error: "forbidden" };
      return saveCreds(msg.type === "popup_save_creds", msg.platform, msg.username, msg.password);
    default:
      return { error: `unknown message ${msg.type}` };
  }
}

async function saveCreds(save, platform, username, password) {
  if (!RENT_PLATFORMS[platform]) return { error: "unknown platform" };
  const { creds } = await local.get("creds");
  const all = creds || {};
  if (save) {
    if (!username || !password) return { error: "login and password are both needed" };
    all[platform] = { username, password };
  } else {
    delete all[platform];
  }
  await local.set({ creds: all });
  const { connections } = await local.get("connections");
  reportConnection(platform, connections?.[platform]?.status || "unknown");
  return { ok: true };
}

async function bridge(msg, sender) {
  const cfg = await getConfig();
  const origin = originOf(sender.tab?.url || sender.url || "");
  const trusted = !!cfg && originOf(cfg.server) === origin;
  const { action, payload } = msg;
  if (action === "hello") {
    return { installed: true, version: RENT_VERSION, browser: browserName(), paired: trusted, pairedElsewhere: !!cfg && !trusted,
             email: trusted ? cfg.email : null };
  }
  if (action === "pair") {
    // one-click pairing from the dashboard (the bridge only runs on localhost or the paired origin)
    if (!payload?.code) return { error: "missing code" };
    return pair(origin, payload.code);
  }
  if (!trusted) return { error: "This dashboard isn't the one this browser is paired with." };
  switch (action) {
    case "check_connections":
      checkAllConnections();
      return { ok: true };
    case "connections": {
      const { connections } = await local.get("connections");
      return { connections: connections || {} };
    }
    case "list_credentials": {
      const { creds } = await local.get("creds");
      return { saved: Object.fromEntries(Object.entries(creds || {}).map(([k, v]) => [k, v.username])) };
    }
    case "save_credentials":
      return saveCreds(true, payload?.platform, payload?.username, payload?.password);
    case "delete_credentials":
      return saveCreds(false, payload?.platform);
    case "poll":
      poll();
      return { ok: true };
    default:
      return { error: `unknown action ${action}` };
  }
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  handle(msg || {}, sender).then(sendResponse, (e) => sendResponse({ error: String((e && e.message) || e) }));
  return true; // async response
});

chrome.tabs.onRemoved.addListener(async (tabId) => {
  const run = await readState();
  const j = jobByTab(run, tabId);
  if (j) {
    const status = j.phase === "send_clicked" ? "uncertain" : "failed";
    await finishJob(j.job.id, status, status === "uncertain" ? "The tab was closed right after Send: check your messages on the platform." : "The tab was closed before sending.");
  }
  if (run.checks && run.checks.tabId === tabId && run.checks.current) await recordCheck(run.checks.current, "unknown", null);
  if (run.tasks && run.tasks.tabId === tabId && run.tasks.current) {
    if (run.tasks.current.kind === "reply") {
      try { await api("POST", `/ext/replies/${run.tasks.current.id}/result`, { status: "failed", detail: "The tab was closed before the reply was sent." }); } catch (_) { /* */ }
    }
    await finishTask(tabId, { close: false });
  }
});

chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === POLL_ALARM) poll();
});

async function boot() {
  const cfg = await getConfig();
  if (cfg) {
    await ensureAlarm();
    await registerBridge(cfg.server);
  }
}
chrome.permissions.onAdded.addListener(async () => {
  const cfg = await getConfig();
  if (cfg) registerBridge(cfg.server); // permission granted after pairing (Firefox asks separately)
});
chrome.runtime.onStartup.addListener(boot);
chrome.runtime.onInstalled.addListener(boot);
boot();
