from __future__ import annotations

import logging
from dataclasses import dataclass
from urllib.parse import quote_plus

import feedparser
import httpx

from signal_stack.domain.ports import SearchResult
from signal_stack.infrastructure.crawling.robots import USER_AGENT

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class FeedItem:
    title: str
    url: str
    published_at: str
    summary: str


def build_google_news_rss_url(query: str) -> str:
    encoded = quote_plus(query.strip())
    return f"https://news.google.com/rss/search?q={encoded}&hl=en-US&gl=US&ceid=US:en"


def build_hn_algolia_url(query: str) -> str:
    encoded = quote_plus(query.strip())
    return f"https://hn.algolia.com/api/v1/search_by_date?query={encoded}&tags=story&hitsPerPage=10"


async def fetch_rss_feed(url: str, max_items: int = 10) -> tuple[list[FeedItem], str | None]:
    headers = {"User-Agent": USER_AGENT}
    try:
        async with httpx.AsyncClient(headers=headers, timeout=12.0) as client:
            resp = await client.get(url, follow_redirects=True)
        if resp.status_code in (401, 403, 429):
            return [], f"HTTP {resp.status_code} restricted"
        if resp.status_code >= 400:
            return [], f"HTTP {resp.status_code}"
        parsed = feedparser.parse(resp.text)
        items: list[FeedItem] = []
        for entry in parsed.entries[:max_items]:
            link = str(entry.get("link", "")).strip()
            title = str(entry.get("title", "")).strip()
            published = str(entry.get("published", entry.get("updated", "unknown"))).strip()
            summary = str(entry.get("summary", entry.get("description", ""))).strip()
            if link or title:
                items.append(
                    FeedItem(
                        title=title,
                        url=link or url,
                        published_at=published or "unknown",
                        summary=summary[:1200],
                    )
                )
        return items, None
    except httpx.HTTPError as exc:
        logger.warning("rss_fetch_failed url=%s err=%s", url, exc)
        return [], str(exc)


async def fetch_hn_algolia(url_or_query: str, max_items: int = 10) -> tuple[list[FeedItem], str | None]:
    url = (
        url_or_query
        if url_or_query.startswith("https://hn.algolia.com/")
        else build_hn_algolia_url(url_or_query)
    )
    headers = {"User-Agent": USER_AGENT}
    try:
        async with httpx.AsyncClient(headers=headers, timeout=12.0) as client:
            resp = await client.get(url, follow_redirects=True)
        if resp.status_code >= 400:
            return [], f"HTTP {resp.status_code}"
        hits = resp.json().get("hits", [])[:max_items]
        items: list[FeedItem] = []
        for hit in hits:
            title = str(hit.get("title") or hit.get("story_title") or "").strip()
            story_url = str(
                hit.get("url")
                or hit.get("story_url")
                or f"https://news.ycombinator.com/item?id={hit.get('objectID', '')}"
            ).strip()
            created_at = str(hit.get("created_at", "unknown")).strip()
            points = hit.get("points", 0)
            comments = hit.get("num_comments", 0)
            if title:
                items.append(
                    FeedItem(
                        title=title,
                        url=story_url,
                        published_at=created_at or "unknown",
                        summary=f"Hacker News discussion ({points} points, {comments} comments): {title}",
                    )
                )
        return items, None
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("hn_fetch_failed url=%s err=%s", url, exc)
        return [], str(exc)


async def search_google_news_as_results(query: str, max_items: int = 5) -> list[SearchResult]:
    rss_url = build_google_news_rss_url(query)
    items, err = await fetch_rss_feed(rss_url, max_items=max_items)
    if err:
        return []
    return [
        SearchResult(title=it.title, url=it.url, snippet=f"[{it.published_at}] {it.summary[:200]}")
        for it in items
    ]
