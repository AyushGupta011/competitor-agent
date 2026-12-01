from __future__ import annotations

from urllib.parse import urlparse

import httpx

from signal_stack.domain.value_objects import SourceHealthStatus
from signal_stack.infrastructure.crawling.robots import USER_AGENT, RobotsTxtChecker

# Platforms that enforce login walls, anti-bot gates, or prohibit scraping in ToS.
RESTRICTED_HOST_SUFFIXES: dict[str, str] = {
    "linkedin.com": "Login-gated social network; automated scraping disallowed by site terms.",
    "facebook.com": "Login-gated social network; automated scraping disallowed by site terms.",
    "instagram.com": "Login-gated social network; automated scraping disallowed by site terms.",
    "glassdoor.com": "Anti-bot and login-gated review site; recorded limitation instead of scraping.",
    "g2.com": "Bot-protected review platform (403/CAPTCHA); recorded limitation instead of scraping.",
    "quora.com": "Login/anti-bot gated Q&A site; recorded limitation instead of scraping.",
    "crunchbase.com": "Paywalled/bot-protected database; recorded limitation instead of scraping.",
    "trustpilot.com": "Bot-protected review platform; verify robots/terms before automated scraping.",
    "x.com": "Login-gated social platform; automated scraping restricted.",
    "twitter.com": "Login-gated social platform; automated scraping restricted.",
}


def check_restricted_domain(url: str) -> str | None:
    host = urlparse(url).netloc.lower().removeprefix("www.")
    for suffix, reason in RESTRICTED_HOST_SUFFIXES.items():
        if host == suffix or host.endswith(f".{suffix}"):
            return reason
    return None


async def probe_source_health(
    url: str,
    robots_checker: RobotsTxtChecker | None = None,
) -> tuple[SourceHealthStatus, str | None]:
    restricted_reason = check_restricted_domain(url)
    if restricted_reason is not None:
        return SourceHealthStatus.BLOCKED_LEGAL_OR_PAYWALL, restricted_reason

    checker = robots_checker or RobotsTxtChecker()
    headers = {"User-Agent": USER_AGENT}
    async with httpx.AsyncClient(headers=headers, timeout=10.0) as client:
        allowed, _, block_reason = await checker.can_fetch(client, url)
        if not allowed:
            return SourceHealthStatus.BLOCKED_ROBOTS, block_reason or "Disallowed by robots.txt"
        try:
            resp = await client.get(url, follow_redirects=True)
            if resp.status_code in (401, 403, 429):
                return (
                    SourceHealthStatus.BLOCKED_LEGAL_OR_PAYWALL,
                    f"HTTP {resp.status_code} access restricted; not bypassing.",
                )
            if resp.status_code >= 400:
                return SourceHealthStatus.DEAD, f"HTTP {resp.status_code}"
            return SourceHealthStatus.HEALTHY, None
        except httpx.HTTPError as exc:
            return SourceHealthStatus.DEGRADED, str(exc)[:200]
