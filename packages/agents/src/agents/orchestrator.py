"""Orchestrator — receives local_signal and central_multiplier, routes accordingly."""

from typing import Any

import structlog
from core.db import get_session
from core.models.layer2_forecasting import AdjustedLocalForecast
from core.models.layer5_central import CentralMultiplier

logger = structlog.get_logger(__name__)


async def handle_local_signal(
    node_id: str,
    product_id: str,
    proposed_multiplier: float,
    approved_multiplier: float,
    rationale: str,
) -> dict[str, Any]:
    """Process a local signal from the Local Seller Agent."""
    async with get_session() as session:
        await session.merge(AdjustedLocalForecast(
            node_id=node_id,
            product_id=product_id,
            p90_local_base=0.0,
            residual_signal=approved_multiplier - 1.0,
            p90_local_adj=0.0,
            macro_collision_checked=True,
        ))

    logger.info("Local signal orchestrated", node_id=node_id, product_id=product_id, multiplier=approved_multiplier)
    return {
        "status": "accepted",
        "node_id": node_id,
        "product_id": product_id,
        "applied_multiplier": approved_multiplier,
    }


async def handle_central_multiplier(
    district_id: str,
    product_id: str,
    multiplier: float,
    confidence: float,
    horizon: int = 7,
) -> dict[str, Any]:
    """Process a central multiplier from the Central Research Agent."""
    from agents.central.guardrails import apply_confidence_cap

    capped_multiplier, tier, was_capped = apply_confidence_cap(multiplier, confidence)

    async with get_session() as session:
        await session.merge(CentralMultiplier(
            district_id=district_id,
            product_id=product_id,
            horizon_days=horizon,
            multiplier=capped_multiplier,
            confidence_tier=tier,
            cap_applied=was_capped,
        ))

    logger.info("Central multiplier orchestrated", district=district_id, product=product_id, multiplier=capped_multiplier)
    return {
        "status": "accepted" if not was_capped else "capped",
        "district_id": district_id,
        "product_id": product_id,
        "applied_multiplier": capped_multiplier,
        "confidence_tier": tier,
    }


async def handle_spike_retrigger(spike_id: str, affected_nodes: list[str], affected_products: list[str]) -> dict[str, Any]:
    """Handle a spike detection retrigger — triggers forecast rerun."""
    logger.info("Spike retrigger handled", spike_id=spike_id, nodes=len(affected_nodes), products=len(affected_products))

    from core.models.layer5_central import ForecastRetrigger

    async with get_session() as session:
        await session.merge(ForecastRetrigger(
            spike_id=spike_id,
            affected_nodes=affected_nodes,
            affected_products=affected_products,
            processed=False,
        ))

    return {"status": "queued", "spike_id": spike_id}
