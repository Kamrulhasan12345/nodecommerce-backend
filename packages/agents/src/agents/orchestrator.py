"""Orchestrator — receives agent signals and routes accordingly."""

from typing import Any

import structlog
from core.db import get_session

logger = structlog.get_logger(__name__)


async def handle_local_signal(
    node_id: str,
    product_id: str,
    requested_qty: float,
    surplus_qty: float,
    current_stock: float | None = None,
    sales_rate: float | None = None,
    confidence: str = "medium",
) -> dict[str, Any]:
    """Process a local signal from the Local Seller Agent."""
    from agents.local.kg_writeback import write_local_signal

    signal_id = await write_local_signal(
        node_id=node_id,
        product_id=product_id,
        request_id="",
        requested_qty=requested_qty,
        surplus_qty=surplus_qty,
        current_stock=current_stock,
        sales_rate=sales_rate,
        confidence=confidence,
        guardrail_status="accepted",
        rationale="orchestrated",
    )

    logger.info("Local signal orchestrated", node_id=node_id, product_id=product_id, qty=requested_qty)
    return {
        "status": "accepted",
        "node_id": node_id,
        "product_id": product_id,
        "requested_qty": requested_qty,
        "signal_id": signal_id,
    }
