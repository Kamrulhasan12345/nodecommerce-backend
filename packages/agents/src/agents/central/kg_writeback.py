"""v3 Writeback from Central Research Agent — ActiveEvent nodes, no multipliers."""

import uuid
from datetime import UTC, datetime
from typing import Any

import structlog

from agents.memory.long_term import ltm_store_ekg_event, ltm_store_finding

logger = structlog.get_logger(__name__)


async def write_central_findings(findings: list[dict[str, Any]]) -> list[str]:
    """Write validated findings to Postgres. Returns finding IDs."""
    finding_ids: list[str] = []
    for f in findings:
        fid = await ltm_store_finding(f)
        if fid:
            finding_ids.append(fid)
    return finding_ids


async def write_active_event(
    event_id: str | None = None,
    event_type: str = "",
    subtype: str = "",
    name: str = "",
    start_date: str | None = None,
    end_date: str | None = None,
    scope: str = "local",
    confidence: float = 0.5,
    impact_possibility: float = 0.0,
    severity: float = 0.5,
    severity_trend: str = "stable",
    affected_upazila_ids: list[str] | None = None,
    similar_to_history_id: str | None = None,
    similarity_score: float = 0.0,
    similarity_basis: str = "same_subtype",
) -> str:
    """Write an ActiveEvent to Neo4j EKG. Returns event ID.

    If event_id is provided, upserts that existing event (merge/dedup).
    Otherwise generates a new event ID.
    """
    event_id = event_id or f"ae-{uuid.uuid4().hex[:12]}"
    today_str = datetime.now(UTC).strftime("%Y-%m-%d")
    await ltm_store_ekg_event(
        event_id=event_id,
        event_type=event_type,
        subtype=subtype,
        name=name,
        start_date=start_date or today_str,
        end_date=end_date or today_str,
        scope=scope,
        source="central_agent",
        confidence=confidence,
        impact_possibility=impact_possibility,
        severity=severity,
        severity_trend=severity_trend,
        affected_upazila_ids=affected_upazila_ids,
        similar_to_history_id=similar_to_history_id,
        similarity_score=similarity_score,
        similarity_basis=similarity_basis,
    )
    return event_id
