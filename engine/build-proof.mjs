// Builds the proof extension: the engine + proof/src/background.ts -> proof/extension/background.js (one classic
// script: Chrome loads it as the service worker, Firefox as a background script). Run from engine/: npm run build:proof
import { build } from "esbuild";
import { existsSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = join(dirname(fileURLToPath(import.meta.url)), "..", "proof");
const plan = join(here, "plan.json");
if (!existsSync(plan)) {
  // no plan from the Python edition: Paris only, the default budgets
  const paris = { kind: "solo_apartment", city: "Paris", postal_codes: ["75000"], communes: [], zones: [], max_rent: 1000, override: {} };
  writeFileSync(plan, JSON.stringify({
    crous: [paris], lokaviz: [paris], pap: [paris], lacartedescolocs: [paris],
    leboncoin: [paris, { ...paris, kind: "room_in_coloc", max_rent: 900 }],
  }, null, 1));
  console.log("no plan.json: wrote a Paris-only plan");
}

await build({
  entryPoints: [join(here, "src", "background.ts")],
  outfile: join(here, "extension", "background.js"),
  bundle: true,
  format: "iife",
  target: ["chrome120", "firefox128"],
  legalComments: "none",
  logLevel: "info",
});
