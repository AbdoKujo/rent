import { existsSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";

const here = dirname(fileURLToPath(import.meta.url));

// The crawl plan: made from the user's own searches by proof/make_plan.py (git-ignored). Without it: Paris only.
const plan = join(here, "plan.json");
if (!existsSync(plan)) {
  const paris = { kind: "solo_apartment", city: "Paris", postal_codes: ["75000"], communes: [], zones: [], max_rent: 1000, override: {} };
  writeFileSync(plan, JSON.stringify({
    crous: [paris], lokaviz: [paris], pap: [paris], lacartedescolocs: [paris],
    leboncoin: [paris, { ...paris, kind: "room_in_coloc", max_rent: 900 }],
  }, null, 1));
}

export default defineConfig({
  root: here,
  base: "./",
  build: { outDir: "dist", emptyOutDir: true, target: "es2022" },
  server: { port: 5175, strictPort: true, fs: { allow: [join(here, "..")] } },
});
