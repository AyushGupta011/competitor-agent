from __future__ import annotations

from signal_stack.domain.ports import SourceProbePort
from signal_stack.domain.value_objects import SourceHealthStatus
from signal_stack.infrastructure.crawling.feeds import (
    build_google_news_rss_url,
    build_hn_algolia_url,
)
from signal_stack.infrastructure.crawling.fetcher import canonicalize_url
from signal_stack.infrastructure.crawling.restrictions import probe_source_health
from signal_stack.infrastructure.crawling.robots import RobotsTxtChecker


class DefaultSourceProbeAdapter(SourceProbePort):
    def __init__(self, robots_checker: RobotsTxtChecker | None = None) -> None:
        self._robots = robots_checker or RobotsTxtChecker()

    def canonicalize(self, url: str) -> str:
        return canonicalize_url(url)

    async def probe_health(self, url: str) -> tuple[SourceHealthStatus, str | None]:
        return await probe_source_health(url, robots_checker=self._robots)

    def build_google_news_rss(self, query: str) -> str:
        return build_google_news_rss_url(query)

    def build_hn_algolia_feed(self, query: str) -> str:
        return build_hn_algolia_url(query)
