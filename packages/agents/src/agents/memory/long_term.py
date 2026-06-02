"""Long-term memory (LTM) — Postgres + Neo4j EKG storage."""

from datetime import datetime
from typing import Any

import structlog
from core.db import get_session
from core.models.layer5_central import (
    CentralFinding,
    CentralMultiplier,
    CentralResearchRun,
    CentralScraperRun,
)
from core.neo4j_client import get_neo4j_driver
from knowledge_graph.ekg.writer import (
    upsert_affects_edge,
    upsert_event_node,
    upsert_impact_edge,
)
from sqlalchemy import select

logger = structlog.get_logger(__name__)


async def ltm_store_finding(finding: dict[str, Any]) -> str | None:
    """Store a validated finding in Postgres."""
    import uuid
    finding_id = str(uuid.uuid4())
    async with get_session() as session:
        session.add(CentralFinding(
            finding_id=finding_id,
            source_url=finding.get("source_url", ""),
            content_summary=finding.get("content_summary", "")[:1000],
            event_type=finding.get("event_type", "unknown"),
            affected_regions=finding.get("affected_regions", []),
            credibility_score=finding.get("credibility_score", 0.5),
        ))
    logger.info("Finding stored in LTM", finding_id=finding_id, event_type=finding.get("event_type"))
    return finding_id


async def ltm_lookup_similar(event_type: str, since: datetime) -> list[dict[str, Any]]:
    """Look up similar events in Postgres."""
    async with get_session() as session:
        query = select(CentralFinding).where(
            CentralFinding.event_type == event_type,
        ).order_by(CentralFinding.credibility_score.desc()).limit(10)
        result = await session.execute(query)
        rows = result.scalars().all()

    return [
        {"finding_id": r.finding_id, "event_type": r.event_type, "credibility": r.credibility_score, "summary": r.content_summary[:200]}
        for r in rows
    ]


async def ltm_store_multiplier(district_id: str, product_id: str, multiplier: float, horizon: int, confidence: str) -> None:
    """Store a central multiplier in Postgres."""
    async with get_session() as session:
        await session.merge(CentralMultiplier(
            district_id=district_id,
            product_id=product_id,
            horizon_days=horizon,
            multiplier=multiplier,
            confidence_tier=confidence,
            cap_applied=False,
        ))
    logger.info("Multiplier stored in LTM", district=district_id, product=product_id, multiplier=multiplier)


async def ltm_log_scraper_run(scraper_type: str, items_scraped: int, items_validated: int) -> None:
    """Log a scraper run to Postgres."""
    import uuid
    async with get_session() as session:
        session.add(CentralScraperRun(
            run_id=str(uuid.uuid4()),
            scraper_type=scraper_type,
            items_scraped=items_scraped,
            items_validated=items_validated,
        ))


async def ltm_log_research_run(trigger_type: str, findings_count: int, tokens_used: int = 0) -> None:
    """Log a research agent run to Postgres."""
    import uuid
    async with get_session() as session:
        session.add(CentralResearchRun(
            run_id=str(uuid.uuid4()),
            trigger_type=trigger_type,
            findings_count=findings_count,
            tokens_used=tokens_used,
        ))


async def ltm_store_ekg_event(
    event_node_id: str,
    event_type: str,
    severity: float,
    confidence: float,
    valid_from: datetime,
    valid_to: datetime,
    impacts: list[dict[str, Any]] | None = None,
    regions: list[str] | None = None,
) -> None:
    """Store an event in the Neo4j EKG with impacts and region links."""
    driver = await get_neo4j_driver()
    await upsert_event_node(driver, event_node_id, event_type, severity, confidence, valid_from, valid_to)

    if impacts:
        for imp in impacts:
            await upsert_impact_edge(
                driver, event_node_id, imp["product_id"],
                imp.get("magnitude", 1.0), valid_from, valid_to,
            )

    if regions:
        for cluster_id in regions:
            await upsert_affects_edge(driver, event_node_id, cluster_id)

    logger.info("EKG event stored", event_node_id=event_node_id, event_type=event_type)
