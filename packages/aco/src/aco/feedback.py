from datetime import datetime, timedelta

import structlog
from core.db import get_session
from core.models import (
    AcoExecution,
    AcoPath,
    DeliveryManifest,
    NodeFulfillmentRate,
    NodeReliability,
    PheromoneTrail,
    RejectionLog,
)
from sqlalchemy import func, join, select

from .engine import EVAPORATION_RATE

logger = structlog.get_logger()
RELIABILITY_WINDOW_DAYS = 30


class FeedbackManager:
    async def update_after_run(self, run_id: str) -> None:
        await self._update_reliability()
        await self._update_pheromones(run_id)
        await self._update_fulfillment_rates()

    async def _update_reliability(self) -> None:
        cutoff = datetime.utcnow() - timedelta(days=RELIABILITY_WINDOW_DAYS)
        async with get_session() as session:
            nodes_result = await session.execute(
                select(AcoExecution.node_id).distinct()
            )
            node_ids = {row[0] for row in nodes_result.all()}

            for node_id in node_ids:
                fulfilled = await session.execute(
                    select(func.count())
                    .select_from(AcoExecution)
                    .where(
                        AcoExecution.node_id == node_id,
                        AcoExecution.status == "committed",
                        AcoExecution.responded_at >= cutoff,
                    )
                )
                total = await session.execute(
                    select(func.count())
                    .select_from(AcoExecution)
                    .where(
                        AcoExecution.node_id == node_id,
                        AcoExecution.offered_at >= cutoff,
                    )
                )
                rejected = await session.execute(
                    select(func.count())
                    .select_from(RejectionLog)
                    .where(
                        RejectionLog.node_id == node_id,
                    )
                )

                fulfilled_count = fulfilled.scalar() or 0
                total_count = total.scalar() or 0
                rejected_count = rejected.scalar() or 0

                fulfillment_rate = fulfilled_count / max(total_count, 1)
                rejection_rate = rejected_count / max(total_count, 1)

                existing = await session.execute(
                    select(NodeReliability).where(NodeReliability.node_id == node_id)
                )
                rel = existing.scalar_one_or_none()
                if rel:
                    rel.reliability_score = fulfillment_rate * 0.7 + rel.reliability_score * 0.3
                    rel.rejection_rate_30d = rejection_rate
                    rel.fulfillment_rate_30d = fulfillment_rate
                else:
                    session.add(NodeReliability(
                        node_id=node_id,
                        reliability_score=fulfillment_rate,
                        rejection_rate_30d=rejection_rate,
                        fulfillment_rate_30d=fulfillment_rate,
                    ))
            await session.commit()

    async def _update_pheromones(self, run_id: str) -> None:
        async with get_session() as session:
            paths_result = await session.execute(
                select(AcoPath).where(AcoPath.run_id == run_id)
            )
            paths = list(paths_result.scalars().all())

            for path in paths:
                nodes = path.nodes_ordered
                deposit = 1.0 / max(path.total_cost, 0.01)
                for i in range(len(nodes) - 1):
                    from_id = nodes[i]
                    to_id = nodes[i + 1]
                    existing = await session.execute(
                        select(PheromoneTrail).where(
                            PheromoneTrail.from_node_id == from_id,
                            PheromoneTrail.to_node_id == to_id,
                        )
                    )
                    pt = existing.scalar_one_or_none()
                    if pt:
                        pt.trail_strength = pt.trail_strength * (1 - EVAPORATION_RATE) + deposit
                    else:
                        session.add(PheromoneTrail(
                            from_node_id=from_id,
                            to_node_id=to_id,
                            trail_strength=deposit,
                        ))
            await session.commit()

    async def _update_fulfillment_rates(self) -> None:
        cutoff = datetime.utcnow() - timedelta(days=RELIABILITY_WINDOW_DAYS)
        async with get_session() as session:
            nodes_result = await session.execute(
                select(AcoExecution.node_id).distinct()
            )
            node_ids = {row[0] for row in nodes_result.all()}

            for node_id in node_ids:
                delivered = await session.execute(
                    select(func.count())
                    .select_from(
                        join(
                            DeliveryManifest,
                            AcoExecution,
                            DeliveryManifest.exec_id == AcoExecution.exec_id,
                        )
                    )
                    .where(
                        DeliveryManifest.from_node_id == node_id,
                        DeliveryManifest.status == "delivered",
                        AcoExecution.responded_at >= cutoff,
                    )
                )
                total_committed = await session.execute(
                    select(func.count())
                    .select_from(AcoExecution)
                    .where(
                        AcoExecution.node_id == node_id,
                        AcoExecution.status == "committed",
                        AcoExecution.responded_at >= cutoff,
                    )
                )

                delivered_count = delivered.scalar() or 0
                committed_count = total_committed.scalar() or 0

                rate = delivered_count / max(committed_count, 1)

                existing = await session.execute(
                    select(NodeFulfillmentRate).where(NodeFulfillmentRate.node_id == node_id)
                )
                nfr = existing.scalar_one_or_none()
                if nfr:
                    nfr.rate_30d = rate
                else:
                    session.add(NodeFulfillmentRate(node_id=node_id, rate_30d=rate))
            await session.commit()
