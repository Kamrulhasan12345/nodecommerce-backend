"""Neo4j write operations for the Seller Knowledge Graph (SKG)."""

from datetime import datetime
from typing import Any

from neo4j import AsyncDriver


async def _run(driver: AsyncDriver, query: str, params: dict[str, Any] | None = None) -> None:
    async with driver.session() as session:
        result = await session.run(query, params or {})
        await result.consume()


async def upsert_seller_node(driver: AsyncDriver, node_id: str, name: str, district: str, upazila: str, node_type: str) -> None:
    query = """
    MERGE (n:SellerNode {node_id: $node_id})
    SET n.name = $name, n.district = $district,
        n.upazila = $upazila, n.node_type = $node_type
    """
    await _run(driver, query, {"node_id": node_id, "name": name, "district": district, "upazila": upazila, "node_type": node_type})


async def upsert_product(driver: AsyncDriver, product_id: str, name: str, category: str) -> None:
    query = """
    MERGE (p:Product {product_id: $product_id})
    SET p.name = $name, p.category = $category
    """
    await _run(driver, query, {"product_id": product_id, "name": name, "category": category})


async def upsert_affinity(driver: AsyncDriver, node_id: str, product_id: str, score: float, score_date: datetime | None = None) -> None:
    query = """
    MATCH (n:SellerNode {node_id: $node_id})
    MATCH (p:Product {product_id: $product_id})
    MERGE (n)-[r:AFFINITY]->(p)
    SET r.score = $score, r.score_date = $score_date
    """
    await _run(driver, query, {"node_id": node_id, "product_id": product_id, "score": score, "score_date": str(score_date.date()) if score_date else None})


async def upsert_neighbor(driver: AsyncDriver, from_node_id: str, to_node_id: str, distance_km: float, edge_type: str = "upazila") -> None:
    query = """
    MATCH (a:SellerNode {node_id: $from_node_id})
    MATCH (b:SellerNode {node_id: $to_node_id})
    MERGE (a)-[r:NEIGHBOR]->(b)
    SET r.distance_km = $distance_km, r.edge_type = $edge_type
    """
    await _run(driver, query, {"from_node_id": from_node_id, "to_node_id": to_node_id, "distance_km": distance_km, "edge_type": edge_type})


async def upsert_intent(driver: AsyncDriver, intent_id: str, node_id: str, qty: float, valid_from: datetime, valid_to: datetime, status: str, product_id: str | None = None) -> None:
    query = """
    MATCH (n:SellerNode {node_id: $node_id})
    MERGE (i:Intent {intent_id: $intent_id})
    SET i.qty = $qty, i.valid_from = $valid_from,
        i.valid_to = $valid_to, i.status = $status
    MERGE (n)-[:HAS_INTENT]->(i)
    """
    if product_id:
        query += """
        WITH i
        MATCH (p:Product {product_id: $product_id})
        MERGE (i)-[:FOR_PRODUCT]->(p)
        """
    await _run(driver, query, {"intent_id": intent_id, "node_id": node_id, "qty": qty, "valid_from": valid_from.isoformat(), "valid_to": valid_to.isoformat(), "status": status, "product_id": product_id})


async def upsert_past_signal(driver: AsyncDriver, signal_id: str, node_id: str, product_id: str, multiplier: float, rationale: str, approved: bool) -> None:
    query = """
    MATCH (n:SellerNode {node_id: $node_id})
    MATCH (p:Product {product_id: $product_id})
    MERGE (s:PastSignal {signal_id: $signal_id})
    SET s.multiplier = $multiplier, s.rationale = $rationale,
        s.approved = $approved, s.created_at = datetime()
    MERGE (n)-[:HAS_SIGNAL]->(s)
    WITH s, p
    MERGE (s)-[:ABOUT]->(p)
    """
    await _run(driver, query, {"signal_id": signal_id, "node_id": node_id, "product_id": product_id, "multiplier": multiplier, "rationale": rationale, "approved": approved})


async def upsert_seasonal_pattern(driver: AsyncDriver, pattern_id: str, node_id: str, product_id: str, cycle_type: str, cycle_value: float, month: int) -> None:
    query = """
    MATCH (n:SellerNode {node_id: $node_id})
    MATCH (p:Product {product_id: $product_id})
    MERGE (sp:SeasonalPattern {pattern_id: $pattern_id})
    SET sp.cycle_type = $cycle_type, sp.cycle_value = $cycle_value,
        sp.month = $month
    MERGE (n)-[:HAS_PATTERN]->(sp)
    WITH sp, p
    MERGE (sp)-[:FOR_PRODUCT]->(p)
    """
    await _run(driver, query, {"pattern_id": pattern_id, "node_id": node_id, "product_id": product_id, "cycle_type": cycle_type, "cycle_value": cycle_value, "month": month})


async def batch_upsert_affinities(driver: AsyncDriver, records: list[dict[str, Any]]) -> None:
    query = """
    UNWIND $batch AS row
    MATCH (n:SellerNode {node_id: row.node_id})
    MATCH (p:Product {product_id: row.product_id})
    MERGE (n)-[r:AFFINITY]->(p)
    SET r.score = row.score, r.score_date = row.score_date
    """
    await _run(driver, query, {"batch": records})


async def batch_upsert_neighbors(driver: AsyncDriver, records: list[dict[str, Any]]) -> None:
    query = """
    UNWIND $batch AS row
    MATCH (a:SellerNode {node_id: row.from_node_id})
    MATCH (b:SellerNode {node_id: row.to_node_id})
    MERGE (a)-[r:NEIGHBOR]->(b)
    SET r.distance_km = row.distance_km, r.edge_type = row.edge_type
    """
    await _run(driver, query, {"batch": records})
