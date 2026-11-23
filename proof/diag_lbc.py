"""The request Leboncoin's own website sends for a search, next to the one rent sends (How I Think #3).
Opens a search page in a tab of the proof profile, records the website's finder/search request (header names, the
non-secret header values, the body), then sends rent's body from the same tab. Read-only, one search each.

    python diag_lbc.py <profile_dir> <plan.json>
"""
import asyncio
import json
import shutil
import sys
from pathlib import Path

from playwright.async_api import async_playwright

EXT = Path(__file__).resolve().parent / "extension"
SECRET = {"cookie", "authorization", "x-datadome-clientid"}

SEND = """async ([body]) => {
  const r = await fetch('https://api.leboncoin.fr/finder/search', {method: 'POST', credentials: 'include',
    headers: {'Content-Type': 'application/json', Accept: 'application/json'}, body: JSON.stringify(body)});
  const t = await r.text();
  let ads = null; try { ads = (JSON.parse(t).ads || []).length } catch (e) {}
  return {status: r.status, ads, datadome: /captcha-delivery|datadome/i.test(t.slice(0, 2000)), t: (t.match(/[?&]t=(\\w+)/) || [])[1] || null};
}"""


async def main():
    profile, plan = Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
    shutil.rmtree(profile / "Default" / "Service Worker", ignore_errors=True)
    q = plan["leboncoin"][-1]  # the flats query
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
        seen = []

        async def on_request(r):
            if "finder/search" in r.url and r.method == "POST":
                h = await r.all_headers()
                seen.append({"headers": {k: (v if k not in SECRET else "<set>") for k, v in h.items()}, "body": r.post_data})

        page.on("request", lambda r: asyncio.ensure_future(on_request(r)))
        statuses = []
        page.on("response", lambda r: statuses.append((r.status, r.url[:90])) if "leboncoin.fr" in r.url and r.request.resource_type in ("document", "fetch", "xhr") else None)
        url = f"https://www.leboncoin.fr/recherche?category=10&locations=d_75&real_estate_type=1,2&price=0-{q['max_rent']}"
        await page.goto(url, wait_until="domcontentloaded")
        await page.wait_for_timeout(8000)
        print("tab title:", await page.title())
        print("tab responses:", statuses[:12])
        cards = await page.locator("[data-qa-id='aditem_container'], a[href*='/ad/locations/']").count()
        print("cards on the page:", cards)
        for s in seen[:2]:
            print("website request headers:", json.dumps(s["headers"], ensure_ascii=False))
            print("website request body:", (s["body"] or "")[:1500])
        body = q["override"]["locations"][0]
        from_tab = await page.evaluate(SEND, [{
            "filters": {"category": {"id": "10"}, "enums": {"ad_type": ["offer"], "real_estate_type": ["1", "2"]},
                        "keywords": {"text": None}, "location": {"locations": body},
                        "ranges": {"price": {"min": 0, "max": q["max_rent"]}}},
            "limit": 35, "limit_alu": 3, "offset": 0, "disable_total": True, "extend": True,
            "listing_source": "direct-search", "sort_by": "time", "sort_order": "desc"}])
        print("rent's body sent from the tab:", from_tab)
        for c in await ctx.cookies("https://www.leboncoin.fr"):
            if "datadome" in c["name"]:
                print("  cookie", json.dumps({k: c[k] for k in ("name", "domain", "sameSite", "secure")}))
        await ctx.close()


asyncio.run(main())
