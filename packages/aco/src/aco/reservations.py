import uuid
from datetime import datetime

import structlog
from core.db import get_session
from core.models import InventoryReservation
from sqlalchemy import select

logger = structlog.get_logger()


class ReservationManager:
    async def create(
        self,
        queue_id: str,
        qty: float,
        expires_at: datetime,
    ) -> InventoryReservation:
        async with get_session() as session:
            reservation = InventoryReservation(
                reservation_id=str(uuid.uuid4()),
                queue_id=queue_id,
                qty=qty,
                reserved_until=expires_at,
                status="active",
            )
            session.add(reservation)
            await session.commit()
            await session.refresh(reservation)
            return reservation

    async def release(self, reservation_id: str) -> bool:
        async with get_session() as session:
            result = await session.execute(
                select(InventoryReservation).where(
                    InventoryReservation.reservation_id == reservation_id
                )
            )
            reservation = result.scalar_one_or_none()
            if not reservation:
                return False
            reservation.status = "released"
            await session.commit()
            logger.info("reservation_released", reservation_id=reservation_id)
            return True

    async def release_by_queue(self, queue_id: str) -> int:
        async with get_session() as session:
            result = await session.execute(
                select(InventoryReservation).where(
                    InventoryReservation.queue_id == queue_id,
                    InventoryReservation.status == "active",
                )
            )
            reservations = list(result.scalars().all())
            for r in reservations:
                r.status = "released"
            await session.commit()
            logger.info(
                "reservations_released_by_queue",
                queue_id=queue_id,
                count=len(reservations),
            )
            return len(reservations)

    async def expire_stale(self) -> int:
        async with get_session() as session:
            result = await session.execute(
                select(InventoryReservation).where(
                    InventoryReservation.reserved_until < datetime.utcnow(),
                    InventoryReservation.status == "active",
                )
            )
            stale = list(result.scalars().all())
            for r in stale:
                r.status = "expired"
            await session.commit()
            if stale:
                logger.info("expired_stale_reservations", count=len(stale))
            return len(stale)
