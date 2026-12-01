from __future__ import annotations

import asyncio
import logging
import time
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse

import httpx
import trafilatura
from bs4 import BeautifulSoup

from signal_stack.domain.ports import FetchedPage, WebCrawlerPort
from signal_stack.infrastructure.crawling.playwright_fallback import render_js_page
from signal_stack.infrastructure.crawling.robots import USER_AGENT, RobotsTxtChecker
from signal_stack.infrastructure.parsing.internal_files import parse_internal_file

logger = logging.getLogger(__name__)

_TRACKING_PARAMS = {"fbclid", "gclid", "mc_cid", "mc_eid", "ref"}
_HIGH_SIGNAL_PATH_HINTS = (
    "about",
    "company",
    "service",
    "product",
    "solution",
    "pricing",
    "feature",
    "university",
    "universities",
    "student",
    "partner",
    "blog",
    "news",
    "faq",
    "contact",
)


def canonicalize_url(raw_url: str) -> str:
    url = raw_url.strip()
    if not url.startswith(("http://", "https://")):
        url = f"https://{url}"
    parsed = urlparse(url)
    clean_params = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if not k.lower().startswith("utm_") and k.lower() not in _TRACKING_PARAMS
    ]
    path = parsed.path or "/"
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")
    return urlunparse(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            path,
            "",
            urlencode(clean_params, doseq=True),
            "",
        )
    )


def _extract_links_and_title(html: str, base_url: str) -> tuple[str, list[str]]:
    soup = BeautifulSoup(html, "html.parser")
    title = ""
    if soup.title and soup.title.string:
        title = soup.title.string.strip()

    base_host = urlparse(base_url).netloc.lower()
    seen: set[str] = set()
    links: list[str] = []

    for anchor in soup.find_all("a", href=True):
        href = str(anchor["href"]).strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        abs_url = urljoin(base_url, href)
        parsed = urlparse(abs_url)
        if parsed.scheme not in ("http", "https"):
            continue
        if parsed.netloc.lower() != base_host:
            continue
        canon = canonicalize_url(abs_url)
        if canon not in seen:
            seen.add(canon)
            links.append(canon)
    return title, links


def _score_internal_link(url: str) -> int:
    path = urlparse(url).path.lower()
    if any(ext in path for ext in (".pdf", ".jpg", ".png", ".svg", ".zip", ".css", ".js")):
        return -10
    score = 0
    for hint in _HIGH_SIGNAL_PATH_HINTS:
        if hint in path:
            score += 5
    depth = len([seg for seg in path.split("/") if seg])
    score -= depth
    return score


