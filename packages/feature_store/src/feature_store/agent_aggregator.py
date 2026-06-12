"""Agent signal aggregator — no longer writes to FeatureStore.

f_agent_* features are removed from LightGBM. Agent signals now drive
a post-model trust-weighted adjustment (agent_adjustment on DemandForecast).
This module is kept for monitoring/debugging only.
"""

from collections import defaultdict
from datetime import date
from typing import Any

import structlog
import numpy as np
from core.db import get_session
from core.models.layer2_forecasting import AgentSignal
from sqlalchemy import select

logger = structlog.get_logger()


async def compute_agent_stats(period: date | None = None) -> dict[str, Any]:
    """Aggregate agent signals for monitoring (no FeatureStore write)."""
    target_period = period or date.today()
    stats = {"upazilas_with_signals": 0, "total_signals": 0}

    async with get_session() as session:
        result = await session.execute(
            select(AgentSignal).where(AgentSignal.period <= target_period)
        )
        all_signals = result.scalars().all()

    if not all_signals:
        logger.info("agent_aggregator.no_signals")
        return stats

    groups: dict[tuple[str, str], list[AgentSignal]] = defaultdict(list)
    for sig in all_signals:
        groups[(sig.upazila_id, sig.product_id)].append(sig)

    stats["total_signals"] = len(all_signals)
    stats["upazilas_with_signals"] = len(groups)
    logger.info("agent_aggregator.complete", **stats)
    return stats
