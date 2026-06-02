import uuid

import structlog
from core.db import get_session
from core.models import HitlEscalation
from sqlalchemy import select

logger = structlog.get_logger()


async def escalate(queue_id: str, reason_code: str) -> HitlEscalation:
    async with get_session() as session:
        escalation = HitlEscalation(
            escalation_id=str(uuid.uuid4()),
            queue_id=queue_id,
            reason_code=reason_code,
            approval_status="pending",
        )
        session.add(escalation)
        await session.commit()
        await session.refresh(escalation)
        logger.info("escalated", queue_id=queue_id, reason=reason_code)
        return escalation


async def get_open_escalations(
    limit: int = 50, offset: int = 0
) -> list[HitlEscalation]:
    async with get_session() as session:
        result = await session.execute(
            select(HitlEscalation)
            .where(HitlEscalation.approval_status == "pending")
            .offset(offset)
            .limit(limit)
        )
        return list(result.scalars().all())


async def approve(
    escalation_id: str,
    approved_by: str,
    approved_qty: float | None = None,
) -> HitlEscalation | None:
    async with get_session() as session:
        result = await session.execute(
            select(HitlEscalation).where(HitlEscalation.escalation_id == escalation_id)
        )
        escalation = result.scalar_one_or_none()
        if not escalation:
            return None
        escalation.approval_status = "approved"
        escalation.approved_by = approved_by
        if approved_qty is not None:
            escalation.approved_qty = approved_qty
        await session.commit()
        logger.info("hitl_approved", escalation_id=escalation_id, by=approved_by)
        return escalation


async def reject(escalation_id: str, approved_by: str) -> HitlEscalation | None:
    async with get_session() as session:
        result = await session.execute(
            select(HitlEscalation).where(HitlEscalation.escalation_id == escalation_id)
        )
        escalation = result.scalar_one_or_none()
        if not escalation:
            return None
        escalation.approval_status = "rejected"
        escalation.approved_by = approved_by
        await session.commit()
        logger.info("hitl_rejected", escalation_id=escalation_id, by=approved_by)
        return escalation
