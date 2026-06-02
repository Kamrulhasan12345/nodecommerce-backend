import uuid

import structlog
from core.db import get_session
from core.models import AcoPath, AcoRun, FulfillmentQueue
from sqlalchemy import select

from .engine import ACOEngine
from .execution import ExecutionManager
from .feedback import FeedbackManager
from .graph_builder import GraphBuilder
from .matchmaking import Matchmaker

logger = structlog.get_logger()


class ACOCoordinator:
    def __init__(self):
        self.graph_builder = GraphBuilder()
        self.engine = ACOEngine()
        self.matchmaker = Matchmaker()
        self.execution = ExecutionManager()
        self.feedback = FeedbackManager()

    async def trigger(self, queue_id: str | None = None) -> str:
        run_id = str(uuid.uuid4())
        async with get_session() as session:
            run = AcoRun(
                run_id=run_id,
                trigger_type="manual" if queue_id else "scheduled",
                params={"queue_id": queue_id} if queue_id else {},
            )
            session.add(run)
            await session.commit()

        if queue_id:
            await self._route_single(run_id, queue_id)
        else:
            await self._route_all(run_id)

        await self.feedback.update_after_run(run_id)
        logger.info("aco_completed", run_id=run_id)
        return run_id

    async def _route_single(self, run_id: str, queue_id: str) -> None:
        async with get_session() as session:
            result = await session.execute(
                select(FulfillmentQueue).where(FulfillmentQueue.queue_id == queue_id)
            )
            item = result.scalar_one_or_none()
            if not item:
                logger.warning("queue_item_not_found", queue_id=queue_id)
                return

            cost_matrix, district_ids, _ = await self.graph_builder.build_district_graph()
            path_indices, total_cost = self.engine.solve_global(cost_matrix)
            await self._store_path(run_id, path_indices, district_ids, total_cost, rank=1)

            executions = await self.matchmaker.offer_to_item(
                run_id, item, path_indices, district_ids
            )

            if executions:
                await self.execution.batch_commit(
                    [(e.exec_id, item.queue_id, item.product_id) for e in executions]
                )

    async def _route_all(self, run_id: str) -> None:
        cost_matrix, district_ids, meta = await self.graph_builder.build_district_graph()
        async with get_session() as session:
            items_result = await session.execute(
                select(FulfillmentQueue).where(
                    FulfillmentQueue.status.in_(["queued", "routing"])
                ).order_by(FulfillmentQueue.priority.desc())
            )
            items = list(items_result.scalars().all())

        if not items:
            logger.info("no_items_to_route", run_id=run_id)
            return

        path_indices, total_cost = self.engine.solve_global(cost_matrix)
        await self._store_path(run_id, path_indices, district_ids, total_cost, rank=1)

        for district_idx in path_indices:
            if district_idx >= len(district_ids):
                continue
            district_id = district_ids[district_idx]
            upazila_matrix, upazila_ids = (
                await self.graph_builder.build_upazila_cascade(district_id)
            )
            if upazila_matrix.shape[0] == 0:
                continue
            local_path, local_cost = self.engine.solve_local(upazila_matrix, 0)
            logger.info(
                "local_path_found",
                district_id=district_id,
                path=local_path,
                cost=local_cost,
            )

        all_executions: list[tuple[str, str, str]] = []
        for item in items:
            executions = await self.matchmaker.offer_to_item(
                run_id, item, path_indices, district_ids
            )
            all_executions.extend(
                [(e.exec_id, item.queue_id, item.product_id) for e in executions]
            )

        if all_executions:
            await self.execution.batch_commit(all_executions)

    async def _store_path(
        self,
        run_id: str,
        path_indices: list[int],
        node_ids: list[str],
        total_cost: float,
        rank: int,
    ) -> None:
        nodes_ordered = [str(node_ids[int(i)]) for i in path_indices if int(i) < len(node_ids)]
        if not nodes_ordered:
            return
        async with get_session() as session:
            p = AcoPath(
                path_id=str(uuid.uuid4()),
                run_id=run_id,
                nodes_ordered=nodes_ordered,
                total_cost=total_cost if total_cost != float("inf") else 999999.0,
                rank=rank,
            )
            session.add(p)
            await session.commit()
