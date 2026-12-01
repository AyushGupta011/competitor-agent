from __future__ import annotations

from signal_stack.domain.ports import FeedReaderPort, FeedRecord
from signal_stack.infrastructure.crawling.feeds import fetch_hn_algolia, fetch_rss_feed


class DefaultFeedReaderAdapter(FeedReaderPort):
    async def fetch_rss(self, url: str, max_items: int = 10) -> tuple[list[FeedRecord], str | None]:
        items, err = await fetch_rss_feed(url, max_items=max_items)
        return [
            FeedRecord(
                title=it.title,
                url=it.url,
                published_at=it.published_at,
                summary=it.summary,
            )
            for it in items
        ], err

    async def fetch_hn(self, url: str, max_items: int = 10) -> tuple[list[FeedRecord], str | None]:
        items, err = await fetch_hn_algolia(url, max_items=max_items)
        return [
            FeedRecord(
                title=it.title,
                url=it.url,
                published_at=it.published_at,
                summary=it.summary,
            )
            for it in items
        ], err
