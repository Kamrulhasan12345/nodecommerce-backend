"""v3 SKG queries — LocalReseller subgraph retrieval for GraphRAG context.

Uses v3 labels: LocalReseller, Product, PastSignal, Intent
"""

from typing import Any

from neo4j import AsyncDriver

SEED_NODE = """
MATCH (l:LocalReseller {id: $node_id})
RETURN l.id AS node_id, l.name AS name,
       l.upazila_id AS upazila_id, 'LocalReseller' AS tier
"""

SUBGRAPH = """
MATCH (l:LocalReseller {id: $node_id})
CALL {
    MATCH (l)-[s:STOCKED_AT]-(p:Product)
    RETURN p AS target, s.base_velocity AS score, 'product' AS type
    UNION
    MATCH (l)-[:HAS_INTENT]->(i:Intent)
    RETURN i AS target, i.qty AS score, 'intent' AS type
    UNION
    MATCH (l)-[:HAS_SIGNAL]->(s:PastSignal)-[:ABOUT]->(p:Product)
    RETURN s AS target, s.requested_qty AS score, 'signal' AS type
}
RETURN target, score, type
ORDER BY score DESC
LIMIT $limit
"""

KNN_SIMILAR_NODES = """
MATCH (l:LocalReseller {id: $node_id})
MATCH (other:LocalReseller)
WHERE other.id <> l.id
  AND l.upazila_id = other.upazila_id
OPTIONAL MATCH (l)-[s:STOCKED_AT]-(p:Product)<-[s2:STOCKED_AT]-(other)
WITH other, COUNT(p) AS shared_products
ORDER BY shared_products DESC
LIMIT $k
RETURN other.id AS node_id, other.name AS name, shared_products
"""

TOP_PRODUCTS = """
MATCH (l:LocalReseller {id: $node_id})-[s:STOCKED_AT]-(p:Product)
RETURN p.id AS product_id, p.name AS name, s.base_velocity AS affinity_score
ORDER BY s.base_velocity DESC
LIMIT $n
"""

NEIGHBOR_NODES = """
MATCH (u:Upazila {id: $upazila_id})
MATCH (u)<-[:LOCATED_IN]-(l:LocalReseller)
MATCH (l)-[s:STOCKED_AT]-(p:Product)
RETURN l.id AS node_id, l.name AS name, p.id AS product_id,
       s.base_velocity AS affinity_score
ORDER BY s.base_velocity DESC
"""

PAST_SIGNALS = """
MATCH (l:LocalReseller {id: $node_id})-[:HAS_SIGNAL]->(s:PastSignal)-[:ABOUT]->(p:Product)
RETURN s.signal_id AS signal_id, p.id AS product_id,
       s.requested_qty AS requested_qty, s.surplus_qty AS surplus_qty,
       s.rationale AS rationale, s.approved AS approved,
       s.created_at AS created_at
ORDER BY s.created_at DESC
LIMIT $limit
"""

INTENTS = """
MATCH (l:LocalReseller {id: $node_id})-[:HAS_INTENT]->(i:Intent)
WHERE i.valid_from <= datetime() AND i.valid_to >= datetime()
RETURN i.intent_id AS intent_id, i.qty AS qty,
       i.valid_from AS valid_from, i.valid_to AS valid_to, i.status AS status
"""


async def run_query(driver: AsyncDriver, query: str, params: dict | None = None) -> list[dict]:
    async with driver.session() as session:
        result = await session.run(query, params or {})
        return [dict(r) async for r in result]


async def get_seed_node(driver: AsyncDriver, node_id: str) -> dict | None:
    result = await run_query(driver, SEED_NODE, {"node_id": node_id})
    return result[0] if result else None


async def get_subgraph(driver: AsyncDriver, node_id: str, limit: int = 50) -> list[dict]:
    return await run_query(driver, SUBGRAPH, {"node_id": node_id, "limit": limit})


async def get_knn_nodes(driver: AsyncDriver, node_id: str, k: int = 10) -> list[dict]:
    return await run_query(driver, KNN_SIMILAR_NODES, {"node_id": node_id, "k": k})


async def get_top_products(driver: AsyncDriver, node_id: str, n: int = 10) -> list[dict]:
    return await run_query(driver, TOP_PRODUCTS, {"node_id": node_id, "n": n})


async def get_neighbors(driver: AsyncDriver, upazila_id: str) -> list[dict]:
    return await run_query(driver, NEIGHBOR_NODES, {"upazila_id": upazila_id})


async def get_past_signals(driver: AsyncDriver, node_id: str, limit: int = 20) -> list[dict]:
    return await run_query(driver, PAST_SIGNALS, {"node_id": node_id, "limit": limit})


async def get_active_intents(driver: AsyncDriver, node_id: str) -> list[dict]:
    return await run_query(driver, INTENTS, {"node_id": node_id})
