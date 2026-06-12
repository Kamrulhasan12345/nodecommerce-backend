from decimal import Decimal

import structlog
from core.db import get_session
from core.models import DemandForecast, FastPathLog, FulfillmentQueue, InventoryState, Node
from sqlalchemy import select

logger = structlog.get_logger()

TRIVIAL_THRESHOLD = Decimal("1.2")


async def check_local_stock(node_id: str, product_id: str, qty_required: float) -> bool:
    async with get_session() as session:
        result = await session.execute(
            select(InventoryState).where(
                InventoryState.node_id == node_id,
                InventoryState.product_id == product_id,
            )
        )
        inv = result.scalar_one_or_none()
        if not inv:
            return False
        return inv.current_stock >= qty_required * float(TRIVIAL_THRESHOLD)


async def check_forecast_coverage(node_id: str, product_id: str) -> bool:
    async with get_session() as session:
        node_result = await session.execute(
            select(Node).where(Node.node_id == node_id)
        )
        node = node_result.scalar_one_or_none()
        if not node or not node.district_id:
            return False
        result = await session.execute(
            select(DemandForecast).where(
                DemandForecast.upazila_id == node_id,
                DemandForecast.product_id == product_id,
                DemandForecast.F_P50 > 0,
            ).limit(1)
        )
        return result.scalar_one_or_none() is not None


async def auto_fulfill(item: FulfillmentQueue) -> bool:
    async with get_session() as session:
        inv_result = await session.execute(
            select(InventoryState).where(
                InventoryState.node_id == item.node_id,
                InventoryState.product_id == item.product_id,
            )
        )
        inv = inv_result.scalar_one_or_none()
        if not inv:
            return False
        inv.current_stock -= item.qty_required
        log = FastPathLog(
            queue_id=item.queue_id,
            decision="AUTO_FULFILL",
            rationale="local stock meets 1.2x threshold",
            qty_fulfilled=item.qty_required,
        )
        session.add(log)
        await session.commit()
        logger.info(
            "auto_fulfilled",
            queue_id=item.queue_id,
            node_id=item.node_id,
            qty=item.qty_required,
        )
        return True


async def defer(item: FulfillmentQueue) -> bool:
    async with get_session() as session:
        log = FastPathLog(
            queue_id=item.queue_id,
            decision="DEFERRED",
            rationale="forecast coverage sufficient, no local action needed",
        )
        session.add(log)
        await session.commit()
        logger.info("deferred", queue_id=item.queue_id, node_id=item.node_id)
        return True
