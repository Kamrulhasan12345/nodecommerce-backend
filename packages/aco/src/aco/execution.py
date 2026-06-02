import structlog
from core.db import get_session
from core.models import (
    AcoExecution,
    DeliveryManifest,
    FulfillmentQueue,
    InventoryState,
    MarginSettlement,
)
from sqlalchemy import select

from .reservations import ReservationManager

logger = structlog.get_logger()


class ExecutionManager:
    def __init__(self):
        self.reservations = ReservationManager()

    async def commit(
        self, exec_id: str, queue_id: str, product_id: str
    ) -> bool:
        async with get_session() as session:
            result = await session.execute(
                select(AcoExecution).where(AcoExecution.exec_id == exec_id)
            )
            exec_entry = result.scalar_one_or_none()
            if not exec_entry or exec_entry.status != "accepted":
                return False

            queue_result = await session.execute(
                select(FulfillmentQueue).where(
                    FulfillmentQueue.queue_id == queue_id
                )
            )
            queue_item = queue_result.scalar_one_or_none()
            if not queue_item:
                logger.warning("queue_item_not_found", exec_id=exec_id, queue_id=queue_id)
                return False

            inv_result = await session.execute(
                select(InventoryState).where(
                    InventoryState.node_id == exec_entry.node_id,
                    InventoryState.product_id == product_id,
                )
            )
            inv = inv_result.scalar_one_or_none()
            if not inv or inv.current_stock < exec_entry.qty_assigned:
                logger.warning(
                    "insufficient_stock_for_commit",
                    exec_id=exec_id,
                    node_id=exec_entry.node_id,
                )
                return False

            inv.current_stock -= exec_entry.qty_assigned
            exec_entry.status = "committed"

            manifest = DeliveryManifest(
                exec_id=exec_id,
                from_node_id=exec_entry.node_id,
                to_node_id=queue_item.node_id,
                qty=exec_entry.qty_assigned,
                tracking_number=f"DM-{exec_id[:8].upper()}",
                status="preparing",
            )
            session.add(manifest)

            settlement = MarginSettlement(
                exec_id=exec_id,
                node_id=exec_entry.node_id,
                amount_bdt=exec_entry.qty_assigned * 10.0,
                share_pct=0.05,
                status="pending",
            )
            session.add(settlement)

            queue_item.status = "fulfilling"

            await session.commit()
            logger.info(
                "execution_committed",
                exec_id=exec_id,
                qty=exec_entry.qty_assigned,
            )
            return True

    async def batch_commit(
        self, exec_tuples: list[tuple[str, str, str]]
    ) -> dict[str, bool]:
        results = {}
        for exec_id, queue_id, product_id in exec_tuples:
            results[exec_id] = await self.commit(exec_id, queue_id, product_id)
        return results
