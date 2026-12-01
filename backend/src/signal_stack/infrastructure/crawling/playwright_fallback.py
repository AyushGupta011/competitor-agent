from __future__ import annotations

import logging

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import async_playwright

from signal_stack.infrastructure.crawling.robots import USER_AGENT

logger = logging.getLogger(__name__)


async def render_js_page(url: str, timeout_ms: int = 12000) -> tuple[str | None, str | None]:
    """Fallback renderer for JS-heavy pages using headless Chromium via Playwright."""
    try:
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True)
            try:
                context = await browser.new_context(user_agent=USER_AGENT)
                page = await context.new_page()
                await page.goto(url, wait_until="networkidle", timeout=timeout_ms)
                html = await page.content()
                return html, None
            finally:
                await browser.close()
    except PlaywrightError as exc:
        logger.info("playwright_fallback_unavailable url=%s err=%s", url, exc)
        return None, f"playwright_unavailable: {str(exc)[:180]}"
    except OSError as exc:
        logger.info("playwright_os_error url=%s err=%s", url, exc)
        return None, f"playwright_os_error: {str(exc)[:180]}"
