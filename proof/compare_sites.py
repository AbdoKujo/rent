"""Compare what the proof's last round found with what each platform's own website shows for the same search
(How I Think #1), and with what the Python rent has stored. Read-only.

    python compare_sites.py <profile_dir> <proof_state.json> <plan.json> <rent.db>
"""
import asyncio
import json
import re
import shutil
import sqlite3
import sys
from pathlib import Path

from playwright.async_api import async_playwright

EXT = Path(__file__).resolve().parent / "extension"


def last_ids(state, platform):
    runs = [r for r in state.get("proof:runs", []) if r["platform"] == platform and r["ok"]]
    return runs[-1]["ids"] if runs else []


def pap_url(q):
    places = [(439, "paris-75")] + sorted((p["id"], p["slug"]) for p in q["override"].get("pap_places", {}).values())
    places = sorted(places)
    geo = f"{places[0][1]}-" + "".join(f"g{i}" for i, _ in places)
    return f"https://www.pap.fr/annonce/locations-appartement-{geo}-jusqu-a-{int(q['max_rent'])}-euros"


async def main():
    profile, state, plan, db = Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")), \
        json.loads(Path(sys.argv[3]).read_text(encoding="utf-8")), sys.argv[4]
    shutil.rmtree(profile / "Default" / "Service Worker", ignore_errors=True)
    runs = [r for r in state.get("proof:runs", []) if r["platform"] == "pap"]
    print("PAP rounds:", [(r["started_at"][11:19], r["found"], r["new"], sorted(set(r["ids"]) - set(p["ids"]))) for p, r in zip(runs, runs[1:])])
    rent = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    async with async_playwright() as p:
        probe = await p.chromium.launch(headless=True)
        version = probe.version.split(".")[0]
        await probe.close()
        ua = f"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{version}.0.0.0 Safari/537.36"
        ctx = await p.chromium.launch_persistent_context(
            str(profile), headless=False, locale="fr-FR", timezone_id="Europe/Paris",
            args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}", "--disable-blink-features=AutomationControlled",
                  "--window-position=-2400,-2400", "--window-size=1280,860", f"--user-agent={ua}"])
        sw = ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event("serviceworker")
        await sw.evaluate("chrome.alarms.clearAll()")
        page = await ctx.new_page()

        # PAP: the website's own page 1 for the same search
        url = pap_url(plan["pap"][0])
        await page.goto(url, wait_until="domcontentloaded")
        await page.wait_for_timeout(2500)
        html = await page.content()
        site = []
        for m in re.finditer(r'class="[^"]*search-list-item-alt[^"]*".*?href="(/annonces/[^"]+-r(\d{6,}))"', html, re.S):
            if m.group(2) not in site and not re.match(r"/annonces/(garage|parking|bureau|local|terrain|boutique|commerce|cave|entrepot)", m.group(1)):
                site.append(m.group(2))
        mine = last_ids(state, "pap")
        print(f"\nPAP website page 1 ({url[-70:]}): {len(site)} housing cards; proof found {len(mine)}; "
              f"on the page but not in the proof: {sorted(set(site) - set(mine))}; in the proof but not on page 1: {len(set(mine) - set(site))}")

        # La Carte des Colocs: the website's own list_results answer for Paris
        answers = []

        async def on_response(r):
            if "listing_search/list_results" in r.url:
                try:
                    answers.append(await r.json())
                except Exception:  # noqa: BLE001
                    pass

        page.on("response", lambda r: asyncio.ensure_future(on_response(r)))
        await page.goto("https://www.lacartedescolocs.fr/colocations/fr/ile-de-france/paris", wait_until="domcontentloaded")
        await page.wait_for_timeout(6000)
        site = [str(i["id"]) for a in answers[:1] for i in json.loads(a.get("results") or "[]")]
        mine = set(last_ids(state, "lacartedescolocs"))
        print(f"La Carte des Colocs website, Paris, first batch: {len(site)} listings; missing from the proof: {sorted(set(site) - mine)}")

        # Lokaviz: the website's own list page (as a user opens it)
        await page.goto("https://www.lokaviz.fr/rechercher-un-logement/fiche-logement/affichage:liste/order:parution%20desc?bcomm=1&commune_id=18181&comm=Paris%20(75)", wait_until="domcontentloaded")
        for _ in range(20):
            await page.wait_for_timeout(1000)
            if "robot" not in (await page.title()).lower():
                break
        await page.wait_for_timeout(1500)
        site = sorted(set(re.findall(r"logement_id:(\d+)", await page.content())))
        mine = set(last_ids(state, "lokaviz"))
        print(f"Lokaviz website, Paris list: {len(site)} listing ids on the page (cards + side boxes); proof found {len(mine)}; "
              f"proof ids not on the page: {sorted(mine - set(site))}")
        await ctx.close()

    print("\nWhat the Python rent has stored of what the proof found:")
    for platform in ("lokaviz", "pap", "lacartedescolocs", "leboncoin"):
        ids = last_ids(state, platform)
        if not ids:
            continue
        marks = ",".join("?" * len(ids))
        known = {r[0] for r in rent.execute(f"select source_id from listings where source=? and source_id in ({marks})", [platform, *ids])}
        print(f"  {platform:<17} {len(known)}/{len(ids)} already stored by the Python rent; not stored: {sorted(set(ids) - known)[:10]}")


asyncio.run(main())