class PoliteWebFetcher(WebCrawlerPort):
    """Robots-aware, rate-limited static HTML fetcher using httpx + trafilatura."""

    def __init__(
        self,
        min_host_delay_seconds: float = 0.8,
        timeout_seconds: float = 15.0,
        robots_checker: RobotsTxtChecker | None = None,
        enable_playwright_fallback: bool = True,
    ) -> None:
        self._min_host_delay = min_host_delay_seconds
        self._timeout = timeout_seconds
        self._robots = robots_checker or RobotsTxtChecker()
        self._enable_playwright_fallback = enable_playwright_fallback
        self._last_host_hit: dict[str, float] = {}
        self._host_locks: dict[str, asyncio.Lock] = {}

    async def _wait_for_host_slot(self, host: str, crawl_delay: float | None) -> None:
        lock = self._host_locks.setdefault(host, asyncio.Lock())
        async with lock:
            delay = max(self._min_host_delay, crawl_delay or 0.0)
            last = self._last_host_hit.get(host)
            if last is not None:
                remaining = delay - (time.monotonic() - last)
                if remaining > 0:
                    await asyncio.sleep(min(remaining, 5.0))
            self._last_host_hit[host] = time.monotonic()

    async def fetch_page(self, url: str) -> FetchedPage:
        canon_input = canonicalize_url(url)
        headers = {
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }
        async with httpx.AsyncClient(headers=headers, timeout=self._timeout) as client:
            allowed, crawl_delay, block_reason = await self._robots.can_fetch(client, canon_input)
            if not allowed:
                return FetchedPage(
                    url=url,
                    canonical_url=canon_input,
                    status_code=0,
                    title="",
                    text="",
                    blocked_reason=block_reason or "robots_disallowed",
                )

            host = urlparse(canon_input).netloc.lower()
            await self._wait_for_host_slot(host, crawl_delay)

            try:
                resp = await client.get(canon_input, follow_redirects=True)
            except httpx.HTTPError as exc:
                return FetchedPage(
                    url=url,
                    canonical_url=canon_input,
                    status_code=0,
                    title="",
                    text="",
                    error=str(exc),
                )

            final_canon = canonicalize_url(str(resp.url))
            if resp.status_code in (401, 403, 429):
                return FetchedPage(
                    url=str(resp.url),
                    canonical_url=final_canon,
                    status_code=resp.status_code,
                    title="",
                    text="",
                    blocked_reason=f"http_{resp.status_code}_restricted",
                )
            if resp.status_code >= 400:
                return FetchedPage(
                    url=str(resp.url),
                    canonical_url=final_canon,
                    status_code=resp.status_code,
                    title="",
                    text="",
                    error=f"HTTP {resp.status_code}",
                )

            ctype = resp.headers.get("content-type", "").lower()
            if "application/pdf" in ctype or final_canon.lower().endswith(".pdf"):
                try:
                    pdf_text = parse_internal_file("doc.pdf", resp.content).replace("\x00", "")
                    return FetchedPage(
                        url=str(resp.url),
                        canonical_url=final_canon,
                        status_code=resp.status_code,
                        title=urlparse(final_canon).path.rsplit("/", 1)[-1] or "PDF Document",
                        text=pdf_text[:12000],
                    )
                except Exception as exc:  # noqa: BLE001 - corrupt/encrypted PDF guard
                    return FetchedPage(
                        url=str(resp.url),
                        canonical_url=final_canon,
                        status_code=resp.status_code,
                        title="",
                        text="",
                        error=f"pdf_parse_error: {str(exc)[:160]}",
                    )

            if ctype and not any(
                t in ctype for t in ("text/", "html", "xml", "json", "xhtml")
            ):
                return FetchedPage(
                    url=str(resp.url),
                    canonical_url=final_canon,
                    status_code=resp.status_code,
                    title="",
                    text="",
                    error=f"unsupported_content_type: {ctype[:80]}",
                )

            html = resp.text
            fallback_title, links = _extract_links_and_title(html, str(resp.url))
            extracted_doc = trafilatura.bare_extraction(
                html,
                url=str(resp.url),
                include_links=False,
                include_comments=False,
            )
            text = ""
            title = fallback_title
            published_at: str | None = None
            if extracted_doc is not None:
                text = (extracted_doc.text or "").strip()
                title = (extracted_doc.title or fallback_title or "").strip()
                if extracted_doc.date:
                    published_at = str(extracted_doc.date)

            if not text:
                soup = BeautifulSoup(html, "html.parser")
                for tag in soup(["script", "style", "noscript"]):
                    tag.decompose()
                text = " ".join(soup.get_text(" ", strip=True).split())[:8000]

            # Playwright fallback ONLY for JS-heavy pages that return an empty SPA shell statically
            if (
                self._enable_playwright_fallback
                and len(text) < 180
                and any(marker in html for marker in ('id="__next"', 'id="root"', 'id="app"', "data-reactroot"))
            ):
                rendered_html, pw_err = await render_js_page(str(resp.url))
                if rendered_html:
                    pw_doc = trafilatura.bare_extraction(
                        rendered_html,
                        url=str(resp.url),
                        include_links=False,
                        include_comments=False,
                    )
                    if pw_doc is not None and (pw_doc.text or "").strip():
                        text = (pw_doc.text or "").strip()
                        title = (pw_doc.title or title).strip()
                    else:
                        soup_pw = BeautifulSoup(rendered_html, "html.parser")
                        for tag in soup_pw(["script", "style", "noscript"]):
                            tag.decompose()
                        pw_text = " ".join(soup_pw.get_text(" ", strip=True).split())[:8000]
                        if len(pw_text) > len(text):
                            text = pw_text
                elif pw_err:
                    logger.debug("Playwright fallback skipped for %s: %s", resp.url, pw_err)

            text = text.replace("\x00", "")
            return FetchedPage(
                url=str(resp.url),
                canonical_url=final_canon,
                status_code=resp.status_code,
                title=title.replace("\x00", ""),
                text=text,
                published_at=published_at,
                links=links,
            )

    async def crawl_company_site(self, root_url: str, max_pages: int = 5) -> list[FetchedPage]:
        home = await self.fetch_page(root_url)
        pages = [home]
        if home.blocked_reason or home.error or max_pages <= 1:
            return pages

        ranked_links = sorted(
            [lnk for lnk in home.links if lnk != home.canonical_url],
            key=_score_internal_link,
            reverse=True,
        )
        candidates = [lnk for lnk in ranked_links if _score_internal_link(lnk) >= -2][: max_pages - 1]
        for link in candidates:
            page = await self.fetch_page(link)
            if page.text and not page.blocked_reason:
                pages.append(page)
        return pages
