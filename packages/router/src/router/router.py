import uuid
from enum import Enum

import structlog
from core.db import get_session
from core.models import (
    AdjustedLocalForecast,
    FastPathLog,
    FulfillmentQueue,
    HitlEscalation,
    InventoryState,
    MacroForecast,
    Node,
)
from sqlalchemy import select

logger = structlog.get_logger()


class RouteDecision(Enum):
    TRIVIAL = "TRIVIAL"
    DEFERRED = "DEFERRED"
    CRITICAL = "CRITICAL"
    COMPLEX = "COMPLEX"


class Router:
    async def route(self, queue_id: str) -> RouteDecision:
        async with get_session() as session:
            result = await session.execute(
                select(FulfillmentQueue).where(FulfillmentQueue.queue_id == queue_id)
            )
            item = result.scalar_one_or_none()
            if not item:
                raise ValueError(f"Queue item {queue_id} not found")

            decision = await self._classify(item, session)

            if decision == RouteDecision.TRIVIAL:
                inv_result = await session.execute(
                    select(InventoryState).where(
                        InventoryState.node_id == item.node_id,
                        InventoryState.product_id == item.product_id,
                    )
                )
                inv = inv_result.scalar_one_or_none()
                if inv and inv.current_stock >= item.qty_required * 1.2:
                    inv.current_stock -= item.qty_required
                    session.add(FastPathLog(
                        queue_id=item.queue_id,
                        decision="AUTO_FULFILL",
                        rationale="local stock meets 1.2x threshold",
                        qty_fulfilled=item.qty_required,
                    ))
                    item.status = "completed"
                    logger.info(
                        "auto_fulfilled",
                        queue_id=item.queue_id,
                        node_id=item.node_id,
                        qty=item.qty_required,
                    )
                else:
                    item.status = "failed"

            elif decision == RouteDecision.DEFERRED:
                session.add(FastPathLog(
                    queue_id=item.queue_id,
                    decision="DEFERRED",
                    rationale="macro coverage sufficient",
                ))
                item.status = "deferred"

            elif decision == RouteDecision.CRITICAL:
                escalation = HitlEscalation(
                    escalation_id=str(uuid.uuid4()),
                    queue_id=queue_id,
                    reason_code="critical_unmet_demand",
                    approval_status="pending",
                )
                session.add(escalation)
                item.status = "escalated"

            else:
                item.status = "queued"

            await session.commit()

        logger.info("routed", queue_id=queue_id, decision=decision.value)
        return decision

    async def _classify(
        self, item: FulfillmentQueue, session
    ) -> RouteDecision:
        if await self._is_trivial(item, session):
            return RouteDecision.TRIVIAL
        if await self._is_critical(item, session):
            return RouteDecision.CRITICAL
        if await self._is_deferred(item, session):
            return RouteDecision.DEFERRED
        return RouteDecision.COMPLEX

    async def _is_trivial(self, item: FulfillmentQueue, session) -> bool:
        inv_result = await session.execute(
            select(InventoryState).where(
                InventoryState.node_id == item.node_id,
                InventoryState.product_id == item.product_id,
            )
        )
        inv = inv_result.scalar_one_or_none()
        if not inv:
            return False
        return inv.current_stock >= item.qty_required * 1.2

    async def _is_critical(self, item: FulfillmentQueue, session) -> bool:
        if item.priority >= 8:
            return True
        if item.priority >= 6:
            result = await session.execute(
                select(AdjustedLocalForecast).where(
                    AdjustedLocalForecast.node_id == item.node_id,
                    AdjustedLocalForecast.product_id == item.product_id,
                )
            )
            adj = result.scalar_one_or_none()
            if not adj or not adj.macro_collision_checked:
                return True
        return False

    async def _is_deferred(self, item: FulfillmentQueue, session) -> bool:
        node_result = await session.execute(
            select(Node).where(Node.node_id == item.node_id)
        )
        node = node_result.scalar_one_or_none()
        if not node or not node.district:
            return False
        mf_result = await session.execute(
            select(MacroForecast).where(
                MacroForecast.district_id == node.district,
                MacroForecast.product_id == item.product_id,
                MacroForecast.p90_macro > 0,
            ).limit(1)
        )
        return mf_result.scalar_one_or_none() is not None
