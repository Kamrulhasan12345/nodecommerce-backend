"""Spike detection — z-score anomaly detection on aggregated demand signals."""

import statistics
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from core.db import get_session
from core.models.layer2_forecasting import DemandForecast
from core.models.layer5_central import CentralSpikeDetection, ForecastRetrigger
from sqlalchemy import func, select

from agents.config import agent_settings

logger = structlog.get_logger(__name__)


async def detect_spikes(horizon: int = 7) -> list[dict[str, Any]]:
    """Detect demand spikes using z-score on recent forecast aggregates."""
    cutoff = datetime.now(UTC) - timedelta(days=horizon)

    async with get_session() as session:
        query = (
            select(
                DemandForecast.node_id,
                DemandForecast.product_id,
                func.avg(DemandForecast.p90_final).label("avg_demand"),
            )
            .where(DemandForecast.forecast_date >= cutoff)
            .group_by(DemandForecast.node_id, DemandForecast.product_id)
        )
        result = await session.execute(query)
        rows = result.fetchall()

    if len(rows) < 5:
        logger.info("Insufficient data for spike detection", rows=len(rows))
        return []

    values = [r.avg_demand for r in rows if r.avg_demand is not None and r.avg_demand > 0]
    if len(values) < 5:
        return []

    mean = statistics.mean(values)
    stdev = statistics.stdev(values) if len(values) > 1 else 0.1
    threshold = agent_settings.SPIKE_Z_SCORE_THRESHOLD

    spikes: list[dict[str, Any]] = []
    for r in rows:
        if r.avg_demand is None or r.avg_demand <= 0:
            continue
        z = (r.avg_demand - mean) / stdev
        if z > threshold:
            spike_id = str(r.node_id) + "_" + str(r.product_id)
            spikes.append({
                "event_node_id": spike_id,
                "z_score": round(z, 2),
                "threshold": threshold,
                "is_spike": True,
                "node_id": r.node_id,
                "product_id": r.product_id,
                "avg_demand": round(r.avg_demand, 2),
            })

    logger.info("Spike detection complete", total_rows=len(rows), spikes=len(spikes))
    return spikes


async def record_spikes(spikes: list[dict[str, Any]]) -> list[str]:
    """Write spike detections to Postgres and create retrigger records."""
    retrigger_ids: list[str] = []

    import uuid

    async with get_session() as session:
        for spike in spikes:
            existing = await session.get(CentralSpikeDetection, spike["event_node_id"])
            if existing:
                continue

            session.add(CentralSpikeDetection(
                event_node_id=spike["event_node_id"],
                z_score=spike["z_score"],
                threshold=spike["threshold"],
                is_spike=True,
            ))

            retrigger_id = str(uuid.uuid4())
            session.add(ForecastRetrigger(
                spike_id=retrigger_id,
                affected_nodes=[spike["node_id"]],
                affected_products=[spike["product_id"]],
                processed=False,
            ))
            retrigger_ids.append(retrigger_id)

    logger.info("Spikes recorded", spike_count=len(spikes), retriggers=len(retrigger_ids))
    return retrigger_ids
