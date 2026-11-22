"""Playwright helpers for crawling (anti-bot pass-through). Applying happens in the user's own
browser through the extension, never here."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from playwright.async_api import Browser, BrowserContext, Page, async_playwright

from ..config import get_settings

log = logging.getLogger(__name__)


@asynccontextmanager
async def browser_page(
    storage_state: dict | None = None, headless: bool | None = None
) -> AsyncIterator[tuple[BrowserContext, Page]]:
    s = get_settings()
    async with async_playwright() as p:
        browser: Browser = await p.chromium.launch(
            headless=s.browser_headless if headless is None else headless
        )
        context = await browser.new_context(
            user_agent=s.user_agent,
            locale="fr-FR",
            timezone_id="Europe/Paris",
            viewport={"width": 1366, "height": 900},
            storage_state=storage_state or None,
        )
        page = await context.new_page()
        try:
            yield context, page
        finally:
            await context.close()
            await browser.close()


async def pass_anubis(url: str, timeout_s: int = 45) -> dict[str, str]:
    """Load a page protected by Anubis (proof-of-work) and return its cookies.

    Anubis rejects "HeadlessChrome" user agents, so we always send a normal one.
    The auth cookie can then be reused with plain httpx (same UA + IP).
    """
    async with browser_page() as (context, page):
        await page.goto(url, wait_until="domcontentloaded")
        for _ in range(timeout_s):
            title = (await page.title()).lower()
            if "bot" not in title and "anubis" not in page.url and "oh non" not in title:
                break
            await page.wait_for_timeout(1000)
        await page.wait_for_load_state("networkidle")
        cookies = {c["name"]: c["value"] for c in await context.cookies()}
        if not any("anubis-auth" in k for k in cookies):
            raise RuntimeError(f"Anubis challenge not passed (title={await page.title()!r})")
        return cookies
