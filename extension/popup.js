const $ = (id) => document.getElementById(id);
const send = (msg) => new Promise((resolve) => chrome.runtime.sendMessage(msg, (r) => { void chrome.runtime.lastError; resolve(r || {}); }));

const STATUS = {
  connected: ["ok", "logged in"], logged_out: ["bad", "logged out"], captcha: ["warn", "captcha"],
  blocked: ["bad", "blocked"], error: ["bad", "error"], unknown: ["", "not checked"],
};

function toOrigin(server) {
  let s = (server || "").trim();
  if (!s) return null;
  if (!/^https?:\/\//.test(s)) s = `https://${s}`;
  try { return new URL(s).origin; } catch (_) { return null; }
}

function ago(ts) {
  if (!ts) return "never";
  const s = Math.round((Date.now() - ts) / 1000);
  return s < 60 ? `${s}s ago` : s < 3600 ? `${Math.round(s / 60)} min ago` : `${Math.round(s / 3600)} h ago`;
}

function pill(el, kind, text) {
  el.className = `pill ${kind}`;
  el.textContent = text;
}

async function prefillFromTab() {
  // If the rent dashboard is the active tab, read the server address and the pairing code it shows.
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab || !/^https?:/.test(tab.url || "")) return;
    const [{ result }] = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: () => {
        const el = document.querySelector("[data-rent-pairing-code]");
        const app = document.querySelector('meta[name="rent-app"]');
        return { origin: location.origin, code: el ? el.getAttribute("data-rent-pairing-code") : null, isRent: !!app };
      },
    });
    if (result && result.isRent) {
      if (!$("server").value) $("server").value = result.origin;
      if (result.code && !$("code").value) $("code").value = result.code;
    }
  } catch (_) { /* not allowed on this page */ }
}

let lastServer = null;
async function render() {
  const st = await send({ type: "popup_status" });
  lastServer = st.server || null;
  $("pair").hidden = !!st.paired;
  $("main").hidden = !st.paired;
  if (!st.paired) {
    pill($("state"), "", "not connected");
    if (st.lastError) { $("pairErr").hidden = false; $("pairErr").textContent = st.lastError; }
    prefillFromTab();
    return;
  }
  const paused = st.settings && st.settings.paused;
  pill($("state"), st.lastError ? "bad" : paused ? "warn" : "ok", st.lastError ? "offline" : paused ? "sending paused" : "connected");
  $("who").textContent = `${st.email} · ${new URL(st.server).host} · checked ${ago(st.lastPollAt)}`;
  $("err").hidden = !st.lastError;
  $("err").textContent = st.lastError || "";
  $("allow").hidden = st.sitesAllowed !== false;

  const running = $("running");
  running.replaceChildren(...(st.running || []).map((j) => {
    const d = document.createElement("div");
    d.className = "job";
    d.textContent = `Sending on ${RENT_PLATFORMS[j.platform]?.label || j.platform}: ${j.title} (${j.phase})`;
    return d;
  }));

  const list = $("platforms");
  list.replaceChildren(...Object.entries(RENT_PLATFORMS).map(([name, p]) => {
    const li = document.createElement("li");
    const label = document.createElement("span");
    label.className = "grow";
    label.textContent = p.label + (st.saved[name] ? " · login saved" : "");
    const c = st.connections[name];
    const [kind, text] = STATUS[c?.status || "unknown"] || STATUS.unknown;
    const badge = document.createElement("span");
    pill(badge, kind, text);
    badge.title = c?.at ? `checked ${ago(c.at)}` : "";
    const a = document.createElement("a");
    a.href = p.loginUrl;
    a.target = "_blank";
    a.textContent = c?.status === "connected" ? "open" : "log in";
    li.append(label, badge, a);
    return li;
  }));
  $("check").disabled = !!st.checking;
  $("check").textContent = st.checking ? "Checking…" : "Check logins now";

  const sel = $("cpf");
  if (!sel.options.length) {
    for (const [name, p] of Object.entries(RENT_PLATFORMS)) sel.add(new Option(p.label, name));
    sel.addEventListener("change", () => { $("cuser").value = st.saved[sel.value] || ""; $("cpass").value = ""; });
    $("cuser").value = st.saved[sel.value] || "";
  }
}

$("pairBtn").addEventListener("click", () => {
  const server = $("server").value;
  const code = $("code").value.trim();
  const origin = toOrigin(server);
  $("pairErr").hidden = true;
  if (!origin || !code) { $("pairErr").hidden = false; $("pairErr").textContent = "Enter the rent address and the pairing code."; return; }
  // must be called right in the click handler (Firefox): platform sites + your rent server
  const perm = chrome.permissions.request({ origins: [...RENT_PLATFORM_ORIGINS, rentOriginPattern(origin)] }).catch(() => false);
  $("pairBtn").disabled = true;
  $("pairBtn").textContent = "Connecting…";
  // the background finishes the pairing even if this popup closes
  send({ type: "popup_pair", server: origin, code }).then(async (r) => {
    $("pairBtn").disabled = false;
    $("pairBtn").textContent = "Connect this browser";
    if (r.error) { $("pairErr").hidden = false; $("pairErr").textContent = r.error; return; }
    const granted = await perm;
    if (!granted) { $("pairErr").hidden = false; $("pairErr").textContent = "Connected, but the extension wasn't allowed on the rental sites: it can't send until you allow it (click Connect again)."; }
    render();
  });
});

$("allowBtn").addEventListener("click", () => {
  // directly in the click handler (Firefox requires it)
  chrome.permissions.request({ origins: [...RENT_PLATFORM_ORIGINS, rentOriginPattern(lastServer || "http://localhost")] })
    .then(() => send({ type: "popup_poll" })).then(render).catch(() => {});
});

$("unpair").addEventListener("click", async () => {
  if (!confirm("Disconnect this browser from rent? (Remove it in rent's Settings too.)")) return;
  await send({ type: "popup_unpair" });
  render();
});
$("check").addEventListener("click", async () => { await send({ type: "popup_check" }); render(); });
$("poll").addEventListener("click", async () => { $("poll").disabled = true; await send({ type: "popup_poll" }); $("poll").disabled = false; render(); });
$("csave").addEventListener("click", async () => {
  const r = await send({ type: "popup_save_creds", platform: $("cpf").value, username: $("cuser").value.trim(), password: $("cpass").value });
  if (r.error) alert(r.error); else { $("cpass").value = ""; render(); }
});
$("cdel").addEventListener("click", async () => {
  await send({ type: "popup_delete_creds", platform: $("cpf").value });
  $("cuser").value = "";
  $("cpass").value = "";
  render();
});

render();
setInterval(render, 4000);
