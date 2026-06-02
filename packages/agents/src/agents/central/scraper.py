"""Async scrapers for BD news and data sources."""

from datetime import datetime

import httpx
import structlog
from pydantic import BaseModel, Field

logger = structlog.get_logger(__name__)


class ScrapedItem(BaseModel):
    source_url: str
    title: str
    content: str
    event_type: str
    source_name: str
    scraped_at: datetime = Field(default_factory=datetime.utcnow)
    credibility_score: float = 0.5


def _score_source(source: str) -> float:
    scores = {
        "bbs.gov.bd": 0.9,
        "bmd.gov.bd": 0.85,
        "dailystar.net": 0.7,
        "prothomalo.com": 0.65,
        "social": 0.3,
    }
    for domain, score in scores.items():
        if domain in source:
            return score
    return 0.5


async def scrape_source(client: httpx.AsyncClient, url: str, source_name: str, event_type: str, timeout: int = 15) -> list[ScrapedItem]:
    """Scrape a single source. Returns empty list on failure (non-fatal)."""
    try:
        response = await client.get(url, timeout=timeout, follow_redirects=True)
        response.raise_for_status()
    except Exception as e:
        logger.warning("Scrape failed", source=source_name, url=url, error=str(e))
        return []

    import re
    text = response.text
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()[:2000]

    credibility = _score_source(source_name)
    return [ScrapedItem(
        source_url=url,
        title=f"{source_name} — {event_type}",
        content=text,
        event_type=event_type,
        source_name=source_name,
        credibility_score=credibility,
    )]


async def scrape_all() -> list[ScrapedItem]:
    """Scrape all configured sources."""
    sources = [
        ("https://www.thedailystar.net/tags/commodity-prices", "dailystar.net", "commodity"),
        ("https://en.prothomalo.com/topic/commodity", "prothomalo.com", "commodity"),
        ("https://www.bbs.gov.bd", "bbs.gov.bd", "economic"),
        ("https://live6.bmd.gov.bd", "bmd.gov.bd", "weather"),
    ]

    results: list[ScrapedItem] = []
    async with httpx.AsyncClient(timeout=httpx.Timeout(15.0)) as client:
        for url, name, event_type in sources:
            items = await scrape_source(client, url, name, event_type)
            results.extend(items)

    logger.info("Scrape complete", sources=len(sources), items=len(results))
    return results
