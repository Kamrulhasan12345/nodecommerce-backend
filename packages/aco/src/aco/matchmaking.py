import uuid
from datetime import datetime, timedelta

import structlog
from core.db import get_session
from core.models import AcoExecution, FulfillmentQueue, InventoryState
from sqlalchemy import select

from .reservations import ReservationManager

logger = structlog.get_logger()

OFFER_TIMEOUT_MINUTES = 30


class Matchmaker:
    def __init__(self):
        self.reservations = ReservationManager()

    async def offer_to_item(
        self,
        run_id: str,
        item: FulfillmentQueue,
        path_indices: list[int],
        district_ids: list[str],
    ) -> list[AcoExecution]:
        if item.node_id not in district_ids:
            return []

        async with get_session() as session:
            inv_result = await session.execute(
                select(InventoryState).where(
                    InventoryState.node_id == item.node_id,
                    InventoryState.product_id == item.product_id,
                )
            )
            inv = inv_result.scalar_one_or_none()
            if not inv or inv.current_stock < item.qty_required:
                logger.info(
                    "insufficient_stock",
                    node_id=item.node_id,
                    product_id=item.product_id,
                )
                return []

            exec_entry = AcoExecution(
                exec_id=str(uuid.uuid4()),
                path_id=run_id,
                node_id=item.node_id,
                qty_assigned=item.qty_required,
                status="offered",
                offered_at=datetime.utcnow(),
                responded_at=None,
            )
            session.add(exec_entry)

            await self.reservations.create(
                queue_id=item.queue_id,
                qty=item.qty_required,
                expires_at=datetime.utcnow() + timedelta(minutes=OFFER_TIMEOUT_MINUTES),
            )

            item.status = "routing"
            await session.commit()
            await session.refresh(exec_entry)
            logger.info(
                "offer_made",
                exec_id=exec_entry.exec_id,
                node_id=item.node_id,
                qty=item.qty_required,
            )
            return [exec_entry]

    async def accept(self, exec_id: str) -> bool:
        async with get_session() as session:
            result = await session.execute(
                select(AcoExecution).where(AcoExecution.exec_id == exec_id)
            )
            exec_entry = result.scalar_one_or_none()
            if not exec_entry:
                return False
            exec_entry.status = "accepted"
            exec_entry.responded_at = datetime.utcnow()
            await session.commit()
            logger.info("offer_accepted", exec_id=exec_id)
            return True

    async def reject(
        self, exec_id: str, queue_id: str, reason_code: str = "capacity"
    ) -> bool:
        from core.models import RejectionLog

        async with get_session() as session:
            result = await session.execute(
                select(AcoExecution).where(AcoExecution.exec_id == exec_id)
            )
            exec_entry = result.scalar_one_or_none()
            if not exec_entry:
                return False
            exec_entry.status = "rejected"
            exec_entry.responded_at = datetime.utcnow()
            rejection = RejectionLog(
                node_id=exec_entry.node_id,
                path_id=exec_entry.path_id,
                reason_code=reason_code,
                qty_rejected=exec_entry.qty_assigned,
            )
            session.add(rejection)
            await self.reservations.release_by_queue(queue_id)
            await session.commit()
            logger.info("offer_rejected", exec_id=exec_id, reason=reason_code)
            return True
