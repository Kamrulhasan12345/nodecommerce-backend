"""Cypher queries for the Event Knowledge Graph (EKG)."""

from datetime import datetime

from neo4j import AsyncDriver

MACRO_COLLISION_CHECK = """
MATCH (e:EventNode)-[:AFFECTS]->(r:RegionCluster {district_id: $district_id})
WHERE e.valid_from <= $signal_date AND e.valid_to >= $signal_date
  AND EXISTS((e)-[:IMPACTS]->(:Product {product_id: $product_id}))
RETURN e.event_node_id AS event_node_id, e.event_type AS event_type,
       e.severity AS severity, e.confidence AS confidence,
       e.valid_from AS valid_from, e.valid_to AS valid_to
ORDER BY e.confidence DESC
"""

ACTIVE_EVENTS_FOR_REGION = """
MATCH (e:EventNode)-[:AFFECTS]->(r:RegionCluster {district_id: $district_id})
WHERE e.valid_from <= datetime() AND e.valid_to >= datetime()
RETURN e.event_node_id AS event_node_id, e.event_type AS event_type,
       e.severity AS severity, e.confidence AS confidence,
       e.extracted_at AS extracted_at
ORDER BY e.severity DESC
"""

EVENT_IMPACTS = """
MATCH (e:EventNode {event_node_id: $event_node_id})-[imp:IMPACTS]->(p:Product)
RETURN p.product_id AS product_id, imp.magnitude AS magnitude,
       imp.valid_from AS valid_from, imp.valid_to AS valid_to
"""

EVENT_AFFECTED_REGIONS = """
MATCH (e:EventNode {event_node_id: $event_node_id})-[:AFFECTS]->(r:RegionCluster)
RETURN r.cluster_id AS cluster_id, r.district_id AS district_id,
       r.upazila_id AS upazila_id
"""

HISTORICAL_IMPACT = """
MATCH (e:EventNode {event_type: $event_type})-[:HAS_HISTORY]->(h:ImpactHistory)
WHERE h.recorded_at >= $since
RETURN h.observed_multiplier AS observed_multiplier,
       h.p90_lift AS p90_lift, h.recorded_at AS recorded_at
ORDER BY h.recorded_at DESC
LIMIT $limit
"""

ALL_ACTIVE_EVENTS = """
MATCH (e:EventNode)
WHERE e.valid_from <= datetime() AND e.valid_to >= datetime()
RETURN e.event_node_id AS event_node_id, e.event_type AS event_type,
       e.severity AS severity, e.confidence AS confidence
ORDER BY e.confidence DESC, e.severity DESC
"""

EVENTS_BY_PRODUCT = """
MATCH (e:EventNode)-[imp:IMPACTS]->(p:Product {product_id: $product_id})
WHERE e.valid_from <= datetime() AND e.valid_to >= datetime()
RETURN e.event_node_id AS event_node_id, e.event_type AS event_type,
       e.severity AS severity, e.confidence AS confidence,
       imp.magnitude AS magnitude
ORDER BY e.confidence DESC
"""

SPIKE_DETECTION_EVENTS = """
MATCH (e:EventNode)-[:AFFECTS]->(r:RegionCluster)
WHERE e.valid_from <= datetime() AND e.valid_to >= datetime()
  AND e.severity >= $min_severity
  AND e.confidence >= $min_confidence
RETURN e.event_node_id AS event_node_id, e.event_type AS event_type,
       e.severity AS severity, e.confidence AS confidence,
       collect(DISTINCT r.district_id) AS affected_districts
"""


async def run_query(driver: AsyncDriver, query: str, params: dict | None = None) -> list[dict]:
    async with driver.session() as session:
        result = await session.run(query, params or {})
        return [dict(r) async for r in result]


async def check_macro_collision(driver: AsyncDriver, district_id: str, product_id: str, signal_date: datetime) -> list[dict]:
    return await run_query(driver, MACRO_COLLISION_CHECK, {
        "district_id": district_id,
        "product_id": product_id,
        "signal_date": signal_date.isoformat(),
    })


async def get_active_events_for_region(driver: AsyncDriver, district_id: str) -> list[dict]:
    return await run_query(driver, ACTIVE_EVENTS_FOR_REGION, {"district_id": district_id})


async def get_event_impacts(driver: AsyncDriver, event_node_id: str) -> list[dict]:
    return await run_query(driver, EVENT_IMPACTS, {"event_node_id": event_node_id})


async def get_event_affected_regions(driver: AsyncDriver, event_node_id: str) -> list[dict]:
    return await run_query(driver, EVENT_AFFECTED_REGIONS, {"event_node_id": event_node_id})


async def get_historical_impact(driver: AsyncDriver, event_type: str, since: datetime, limit: int = 20) -> list[dict]:
    return await run_query(driver, HISTORICAL_IMPACT, {
        "event_type": event_type,
        "since": since.isoformat(),
        "limit": limit,
    })


async def get_all_active_events(driver: AsyncDriver) -> list[dict]:
    return await run_query(driver, ALL_ACTIVE_EVENTS)


async def get_events_by_product(driver: AsyncDriver, product_id: str) -> list[dict]:
    return await run_query(driver, EVENTS_BY_PRODUCT, {"product_id": product_id})


async def get_spike_relevant_events(driver: AsyncDriver, min_severity: float = 0.5, min_confidence: float = 0.4) -> list[dict]:
    return await run_query(driver, SPIKE_DETECTION_EVENTS, {
        "min_severity": min_severity,
        "min_confidence": min_confidence,
    })
