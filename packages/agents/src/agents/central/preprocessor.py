"""Dedup, validate, and filter scraped items."""

import hashlib
from typing import Any

import structlog
from core.db import get_session
from core.models.layer5_central import CentralFinding

from agents.central.scraper import ScrapedItem

logger = structlog.get_logger(__name__)


def _url_hash(item: ScrapedItem) -> str:
    return hashlib.sha256(item.source_url.encode()).hexdigest()


def _is_relevant(item: ScrapedItem) -> bool:
    """Check if content is relevant to BD product demand."""
    keywords = [
        "price", "commodity", "demand", "supply", "shortage", "surplus",
        "harvest", "flood", "drought", "cyclone", "import", "export",
        "market", "inflation", "subsidy", "crop",
    ]
    content_lower = item.content.lower() + item.title.lower()
    return any(kw in content_lower for kw in keywords)


def _validate_credibility(item: ScrapedItem) -> bool:
    """Validate credibility based on source reputation rules."""
    thresholds = {
        "bbs.gov.bd": 0.0,
        "bmd.gov.bd": 0.0,
        "dailystar.net": 0.0,
        "prothomalo.com": 0.0,
    }
    min_threshold = thresholds.get(item.source_name, 0.0)
    return item.credibility_score >= min_threshold


async def preprocess(items: list[ScrapedItem]) -> list[dict[str, Any]]:
    """Dedup, validate, filter, and persist findings."""
    seen_urls: set[str] = set()

    async with get_session() as session:
        existing = await session.execute(
            __import__("sqlalchemy").select(CentralFinding.source_url)
        )
        seen_urls.update(row[0] for row in existing.fetchall())

    findings: list[dict[str, Any]] = []
    for item in items:
        url_hash = _url_hash(item)
        if item.source_url in seen_urls:
            logger.debug("Skipping duplicate", url=item.source_url)
            continue

        if not _validate_credibility(item):
            logger.debug("Skipping low credibility item", source=item.source_name, score=item.credibility_score)
            continue

        if not _is_relevant(item):
            logger.debug("Skipping irrelevant item", source=item.source_name)
            continue

        finding = {
            "source_url": item.source_url,
            "content_summary": item.content[:500],
            "event_type": item.event_type,
            "affected_regions": [],
            "credibility_score": item.credibility_score,
        }
        findings.append(finding)
        seen_urls.add(item.source_url)

    logger.info("Preprocessing complete", input=len(items), output=len(findings))
    return findings
