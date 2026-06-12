"""v3 Neo4j materialization — populates SKG and computes GraphRagCache.

Monthly job:
1. Upserts District, Upazila, LocalReseller, Product nodes from PostgreSQL
2. Creates WITHIN_DISTRICT edges (all upazila pairs per district)
3. Creates STOCKED_AT edges from RecsysScore data
4. Computes GraphRagCache entries using sub-queries A/B/D
"""

from collections import defaultdict
from datetime import UTC, date, datetime
from typing import Any

import structlog
from core.config import settings
from core.db import get_session
from core.models.layer1_raw import Node, Product
from core.models.layer2_forecasting import GraphRagCache, RecsysScore
from core.neo4j_client import get_neo4j_driver
from core.redis_client import cache_set
from sqlalchemy import select

from knowledge_graph.ekg.query import (
    get_neighbor_demand_corr_mean,
    get_neighbor_di_mean,
    get_top_co_demand_corr,
)
from knowledge_graph.ekg.writer import (
    batch_upsert_stocked_at,
    batch_upsert_within_district,
    upsert_co_demanded,
    upsert_product,
    upsert_upazila,
)
from knowledge_graph.skg.writer import upsert_neo4j_node

logger = structlog.get_logger(__name__)


async def _materialize_nodes(session) -> tuple[int, int, int]:
    driver = await get_neo4j_driver()
    result = await session.execute(select(Node))
    nodes = result.scalars().all()

    upazila_ids: set[str] = set()
    for node in nodes:
        await upsert_neo4j_node(
            driver,
            node_id=node.node_id,
            name=node.name,
            tier=node.tier,
            district_id=node.district_id,
            upazila_id=node.upazila_id,
        )
        if node.tier == "upazila":
            upazila_ids.add(node.node_id)

    result = await session.execute(select(Product))
    products = result.scalars().all()
    for product in products:
        await upsert_product(
            driver,
            product_id=product.product_id,
            name=product.name,
            category=product.category or "",
        )
    return len(nodes), len(products), len(upazila_ids)


async def _materialize_stocked_at(session) -> int:
    driver = await get_neo4j_driver()
    result = await session.execute(select(RecsysScore))
    rows = result.scalars().all()
    seen: dict[tuple[str, str], RecsysScore] = {}
    for row in rows:
        key = (row.node_id, row.product_id)
        if key not in seen or row.score_date > seen[key].score_date:
            seen[key] = row
    batch = [
        {
            "product_id": row.product_id,
            "upazila_id": row.node_id,
            "base_velocity": row.affinity_score or 0.0,
            "obs_count": 0,
        }
        for row in seen.values()
    ]
    batch_size = settings.GRAPHRAG_NEO4J_BATCH_SIZE
    total = 0
    for i in range(0, len(batch), batch_size):
        chunk = batch[i : i + batch_size]
        await batch_upsert_stocked_at(driver, chunk)
        total += len(chunk)
    return total


async def _materialize_within_district(session) -> int:
    driver = await get_neo4j_driver()
    result = await session.execute(
        select(Node.node_id, Node.district_id).where(Node.tier == "upazila")
    )
    rows = result.all()
    by_district: dict[str, list[Any]] = defaultdict(list)
    for r in rows:
        by_district[r.district_id].append(r)
    batch = []
    for district, nodes in by_district.items():
        for i in range(len(nodes)):
            for j in range(i + 1, len(nodes)):
                batch.append({
                    "u1_id": nodes[i].node_id,
                    "u2_id": nodes[j].node_id,
                })
    if not batch:
        return 0
    batch_size = settings.GRAPHRAG_NEO4J_BATCH_SIZE
    for i in range(0, len(batch), batch_size):
        chunk = batch[i : i + batch_size]
        await batch_upsert_within_district(driver, chunk)
    return len(batch)


async def _compute_and_write_cache(session, today: date) -> dict[str, int]:
    driver = await get_neo4j_driver()
    result = await session.execute(select(RecsysScore))
    rows = result.scalars().all()
    seen: dict[tuple[str, str], RecsysScore] = {}
    for row in rows:
        key = (row.node_id, row.product_id)
        if key not in seen or row.score_date > seen[key].score_date:
            seen[key] = row

    cache_entries: list[dict[str, Any]] = []
    redis_data: dict[str, float] = {}

    for key, recsys_row in seen.items():
        upazila_id = recsys_row.node_id
        product_id = recsys_row.product_id

        di_mean = await get_neighbor_di_mean(driver, upazila_id)
        demand_corr_mean = await get_neighbor_demand_corr_mean(driver, upazila_id)
        top_corr = await get_top_co_demand_corr(driver, product_id)

        event_history = {}

        cache_entries.append({
            "node_id": upazila_id,
            "product_id": product_id,
            "materialized_date": today,
            "materialized_at": datetime.now(UTC),
            "neighbor_di_mean": di_mean,
            "neighbor_demand_corr_mean": demand_corr_mean,
            "top_co_demand_corr": top_corr,
            "event_history": event_history,
        })
        redis_key = f"graphrag:{upazila_id}:{product_id}"
        redis_data[redis_key] = 0.0

    for entry in cache_entries:
        await session.merge(GraphRagCache(**entry))

    ttl = settings.GRAPHRAG_CACHE_TTL_HOURS * 3600
    for rkey, rval in redis_data.items():
        await cache_set(rkey, rval, ttl_seconds=ttl)

    return {
        "cache_entries": len(cache_entries),
    }


async def materialize_all(force: bool = False) -> dict[str, int]:
    logger.info("materialize.start", force=force)
    async with get_session() as session:
        n_nodes, n_products, n_upazilas = await _materialize_nodes(session)
        n_stocked = await _materialize_stocked_at(session)
        n_neighbors = await _materialize_within_district(session)
        cache_stats = await _compute_and_write_cache(session, date.today())
    logger.info(
        "materialize.complete",
        nodes=n_nodes,
        products=n_products,
        upazilas=n_upazilas,
        stocked=n_stocked,
        neighbors=n_neighbors,
        **cache_stats,
    )
    return {
        "nodes": n_nodes,
        "products": n_products,
        "upazilas": n_upazilas,
        "stocked": n_stocked,
        "neighbors": n_neighbors,
        "cache_entries": cache_stats["cache_entries"],
    }
