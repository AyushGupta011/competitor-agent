from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

logger = logging.getLogger(__name__)

USER_AGENT = "SignalStackBot/0.1 (+https://github.com/signal-stack)"


@dataclass
class _RobotsCacheEntry:
    parser: RobotFileParser | None
    crawl_delay: float | None
    fetched_at: float


class RobotsTxtChecker:
    """Fetches and caches robots.txt per scheme+host."""

    def __init__(self, ttl_seconds: int = 3600, user_agent: str = USER_AGENT) -> None:
        self._ttl_seconds = ttl_seconds
        self._user_agent = user_agent
        self._cache: dict[str, _RobotsCacheEntry] = {}

    async def can_fetch(
        self, client: httpx.AsyncClient, url: str
    ) -> tuple[bool, float | None, str | None]:
        parsed = urlparse(url)
        if not parsed.scheme or not parsed.netloc:
            return False, None, "invalid_url"

        origin = f"{parsed.scheme}://{parsed.netloc}"
        now = time.monotonic()
        entry = self._cache.get(origin)

        if entry is None or (now - entry.fetched_at) > self._ttl_seconds:
            entry = await self._load_robots(client, origin, now)
            self._cache[origin] = entry

        if entry.parser is None:
            return True, entry.crawl_delay, None

        allowed = entry.parser.can_fetch(self._user_agent, url)
        if not allowed:
            return False, entry.crawl_delay, "disallowed_by_robots_txt"
        return True, entry.crawl_delay, None

    async def _load_robots(
        self, client: httpx.AsyncClient, origin: str, now: float
    ) -> _RobotsCacheEntry:
        robots_url = f"{origin}/robots.txt"
        try:
            resp = await client.get(robots_url, timeout=8.0, follow_redirects=True)
            if resp.status_code >= 400:
                return _RobotsCacheEntry(parser=None, crawl_delay=None, fetched_at=now)
            parser = RobotFileParser()
            parser.parse(resp.text.splitlines())
            delay = parser.crawl_delay(self._user_agent)
            crawl_delay = float(delay) if delay is not None else None
            return _RobotsCacheEntry(parser=parser, crawl_delay=crawl_delay, fetched_at=now)
        except httpx.HTTPError as exc:
            logger.debug("Could not fetch robots.txt at %s: %s", robots_url, exc)
            return _RobotsCacheEntry(parser=None, crawl_delay=None, fetched_at=now)
