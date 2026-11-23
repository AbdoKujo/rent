# rent engine proof

Can the user's own browser read the five platforms by itself, with no server? This small extension answers that
before the browser edition is built on it (`regle.md` §1). It runs the engine (`engine/`) in its background every 10
minutes with your real crawl plan, **read-only**: it never opens a form, never sends anything, and keeps only counts,
statuses, timings, postcodes and header names (never page text, never a cookie value).

## Build

```powershell
# your crawl plan (optional): from the Python rent's folder, which has the .venv and your real searches
cd C:\Workspace\rent\backend
.venv\Scripts\python.exe -X utf8 C:\Workspace\rent-browser\proof\make_plan.py $env:TEMP\rent-plan.db C:\Workspace\rent-browser\proof\plan.json

cd C:\Workspace\rent-browser\engine; npm install; npm run build:proof     # -> proof/extension/background.js
```

`make_plan.py` reads `rent.db` read-only and works on a copy (`$env:TEMP\rent-plan.db`). Without `plan.json` the build
writes a Paris-only plan. `plan.json` is git-ignored: it comes from your own searches.

## Run it for a day in your Firefox

1. `about:debugging#/runtime/this-firefox` > **Load Temporary Add-on** > `proof/extension/manifest.json`.
   It sits next to the real rent extension without touching it (no content script, its own id).
2. Click its toolbar button: the results page opens. **Run a round now** once, then leave Firefox open.
3. A round opens a background tab of Lokaviz and of Leboncoin for a few seconds (some sites only answer a request made
   from one of their own pages), then closes them.
4. After a day: **Export results (JSON)** and give the file to Claude, who compares it with each platform's website.

Firefox forgets a temporary add-on when it closes: load it again after a restart (the results are lost with it).
Tried on 23/11 in Firefox 160 (temporary add-on, fresh profile, one round): the 5 platforms answer, no refusal.

## Run it in Chromium from a script (what Claude does)

```powershell
C:\Workspace\rent\backend\.venv\Scripts\python.exe -X utf8 proof\run_proof.py <profile_dir> [rounds] [minutes_between] [--seed-pap C:\Workspace\rent\backend\data\pap_order.json]
```

A real (not headless) Chromium window placed off-screen, with a profile kept between runs. `compare_sites.py` compares
the last round with each platform's own website and with what the Python rent stored; `diag_cookies.py` and
`diag_lbc.py` are the diagnoses that found why Lokaviz and Leboncoin need a tab of their site.
