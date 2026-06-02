import numpy as np
import structlog
from core.db import get_session
from core.models import DeliveryCost, Node, NodeReliability, PheromoneTrail
from sqlalchemy import select

logger = structlog.get_logger()

RELIABILITY_PENALTY_WEIGHT = 0.3
PHEROMONE_BOOST_WEIGHT = 0.2


class GraphBuilder:
    async def build_district_graph(self) -> tuple[np.ndarray, list[str], dict]:
        async with get_session() as session:
            nodes_result = await session.execute(
                select(Node).where(Node.node_type == "district")
            )
            districts = list(nodes_result.scalars().all())
            district_ids = [d.node_id for d in districts]
            n = len(district_ids)
            if n == 0:
                return np.zeros((0, 0)), [], {}

            cost_matrix = np.full((n, n), np.inf)
            district_set = set(district_ids)

            rel_result = await session.execute(
                select(NodeReliability).where(
                    NodeReliability.node_id.in_(district_ids)
                )
            )
            reliability = {
                r.node_id: r.reliability_score
                for r in rel_result.scalars().all()
            }

            dc_result = await session.execute(
                select(DeliveryCost).where(
                    DeliveryCost.from_node_id.in_(district_ids),
                    DeliveryCost.to_node_id.in_(district_ids),
                )
            )
            dc_rows = list(dc_result.scalars().all())
            dc_map = {(dc.from_node_id, dc.to_node_id): dc for dc in dc_rows}

            for i, from_id in enumerate(district_ids):
                for j, to_id in enumerate(district_ids):
                    if i == j:
                        continue
                    dc = dc_map.get((from_id, to_id))
                    if not dc:
                        continue
                    base = dc.cost_per_unit * dc.distance_km
                    penalty = (
                        1.0 - reliability.get(to_id, 1.0)
                    ) * RELIABILITY_PENALTY_WEIGHT
                    cost_matrix[i, j] = base + penalty

            pheromone_result = await session.execute(
                select(PheromoneTrail).where(
                    PheromoneTrail.from_node_id.in_(district_ids),
                    PheromoneTrail.to_node_id.in_(district_ids),
                )
            )
            for pt in pheromone_result.scalars().all():
                if pt.from_node_id in district_set and pt.to_node_id in district_set:
                    i = district_ids.index(pt.from_node_id)
                    j = district_ids.index(pt.to_node_id)
                    if not np.isinf(cost_matrix[i, j]):
                        cost_matrix[i, j] -= pt.trail_strength * PHEROMONE_BOOST_WEIGHT

            cost_matrix = np.maximum(cost_matrix, 0.01)
            meta = {
                "district_ids": district_ids,
                "reliability": reliability,
            }
            return cost_matrix, district_ids, meta

    async def build_upazila_cascade(
        self, district_id: str
    ) -> tuple[np.ndarray, list[str]]:
        async with get_session() as session:
            nodes_result = await session.execute(
                select(Node).where(
                    Node.node_type == "upazila",
                    Node.district == district_id,
                )
            )
            upazilas = list(nodes_result.scalars().all())
            upazila_ids = [u.node_id for u in upazilas]
            m = len(upazila_ids)
            if m == 0:
                return np.zeros((0, 0)), []

            cost_matrix = np.full((m, m), np.inf)

            dc_result = await session.execute(
                select(DeliveryCost).where(
                    DeliveryCost.from_node_id.in_(upazila_ids),
                    DeliveryCost.to_node_id.in_(upazila_ids),
                )
            )
            dc_map = {(dc.from_node_id, dc.to_node_id): dc for dc in dc_result.scalars().all()}

            for i, from_id in enumerate(upazila_ids):
                for j, to_id in enumerate(upazila_ids):
                    if i == j:
                        continue
                    dc = dc_map.get((from_id, to_id))
                    if not dc:
                        continue
                    cost_matrix[i, j] = dc.cost_per_unit * dc.distance_km

            cost_matrix = np.maximum(cost_matrix, 0.01)
            return cost_matrix, upazila_ids
