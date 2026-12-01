from __future__ import annotations

import asyncio
import logging
import time

from ddgs import DDGS
from ddgs.exceptions import DDGSException

from signal_stack.domain.ports import SearchPort, SearchResult

logger = logging.getLogger(__name__)


class DuckDuckGoSearchAdapter(SearchPort):
    """DuckDuckGo web search with in-memory TTL cache and retries."""

    def __init__(self, cache_ttl_seconds: int = 1800, max_retries: int = 2) -> None:
        self._ttl = cache_ttl_seconds
        self._max_retries = max_retries
        self._cache: dict[tuple[str, int], tuple[float, list[SearchResult]]] = {}

    async def search(self, query: str, max_results: int = 8) -> list[SearchResult]:
        key = (query.strip().lower(), max_results)
        now = time.monotonic()
        cached = self._cache.get(key)
        if cached and (now - cached[0]) < self._ttl:
            return cached[1]

        last_exc: Exception | None = None
        for attempt in range(self._max_retries + 1):
            try:
                raw_results = await asyncio.to_thread(self._run_ddg, query, max_results)
                results = [
                    SearchResult(
                        title=str(item.get("title", "")).strip(),
                        url=str(item.get("href", item.get("link", ""))).strip(),
                        snippet=str(item.get("body", item.get("snippet", ""))).strip(),
                    )
                    for item in raw_results
                    if (item.get("href") or item.get("link"))
                    and not any(
                        ad in str(item.get("href") or item.get("link"))
                        for ad in ("bing.com/aclick", "googleadservices.com", "doubleclick.net")
                    )
                ]
                self._cache[key] = (time.monotonic(), results)
                return results
            except (DDGSException, OSError, TimeoutError, ValueError) as exc:
                last_exc = exc
                logger.warning(
                    "ddg_search_retry query=%r attempt=%d err=%s",
                    query,
                    attempt + 1,
                    exc,
                )
                if attempt < self._max_retries:
                    await asyncio.sleep(0.8 * (attempt + 1))

        logger.error("ddg_search_failed query=%r err=%s", query, last_exc)
        return []

    @staticmethod
    def _run_ddg(query: str, max_results: int) -> list[dict[str, object]]:
        with DDGS() as ddgs:
            return list(ddgs.text(query, max_results=max_results))
