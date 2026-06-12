"""Long-term memory (LTM) — Postgres + Neo4j EKG storage."""

from datetime import UTC, datetime
from typing import Any

import structlog
from core.db import get_session
from core.models.layer5_central import (
    CentralFinding,
    CentralResearchRun,
    CentralScraperRun,
)
from core.neo4j_client import get_neo4j_driver
from knowledge_graph.ekg.query import get_event_history_stats
from knowledge_graph.ekg.writer import upsert_active_event, upsert_had_event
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
            subtype=finding.get("subtype"),
            affected_regions=finding.get("affected_regions", []),
            credibility_score=finding.get("credibility_score", 0.5),
            extracted_at=datetime.now(UTC),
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
    event_id: str,
    event_type: str,
    subtype: str = "",
    name: str = "",
    start_date: str = "",
    end_date: str = "",
    scope: str = "local",
    source: str = "central_agent",
    confidence: float = 0.5,
    impact_possibility: float = 0.0,
    severity: float = 0.5,
    severity_trend: str = "stable",
    affected_upazila_ids: list[str] | None = None,
    similar_to_history_id: str | None = None,
    similarity_score: float = 0.0,
    similarity_basis: str = "same_subtype",
) -> None:
    """Store an ActiveEvent in Neo4j EKG with AFFECTS_UPAZILA and SIMILAR_TO edges."""
    driver = await get_neo4j_driver()
    await upsert_active_event(
        driver,
        id=event_id,
        event_type=event_type,
        subtype=subtype,
        name=name,
        start_date=start_date,
        end_date=end_date,
        scope=scope,
        source=source,
        confidence=confidence,
        impact_possibility=impact_possibility,
        severity=severity,
        severity_trend=severity_trend,
        affected_upazila_ids=affected_upazila_ids,
        similar_to_history_id=similar_to_history_id,
        similarity_score=similarity_score,
        similarity_basis=similarity_basis,
    )
    logger.info("EKG active event stored", event_id=event_id, event_type=event_type, severity=severity, severity_trend=severity_trend)
