"""v3 SKG writer — wraps ekg/writer functions for backward compatibility.

Node labels: District, Upazila, LocalReseller, Product
Edge types: WITHIN_DISTRICT, SAME_CLUSTER, LOCATED_IN, STOCKED_AT, CO_DEMANDED
"""

from datetime import datetime

from knowledge_graph.ekg.writer import (
    _run,
    upsert_co_demanded,
    upsert_district as _upsert_district,
    upsert_located_in as _upsert_located_in,
    upsert_product as _upsert_product,
    upsert_reseller as _upsert_reseller,
    upsert_stocked_at as _upsert_stocked_at,
    upsert_upazila as _upsert_upazila,
    upsert_within_district as _upsert_within_district,
)

_NODE_LABEL_BY_TIER: dict[str, str] = {
    "district": "District",
    "upazila": "Upazila",
    "local": "LocalReseller",
    "seller": "LocalReseller",
}


async def upsert_neo4j_node(
    driver, node_id: str, name: str, tier: str,
    district_id: str | None = None, upazila_id: str | None = None,
) -> None:
    label = _NODE_LABEL_BY_TIER.get(tier, "Upazila")
    if label == "District":
        await _upsert_district(driver, id=node_id, name=name)
    elif label == "Upazila":
        await _upsert_upazila(driver, id=node_id, name=name, district_id=district_id or "")
    elif label == "LocalReseller":
        await _upsert_reseller(driver, id=node_id, name=name, district_id=district_id or "", upazila_id=upazila_id or "")


async def upsert_product(driver, product_id: str, name: str, category: str) -> None:
    await _upsert_product(driver, id=product_id, name=name, category=category)


async def upsert_affinity(
    driver, node_id: str, product_id: str,
    score: float, score_date: datetime | None = None,
) -> None:
    await _upsert_stocked_at(driver, product_id=product_id, upazila_id=node_id, base_velocity=score)


async def upsert_neighbor(
    driver, from_node_id: str, to_node_id: str,
    distance_km: float, edge_type: str = "upazila",
) -> None:
    await _upsert_within_district(driver, u1_id=from_node_id, u2_id=to_node_id)


async def upsert_contains_edge(driver, upazila_node_id: str, local_node_id: str) -> None:
    await _upsert_located_in(driver, reseller_id=local_node_id, upazila_id=upazila_node_id)


HAS_INTENT_CYPHER = """
MATCH (l:LocalReseller {id: $node_id})
MERGE (i:Intent {intent_id: $intent_id})
SET i.qty = $qty, i.valid_from = $valid_from,
    i.valid_to = $valid_to, i.status = $status
MERGE (l)-[:HAS_INTENT]->(i)
"""

FOR_PRODUCT_CYPHER = """
WITH i
MATCH (p:Product {id: $product_id})
MERGE (i)-[:FOR_PRODUCT]->(p)
"""


async def upsert_intent(
    driver, intent_id: str, node_id: str,
    qty: float, valid_from: datetime, valid_to: datetime,
    status: str, product_id: str | None = None,
) -> None:
    query = HAS_INTENT_CYPHER
    if product_id:
        query += FOR_PRODUCT_CYPHER
    await _run(driver, query, {
        "intent_id": intent_id, "node_id": node_id, "qty": qty,
        "valid_from": valid_from.isoformat(), "valid_to": valid_to.isoformat(),
        "status": status, "product_id": product_id,
    })


HAS_SIGNAL_CYPHER = """
MATCH (l:LocalReseller {id: $node_id})
MATCH (p:Product {id: $product_id})
MERGE (s:PastSignal {signal_id: $signal_id})
SET s.requested_qty = $requested_qty, s.surplus_qty = $surplus_qty,
    s.rationale = $rationale, s.approved = $approved,
    s.created_at = datetime()
MERGE (l)-[:HAS_SIGNAL]->(s)
WITH s, p
MERGE (s)-[:ABOUT]->(p)
"""


async def upsert_past_signal(
    driver, signal_id: str, node_id: str,
    product_id: str, requested_qty: float, rationale: str, approved: bool,
    surplus_qty: float = 0.0,
) -> None:
    await _run(driver, HAS_SIGNAL_CYPHER, {
        "signal_id": signal_id, "node_id": node_id, "product_id": product_id,
        "requested_qty": requested_qty, "surplus_qty": surplus_qty,
        "rationale": rationale, "approved": approved,
    })


async def batch_upsert_affinities(driver, records: list[dict]) -> None:
    pass


async def batch_upsert_neighbors(driver, records: list[dict]) -> None:
    pass
