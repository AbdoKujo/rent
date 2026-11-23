// The proof page: reads what the background kept (chrome.storage.local) and shows it.
const PLATFORMS = ["crous", "lokaviz", "pap", "lacartedescolocs", "leboncoin"];
const LABELS = { crous: "Crous", lokaviz: "Lokaviz", pap: "PAP", lacartedescolocs: "La Carte des Colocs", leboncoin: "Leboncoin" };

const $ = (sel) => document.querySelector(sel);
const time = (iso) => (iso ? new Date(iso).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "medium" }) : "-");

function cell(row, text, cls) {
  const td = row.insertCell();
  td.textContent = text === undefined || text === null || text === "" ? "-" : String(text);
  if (cls) td.className = cls;
  return td;
}

async function load() {
  const data = await chrome.storage.local.get(["proof:runs", "proof:requests", "proof:events"]);
  const runs = data["proof:runs"] || [];
  const requests = data["proof:requests"] || [];

  const summary = $("#summary tbody");
  summary.replaceChildren();
  for (const p of PLATFORMS) {
    const mine = runs.filter((r) => r.platform === p);
    const last = mine[mine.length - 1];
    const refused = mine.filter((r) => !r.ok && r.kind === "blocked").length;
    const row = summary.insertRow();
    cell(row, LABELS[p]);
    cell(row, mine.length);
    cell(row, mine.filter((r) => r.ok).length, mine.length && mine.every((r) => r.ok) ? "ok" : "");
    cell(row, refused, refused ? "bad" : "");
    cell(row, last ? time(last.started_at) : "-");
    cell(row, last?.found);
    cell(row, last?.new);
    cell(row, last ? Object.keys(last.postcodes || {}).filter((pc) => pc !== "?").length + " postcodes" : "-");
    const err = [...mine].reverse().find((r) => !r.ok);
    cell(row, err ? `${err.kind}: ${err.error}` : "", err ? "bad" : "muted");
  }

  const tbody = $("#runs tbody");
  tbody.replaceChildren();
  for (const r of [...runs].reverse().slice(0, 60)) {
    const row = tbody.insertRow();
    cell(row, time(r.started_at));
    cell(row, LABELS[r.platform] || r.platform);
    cell(row, r.ok ? (r.incomplete ? "answered, partial" : "answered") : `${r.kind}: ${r.error}`, r.ok ? (r.incomplete ? "warn" : "ok") : "bad");
    cell(row, r.found);
    cell(row, r.new);
    cell(row, `${(r.ms / 1000).toFixed(1)} s`);
    const td = row.insertCell();
    for (const s of r.sample || []) {
      const a = document.createElement("a");
      a.href = s.url;
      a.target = "_blank";
      a.rel = "noreferrer";
      a.textContent = `${s.title} | ${s.price ?? "?"} € | ${s.postal_code ?? "?"}`;
      td.append(a, document.createElement("br"));
    }
  }

  const reqs = $("#requests tbody");
  reqs.replaceChildren();
  for (const q of [...requests].reverse().slice(0, 120)) {
    const row = reqs.insertRow();
    cell(row, time(q.at));
    cell(row, LABELS[q.platform] || q.platform);
    cell(row, `${q.method} ${q.host}${q.path}`);
    cell(row, q.status, q.status === 200 ? "ok" : "bad");
    cell(row, q.ms !== undefined ? `${q.ms} ms` : "");
    cell(row, [q.via === "tab" ? "from a tab of the site" : "from the background", q.refused && "refused, asked again from a tab",
      q.challenge && "challenge page", q.datadome && "DataDome", q.error]
      .filter(Boolean).join(", "), "muted");
  }
}

$("#run").addEventListener("click", async () => {
  $("#status").textContent = "Running: a round takes one to three minutes...";
  const r = await chrome.runtime.sendMessage({ type: "run" });
  $("#status").textContent = r?.ok ? (r.runs ? "Done." : "A round is already running.") : `Failed: ${r?.error}`;
  load();
});

$("#export").addEventListener("click", async () => {
  const data = await chrome.storage.local.get(null);
  const blob = new Blob([JSON.stringify(data, null, 1)], { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `rent-proof-${new Date().toISOString().slice(0, 16).replace(/[:T]/g, "-")}.json`;
  a.click();
});

$("#clear").addEventListener("click", async () => {
  if (!confirm("Clear every result kept by the proof?")) return;
  await chrome.runtime.sendMessage({ type: "clear" });
  load();
});

load();
setInterval(load, 15000);
