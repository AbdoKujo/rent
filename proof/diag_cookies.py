"""Why does a request from the extension's background still get the anti-bot page after a tab passed it?
Opens the site in a tab of the proof profile, then lists its cookies (names and flags only, never values) and asks
the same page again from the background. Read-only.

    python diag_cookies.py <profile_dir> <site_url> <fetch_url>
"""
import asyncio
import json
import sys
from pathlib import Path

from playwright.async_api import async_playwright


def fresh_code(profile: Path) -> None:
    """Chromium keeps running a cached copy of an unpacked extension's service worker, even after its version
    changed (measured 23/11): drop that cache, the cookies and storage stay."""
    import shutil
    shutil.rmtree(profile / "Default" / "Service Worker", ignore_errors=True)

EXT = Path(__file__).resolve().parent / "extension"

FETCH = """async ([url, headers]) => {
  const r = await fetch(url, {credentials: 'include', cache: 'no-store', headers: headers || {}});
  const t = await r.text();
  return {status: r.status, bytes: t.length, anubis: /anubis/i.test(t.slice(0, 4000)), datadome: /captcha-delivery|datadome/i.test(t.slice(0, 3000)),
          title: (t.match(/<title>([^<]*)/) || [])[1] || null};
}"""


async def main():
    profile, site, url = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
    fresh_code(profile)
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
        await sw.evaluate("chrome.alarms.clearAll()")  # no scheduled round during the diagnosis
        print("background before:", await sw.evaluate(FETCH, [url, None]))
        print("background languages:", await sw.evaluate("navigator.languages"))
        page = await ctx.new_page()
        req_headers = {}
        page.on("request", lambda r: req_headers.update({r.url: r.headers}) if r.is_navigation_request() else None)
        await page.goto(site, wait_until="domcontentloaded")
        for _ in range(30):
            await page.wait_for_timeout(1000)
            title = (await page.title()).lower()
            if not any(w in title for w in ("bot", "robot", "oh non", "moment", "anubis")):
                break
        await page.wait_for_timeout(3000)
        print("tab title:", await page.title())
        for c in await ctx.cookies(site):
            print("  cookie", json.dumps({k: c[k] for k in ("name", "domain", "path", "sameSite", "secure", "httpOnly")}))
        nav = next(iter(req_headers.values()), {})
        print("tab navigation headers:", {k: v for k, v in nav.items() if k in ("user-agent", "accept-language", "accept-encoding", "sec-ch-ua")})
        print("background after:", await sw.evaluate(FETCH, [url, None]))
        lang = nav.get("accept-language", "fr-FR")
        print(f"background after, Accept-Language {lang!r}:", await sw.evaluate(FETCH, [url, {"Accept-Language": lang}]))
        print("same request from the tab:", await page.evaluate(FETCH, [url, None]))
        for h in await sw.evaluate("sentHeaders"):
            print("  background sent", json.dumps(h, ensure_ascii=False))
        await ctx.close()


asyncio.run(main())
