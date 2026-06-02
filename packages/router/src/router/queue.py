import uuid

import structlog
from core.db import get_session
from core.models import FulfillmentQueue
from sqlalchemy import delete, select, update

logger = structlog.get_logger()

VALID_TRANSITIONS = {
    "pending": ["queued", "cancelled"],
    "queued": ["routing", "cancelled"],
    "routing": ["fulfilling", "deferred", "escalated", "cancelled"],
    "fulfilling": ["completed", "partial", "failed"],
    "completed": [],
    "partial": ["fulfilling", "failed"],
    "deferred": ["queued", "cancelled"],
    "escalated": ["queued", "cancelled"],
    "failed": [],
    "cancelled": [],
}


async def get_queue_item(queue_id: str) -> FulfillmentQueue | None:
    async with get_session() as session:
        result = await session.execute(
            select(FulfillmentQueue).where(FulfillmentQueue.queue_id == queue_id)
        )
        return result.scalar_one_or_none()


async def get_queued_items(
    limit: int = 50, offset: int = 0, status: str | None = None
) -> list[FulfillmentQueue]:
    async with get_session() as session:
        stmt = select(FulfillmentQueue)
        if status:
            stmt = stmt.where(FulfillmentQueue.status == status)
        stmt = stmt.order_by(FulfillmentQueue.priority.desc()).offset(offset).limit(limit)
        result = await session.execute(stmt)
        return list(result.scalars().all())


async def create_queue_item(
    node_id: str,
    product_id: str,
    qty_required: float,
    source_type: str = "demand",
    priority: int = 5,
) -> FulfillmentQueue:
    async with get_session() as session:
        item = FulfillmentQueue(
            queue_id=str(uuid.uuid4()),
            source_type=source_type,
            node_id=node_id,
            product_id=product_id,
            qty_required=qty_required,
            status="pending",
            priority=priority,
        )
        session.add(item)
        await session.commit()
        await session.refresh(item)
        return item


async def transition_status(
    queue_id: str, new_status: str
) -> FulfillmentQueue | None:
    async with get_session() as session:
        result = await session.execute(
            select(FulfillmentQueue).where(FulfillmentQueue.queue_id == queue_id)
        )
        item = result.scalar_one_or_none()
        if not item:
            return None
        allowed = VALID_TRANSITIONS.get(item.status, [])
        if new_status not in allowed:
            logger.warning(
                "invalid_transition",
                queue_id=queue_id,
                from_status=item.status,
                to_status=new_status,
            )
            return None
        stmt = (
            update(FulfillmentQueue)
            .where(FulfillmentQueue.queue_id == queue_id)
            .values(status=new_status)
        )
        await session.execute(stmt)
        await session.commit()
        item.status = new_status
        return item


async def delete_queue_item(queue_id: str) -> bool:
    async with get_session() as session:
        result = await session.execute(
            delete(FulfillmentQueue).where(FulfillmentQueue.queue_id == queue_id)
        )
        await session.commit()
        return result.rowcount > 0
