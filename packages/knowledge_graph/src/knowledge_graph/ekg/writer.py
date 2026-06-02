"""Neo4j write operations for the Event Knowledge Graph (EKG)."""

from datetime import UTC, datetime
from typing import Any

from neo4j import AsyncDriver


async def _run(driver: AsyncDriver, query: str, params: dict[str, Any] | None = None) -> None:
    async with driver.session() as session:
        result = await session.run(query, params or {})
        await result.consume()


async def upsert_event_node(driver: AsyncDriver, event_node_id: str, event_type: str, severity: float, confidence: float, valid_from: datetime, valid_to: datetime, extracted_at: datetime | None = None) -> None:
    query = """
    MERGE (e:EventNode {event_node_id: $event_node_id})
    SET e.event_type = $event_type, e.severity = $severity,
        e.confidence = $confidence, e.valid_from = $valid_from,
        e.valid_to = $valid_to, e.extracted_at = $extracted_at
    """
    await _run(driver, query, {
        "event_node_id": event_node_id,
        "event_type": event_type,
        "severity": severity,
        "confidence": confidence,
        "valid_from": valid_from.isoformat(),
        "valid_to": valid_to.isoformat(),
        "extracted_at": (extracted_at or datetime.now(UTC)).isoformat(),
    })


async def upsert_region_cluster(driver: AsyncDriver, cluster_id: str, district_id: str, upazila_id: str, node_id: str) -> None:
    query = """
    MERGE (r:RegionCluster {cluster_id: $cluster_id})
    SET r.district_id = $district_id, r.upazila_id = $upazila_id,
        r.node_id = $node_id
    """
    await _run(driver, query, {"cluster_id": cluster_id, "district_id": district_id, "upazila_id": upazila_id, "node_id": node_id})


async def upsert_impact_edge(driver: AsyncDriver, event_node_id: str, product_id: str, magnitude: float, valid_from: datetime, valid_to: datetime) -> None:
    query = """
    MATCH (e:EventNode {event_node_id: $event_node_id})
    MATCH (p:Product {product_id: $product_id})
    MERGE (e)-[r:IMPACTS]->(p)
    SET r.magnitude = $magnitude, r.valid_from = $valid_from,
        r.valid_to = $valid_to
    """
    await _run(driver, query, {
        "event_node_id": event_node_id,
        "product_id": product_id,
        "magnitude": magnitude,
        "valid_from": valid_from.isoformat(),
        "valid_to": valid_to.isoformat(),
    })


async def upsert_affects_edge(driver: AsyncDriver, event_node_id: str, cluster_id: str) -> None:
    query = """
    MATCH (e:EventNode {event_node_id: $event_node_id})
    MATCH (r:RegionCluster {cluster_id: $cluster_id})
    MERGE (e)-[:AFFECTS]->(r)
    """
    await _run(driver, query, {"event_node_id": event_node_id, "cluster_id": cluster_id})


async def upsert_impact_history(driver: AsyncDriver, history_id: str, event_node_id: str, product_id: str, observed_multiplier: float, p90_lift: float) -> None:
    query = """
    MATCH (e:EventNode {event_node_id: $event_node_id})
    MATCH (p:Product {product_id: $product_id})
    MERGE (h:ImpactHistory {history_id: $history_id})
    SET h.observed_multiplier = $observed_multiplier,
        h.p90_lift = $p90_lift, h.recorded_at = datetime()
    MERGE (e)-[:HAS_HISTORY]->(h)
    WITH h, p
    MERGE (h)-[:FOR_PRODUCT]->(p)
    """
    await _run(driver, query, {
        "history_id": history_id,
        "event_node_id": event_node_id,
        "product_id": product_id,
        "observed_multiplier": observed_multiplier,
        "p90_lift": p90_lift,
    })


async def batch_upsert_event_impacts(driver: AsyncDriver, records: list[dict[str, Any]]) -> None:
    query = """
    UNWIND $batch AS row
    MATCH (e:EventNode {event_node_id: row.event_node_id})
    MATCH (p:Product {product_id: row.product_id})
    MERGE (e)-[r:IMPACTS]->(p)
    SET r.magnitude = row.magnitude,
        r.valid_from = row.valid_from,
        r.valid_to = row.valid_to
    """
    await _run(driver, query, {"batch": records})


async def deactivate_expired_events(driver: AsyncDriver) -> int:
    query = """
    MATCH (e:EventNode)
    WHERE e.valid_to < datetime()
    OPTIONAL MATCH (e)-[r]-()
    DELETE r, e
    RETURN count(e) AS removed
    """
    async with driver.session() as session:
        result = await session.run(query)
        row = await result.single()
        return row["removed"] if row else 0
