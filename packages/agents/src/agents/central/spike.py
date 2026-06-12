"""Spike detection — z-score anomaly detection on aggregated demand signals.

v3: spikes are written as EKG ActiveEvent nodes by central agent write_results().
No v2 Postgres tables are involved.
"""

import statistics
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from core.db import get_session
from core.models.layer2_forecasting import DemandForecast
from sqlalchemy import func, select

from agents.config import agent_settings

logger = structlog.get_logger(__name__)


async def detect_spikes(horizon: int = 7) -> list[dict[str, Any]]:
    """Detect demand spikes using z-score on recent forecast aggregates."""
    cutoff = datetime.now(UTC) - timedelta(days=horizon)

    async with get_session() as session:
        query = (
            select(
                DemandForecast.upazila_id.label("node_id"),
                DemandForecast.product_id,
                func.avg(DemandForecast.F_P90).label("avg_demand"),
            )
            .where(DemandForecast.period >= cutoff.date())
            .group_by(DemandForecast.upazila_id, DemandForecast.product_id)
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
