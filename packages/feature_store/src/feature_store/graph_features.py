"""v3 Graph feature module — computes f_graph_* columns from EKG sub-queries.

Sub-query A: WITHIN_DISTRICT neighbors → mean_demand_index, mean_demand_corr
Sub-query B: SAME_CLUSTER peers → peer_base_velocity
Sub-query D: CO_DEMANDED products → top_co_demand_corr, co_demand_velocity

Feature sets are written to the FeatureStore for each (upazila, product, period).
"""

from __future__ import annotations

from typing import Any

import structlog
from core.db import get_session
from core.models.layer2_forecasting import FeatureStore
from core.neo4j_client import get_neo4j_driver
from knowledge_graph.ekg.query import (
    get_cluster_peers,
    get_co_demanded_products,
    get_neighbor_demand_corr_mean,
    get_neighbor_di_mean,
    get_neighbor_upazilas,
    get_top_co_demand_corr,
)
from sqlalchemy import select

logger = structlog.get_logger(__name__)


async def compute_graph_features(period: str | None = None) -> int:
    """Query Neo4j sub-queries A/B/D and write f_graph_* to FeatureStore."""
    driver = await get_neo4j_driver()
    written = 0

    async with get_session() as session:
        upazila_result = await session.execute(
            select(FeatureStore.upazila_id, FeatureStore.product_id).distinct()
        )
        pairs: set[tuple[str, str]] = set()
        for r in upazila_result.all():
            pairs.add((r[0], r[1]))

        if not pairs:
            logger.warning("graph_features.no_upazilas")
            return 0

        for upazila_id, product_id in pairs:
            di_mean = await get_neighbor_di_mean(driver, upazila_id)
            demand_corr_mean = await get_neighbor_demand_corr_mean(driver, upazila_id)
            top_corr = await get_top_co_demand_corr(driver, product_id)

            neighbors = await get_neighbor_upazilas(driver, upazila_id, product_id)
            peers = await get_cluster_peers(driver, upazila_id, product_id)
            co_demanded = await get_co_demanded_products(driver, upazila_id, product_id)

            neighbor_base_velocities = [n.get("base_velocity", 0) or 0 for n in neighbors]
            peer_velocities = [p.get("base_velocity", 0) or 0 for p in peers]
            co_demand_velocities = [c.get("base_velocity", 0) or 0 for c in co_demanded]
            all_velocities = neighbor_base_velocities + peer_velocities + co_demand_velocities
            mean_velocity = sum(all_velocities) / max(len(all_velocities), 1)

            existing = await session.get(
                FeatureStore,
                (upazila_id, product_id, period or "unknown"),
            )
            if existing is None:
                continue

            existing.f_graph_mean_di_district_nbrs = round(di_mean, 4)
            existing.f_graph_mean_demand_corr = round(demand_corr_mean, 4)
            existing.f_graph_top_co_demand_corr = round(top_corr, 4)
            existing.f_graph_co_demand_velocity = round(mean_velocity, 4)

            await session.merge(existing)
            written += 1

    await driver.close()
    logger.info("graph_features.computed", pairs=len(pairs), written=written)
    return written
