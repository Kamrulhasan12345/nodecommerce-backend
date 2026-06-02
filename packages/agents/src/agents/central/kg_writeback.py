"""Writeback from Central Research Agent to Neo4j EKG and Postgres."""

import uuid
from datetime import datetime
from typing import Any

import structlog

from agents.memory.long_term import ltm_store_ekg_event, ltm_store_multiplier

logger = structlog.get_logger(__name__)


async def write_central_findings(findings: list[dict[str, Any]]) -> list[str]:
    """Write validated findings to Postgres. Returns finding IDs."""
    from agents.memory.long_term import ltm_store_finding

    finding_ids: list[str] = []
    for f in findings:
        fid = await ltm_store_finding(f)
        if fid:
            finding_ids.append(fid)
    return finding_ids


async def write_ekg_event(
    event_type: str,
    severity: float,
    confidence: float,
    valid_from: datetime,
    valid_to: datetime,
    impacts: list[dict[str, Any]] | None = None,
    regions: list[str] | None = None,
) -> str:
    """Write an event to Neo4j EKG. Returns event node ID."""
    event_node_id = str(uuid.uuid4())
    await ltm_store_ekg_event(
        event_node_id=event_node_id,
        event_type=event_type,
        severity=severity,
        confidence=confidence,
        valid_from=valid_from,
        valid_to=valid_to,
        impacts=impacts,
        regions=regions,
    )
    return event_node_id


async def write_central_multiplier(
    district_id: str,
    product_id: str,
    multiplier: float,
    horizon: int = 7,
    confidence_tier: str = "medium",
) -> None:
    """Write a central multiplier to Postgres."""
    await ltm_store_multiplier(district_id, product_id, multiplier, horizon, confidence_tier)
    logger.info("Central multiplier written", district=district_id, product=product_id, multiplier=multiplier)
