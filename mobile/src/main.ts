/**
 * rent on a phone, first screen: one round of the engine's crawl, each platform once, with the crawl plan, and what
 * each platform answered (counts, statuses, postcodes; never page text). Read-only.
 */
import { Capacitor } from "@capacitor/core";
import { crawlPlatform, type CrawlReport, type PlannedQuery } from "../../engine/src/crawl";
import planJson from "../plan.json";
import { makeEnv, store, type RequestRow } from "./env";

const PLATFORMS = ["crous", "lokaviz", "pap", "lacartedescolocs", "leboncoin"];
const LABELS: Record<string, string> = {
  crous: "Crous", lokaviz: "Lokaviz", pap: "PAP", lacartedescolocs: "La Carte des Colocs", leboncoin: "Leboncoin",
};
const PLAN = planJson as unknown as Record<string, PlannedQuery[]>;
const RUNS_CAP = 300;

const $ = <T extends HTMLElement>(sel: string) => document.querySelector(sel) as T;

function el(tag: string, text?: string, cls?: string): HTMLElement {
  const e = document.createElement(tag);
  if (text !== undefined) e.textContent = text;
  if (cls) e.className = cls;
  return e;
}

const time = (iso: string) => new Date(iso).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });

async function render(): Promise<void> {
  const runs = (await store.get<CrawlReport[]>("mobile:runs")) || [];
  const requests = (await store.get<RequestRow[]>("mobile:requests")) || [];
  const box = $("#platforms");
  box.replaceChildren();
  for (const p of PLATFORMS) {
    const mine = runs.filter((r) => r.platform === p);
    const last = mine[mine.length - 1];
    const card = el("div", undefined, "card");
    const head = el("div", undefined, "row");
    head.append(el("strong", LABELS[p]));
    head.append(last
      ? el("span", last.ok ? (last.incomplete ? "answered, partial" : "answered") : last.kind || "failed", last.ok ? (last.incomplete ? "warn" : "ok") : "bad")
      : el("span", "not run yet", "muted"));
    card.append(head);
    if (last) {
      const areas = Object.keys(last.postcodes || {}).filter((pc) => pc !== "?").length;
      card.append(el("div", `${last.found} found, ${last.new} new, ${areas} postcodes, ${(last.ms / 1000).toFixed(1)} s, ${time(last.started_at)}`, "muted"));
      if (!last.ok) card.append(el("div", last.error || "", "muted"));
      card.append(el("div", `${mine.filter((r) => r.ok).length} of ${mine.length} rounds answered`, "muted"));
      for (const s of last.sample.slice(0, 3)) {
        const a = el("a", `${s.title} | ${s.price ?? "?"} € | ${s.postal_code ?? "?"}`) as HTMLAnchorElement;
        a.href = s.url;
        a.target = "_blank";
        card.append(el("div"), a);
      }
    }
    box.append(card);
  }
  const reqs = $("#requests");
  reqs.replaceChildren();
  for (const q of [...requests].reverse().slice(0, 60)) {
    const notes = [q.challenge && "challenge page", q.datadome && "DataDome", q.error].filter(Boolean).join(", ");
    reqs.append(el("div", `${time(q.at)} ${LABELS[q.platform] || q.platform}: ${q.method} ${q.host}${q.path} | HTTP ${q.status} | ${q.ms} ms${notes ? ` | ${notes}` : ""}`, "req"));
  }
}

async function append<T>(key: string, rows: T[], cap: number): Promise<void> {
  const list = (await store.get<T[]>(key)) || [];
  await store.set(key, [...list, ...rows].slice(-cap));
}

async function runRound(): Promise<void> {
  const button = $<HTMLButtonElement>("#run");
  button.disabled = true;
  const state = { platform: "", requests: [] as RequestRow[], events: [] as Record<string, unknown>[] };
  const env = makeEnv(state);
  try {
    for (const platform of PLATFORMS) {
      state.platform = platform;
      $("#status").textContent = `Reading ${LABELS[platform]}...`;
      const { report } = await crawlPlatform(env, platform, PLAN[platform] || [], { firstSinceHours: 6 });
      await append("mobile:runs", [report], RUNS_CAP);
      await append("mobile:requests", state.requests.splice(0), 600);
      await render();
      await env.sleep(3000 + Math.random() * 3000);
    }
    $("#status").textContent = `Done, ${new Date().toLocaleTimeString("fr-FR")}.`;
  } catch (exc) {
    $("#status").textContent = `Stopped: ${exc}`;
  } finally {
    button.disabled = false;
  }
}

$("#run").addEventListener("click", runRound);
if (!Capacitor.isNativePlatform()) {
  $("#status").textContent = "Opened in a desktop browser: the platforms can only be read from the app on a phone.";
}
render();
