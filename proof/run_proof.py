"""Run the proof extension in a real Chromium (Playwright), from this PC, and print what each platform answered.

    python run_proof.py <profile_dir> [rounds] [minutes_between] [--seed-pap <pap_order.json>]

The window is real (not headless: a headless browser announces itself) but placed off-screen. The profile is kept
between runs, like a real user's browser (cookies, anti-bot tokens). Read-only: the extension never sends anything.
"""
import asyncio
import json
import sys
import time
from pathlib import Path

from playwright.async_api import async_playwright


def fresh_code(profile: Path) -> None:
    """Chromium keeps running a cached copy of an unpacked extension's service worker, even after its version
    changed (measured 23/11): drop that cache, the cookies and storage stay."""
    import shutil
    shutil.rmtree(profile / "Default" / "Service Worker", ignore_errors=True)

HERE = Path(__file__).resolve().parent
EXT = HERE / "extension"


def summary(reports, requests):
    for r in reports:
        pcs = {k: v for k, v in (r.get("postcodes") or {}).items() if k != "?"}
        state = "ok" if r["ok"] else f"FAILED {r.get('kind')}: {r.get('error')}"
        print(f"  {r['platform']:<17} {state:<60} found {r['found']:>4}  new {r['new']:>4}  "
              f"{r['ms'] / 1000:5.1f} s  {len(pcs)} postcodes{'  partial' if r.get('incomplete') else ''}")
    by = {}
    for q in requests:
        key = (q.get("platform"), q.get("method"), q.get("host"), q.get("via"), q.get("status"))
        by[key] = by.get(key, 0) + 1
    for (p, m, h, v, s), n in sorted(by.items(), key=lambda kv: str(kv[0])):
        print(f"    {p:<17} {m:<4} {h:<32} {v:<10} HTTP {s}  x{n}")


async def main():
    profile = Path(sys.argv[1])
    rounds = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    gap = float(sys.argv[3]) if len(sys.argv) > 3 else 10
    seed = Path(sys.argv[sys.argv.index("--seed-pap") + 1]) if "--seed-pap" in sys.argv else None
    fresh_code(profile)
    async with async_playwright() as p:
        probe = await p.chromium.launch(headless=True)
        version = probe.version
        await probe.close()
        ua = f"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{version.split('.')[0]}.0.0.0 Safari/537.36"
        ctx = await p.chromium.launch_persistent_context(
            str(profile), headless=False, locale="fr-FR", timezone_id="Europe/Paris",
            args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}",
                  "--disable-blink-features=AutomationControlled", "--window-position=-2400,-2400",
                  "--window-size=1280,860", f"--user-agent={ua}"],
        )
        sw = ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event("serviceworker", timeout=20000)
        print("extension:", sw.url.split("/")[2], "| Chromium", version)
        if seed:
            orders = json.loads(seed.read_text(encoding="utf-8"))
            await sw.evaluate("o => chrome.storage.local.set({'engine:pap:orders': o})", orders)
            print("PAP list order seeded:", {k[-60:]: len(v) for k, v in orders.items()})
        for n in range(rounds):
            if n:
                print(f"waiting {gap} min ...")
                await asyncio.sleep(gap * 60)
            t0 = time.time()
            await sw.evaluate("chrome.storage.local.remove(['proof:requests','proof:events'])")
            reports = await sw.evaluate("runRound('harness')")
            data = await sw.evaluate("chrome.storage.local.get(['proof:requests','proof:events'])")
            print(f"round {n + 1} ({time.strftime('%H:%M:%S')}, {time.time() - t0:.0f} s):")
            summary(reports, data.get("proof:requests") or [])
            for e in data.get("proof:events") or []:
                if e.get("event") in ("challenge", "site_tab", "switch_to_tab", "pap_place", "pap_place_failed", "partial", "rules_failed", "rule_failed"):
                    print("    event", json.dumps(e, ensure_ascii=False)[:300])
        dump = await sw.evaluate("chrome.storage.local.get(null)")
        (profile.parent / "proof_state.json").write_text(json.dumps(dump, ensure_ascii=False, indent=1), encoding="utf-8")
        await ctx.close()


asyncio.run(main())
