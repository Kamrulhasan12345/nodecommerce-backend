"""Cypher queries for the Seller Knowledge Graph (SKG)."""

from neo4j import AsyncDriver

SEED_NODE = """
MATCH (n:SellerNode {node_id: $node_id})
RETURN n.node_id AS node_id, n.name AS name, n.district AS district,
       n.upazila AS upazila, n.node_type AS node_type
"""

GRAPH_RAG_SUBGRAPH = """
MATCH (n:SellerNode {node_id: $node_id})
CALL {
    MATCH (n)-[r:AFFINITY]->(p:Product)
    RETURN p AS target, r.score AS score, 'product' AS type
    UNION
    MATCH (n)-[:HAS_INTENT]->(i:Intent)
    RETURN i AS target, i.qty AS score, 'intent' AS type
    UNION
    MATCH (n)-[:HAS_SIGNAL]->(s:PastSignal)-[:ABOUT]->(p:Product)
    RETURN s AS target, s.multiplier AS score, 'signal' AS type
    UNION
    MATCH (n)-[:HAS_PATTERN]->(sp:SeasonalPattern)
    RETURN sp AS target, sp.cycle_value AS score, 'pattern' AS type
    UNION
    MATCH (n)-[:NEIGHBOR]-(neighbor:SellerNode)
    MATCH (neighbor)-[r2:AFFINITY]->(p2:Product)
    RETURN p2 AS target, r2.score AS score, 'neighbor_product' AS type
}
RETURN target, score, type
ORDER BY score DESC
LIMIT $limit
"""

KNN_SIMILAR_NODES = """
MATCH (n:SellerNode {node_id: $node_id})
MATCH (other:SellerNode)
WHERE other.node_id <> n.node_id
  AND n.district = other.district
OPTIONAL MATCH (n)-[r:AFFINITY]->(p:Product)<-[r2:AFFINITY]-(other)
WITH other, COUNT(p) AS shared_products
ORDER BY shared_products DESC
LIMIT $k
RETURN other.node_id AS node_id, other.name AS name, shared_products
"""

AFFINITY_SCORES = """
MATCH (n:SellerNode {node_id: $node_id})-[r:AFFINITY]->(p:Product {product_id: $product_id})
RETURN r.score AS affinity_score, r.score_date AS score_date
"""

TOP_N_PRODUCTS = """
MATCH (n:SellerNode {node_id: $node_id})-[r:AFFINITY]->(p:Product)
RETURN p.product_id AS product_id, p.name AS name, r.score AS affinity_score
ORDER BY r.score DESC
LIMIT $n
"""

NEIGHBOR_NODES = """
MATCH (n:SellerNode {node_id: $node_id})-[r:NEIGHBOR]-(neighbor:SellerNode)
RETURN neighbor.node_id AS node_id, neighbor.name AS name, r.distance_km AS distance_km
ORDER BY r.distance_km ASC
"""

PAST_SIGNALS = """
MATCH (n:SellerNode {node_id: $node_id})-[:HAS_SIGNAL]->(s:PastSignal)-[:ABOUT]->(p:Product)
RETURN s.signal_id AS signal_id, p.product_id AS product_id,
       s.multiplier AS multiplier, s.rationale AS rationale,
       s.approved AS approved, s.created_at AS created_at
ORDER BY s.created_at DESC
LIMIT $limit
"""

INTENTS = """
MATCH (n:SellerNode {node_id: $node_id})-[:HAS_INTENT]->(i:Intent)
WHERE i.valid_from <= datetime() AND i.valid_to >= datetime()
RETURN i.intent_id AS intent_id, i.qty AS qty,
       i.valid_from AS valid_from, i.valid_to AS valid_to, i.status AS status
"""

SEASONAL_PATTERNS = """
MATCH (n:SellerNode {node_id: $node_id})-[:HAS_PATTERN]->(sp:SeasonalPattern)
RETURN sp.cycle_type AS cycle_type, sp.cycle_value AS cycle_value,
       sp.month AS month, sp.product_id AS product_id
"""


async def run_query(driver: AsyncDriver, query: str, params: dict | None = None) -> list[dict]:
    async with driver.session() as session:
        result = await session.run(query, params or {})
        return [dict(r) async for r in result]


async def get_seed_node(driver: AsyncDriver, node_id: str) -> dict | None:
    result = await run_query(driver, SEED_NODE, {"node_id": node_id})
    return result[0] if result else None


async def get_subgraph(driver: AsyncDriver, node_id: str, limit: int = 50) -> list[dict]:
    return await run_query(driver, GRAPH_RAG_SUBGRAPH, {"node_id": node_id, "limit": limit})


async def get_knn_nodes(driver: AsyncDriver, node_id: str, k: int = 10) -> list[dict]:
    return await run_query(driver, KNN_SIMILAR_NODES, {"node_id": node_id, "k": k})


async def get_affinity(driver: AsyncDriver, node_id: str, product_id: str) -> dict | None:
    result = await run_query(driver, AFFINITY_SCORES, {"node_id": node_id, "product_id": product_id})
    return result[0] if result else None


async def get_top_products(driver: AsyncDriver, node_id: str, n: int = 10) -> list[dict]:
    return await run_query(driver, TOP_N_PRODUCTS, {"node_id": node_id, "n": n})


async def get_neighbors(driver: AsyncDriver, node_id: str) -> list[dict]:
    return await run_query(driver, NEIGHBOR_NODES, {"node_id": node_id})


async def get_past_signals(driver: AsyncDriver, node_id: str, limit: int = 20) -> list[dict]:
    return await run_query(driver, PAST_SIGNALS, {"node_id": node_id, "limit": limit})


async def get_active_intents(driver: AsyncDriver, node_id: str) -> list[dict]:
    return await run_query(driver, INTENTS, {"node_id": node_id})


async def get_seasonal_patterns(driver: AsyncDriver, node_id: str) -> list[dict]:
    return await run_query(driver, SEASONAL_PATTERNS, {"node_id": node_id})
