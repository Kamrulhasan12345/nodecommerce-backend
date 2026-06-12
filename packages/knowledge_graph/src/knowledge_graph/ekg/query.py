"""v3 Cypher queries for the Event Knowledge Graph (EKG).

Sub-queries A/B/C/D match §3.3 of IMPLEMENTATION_GUIDE.md.
GraphRagCache queries return aggregate values for the feature store.
"""

from datetime import datetime
from typing import Any

from neo4j import AsyncDriver


async def _run(driver: AsyncDriver, query: str, params: dict[str, Any] | None = None) -> list[dict]:
    async with driver.session() as session:
        result = await session.run(query, params or {})
        return [dict(r) async for r in result]


# ── Sub-query A: WITHIN_DISTRICT neighbors ──────────────────────────

NEIGHBOR_UPZILAS = """
MATCH (u:Upazila {id: $upazila_id})-[e:WITHIN_DISTRICT]-(nbr:Upazila)
WHERE e.demand_corr >= 0.3
OPTIONAL MATCH (p:Product {id: $product_id})-[se:STOCKED_AT]->(nbr)
RETURN nbr.id AS upazila_id, nbr.demand_index AS demand_index,
       e.demand_corr AS demand_corr, e.spillover_coeff AS spillover_coeff,
       se.base_velocity AS base_velocity, se.obs_count AS obs_count
ORDER BY e.demand_corr DESC LIMIT 6
"""


async def get_neighbor_upazilas(
    driver: AsyncDriver,
    upazila_id: str,
    product_id: str,
) -> list[dict]:
    return await _run(driver, NEIGHBOR_UPZILAS, {
        "upazila_id": upazila_id,
        "product_id": product_id,
    })


# ── Sub-query B: SAME_CLUSTER peers ─────────────────────────────────

CLUSTER_PEERS = """
MATCH (u:Upazila {id: $upazila_id})-[:SAME_CLUSTER]-(peer:Upazila)
MATCH (p:Product {id: $product_id})-[pe:STOCKED_AT]->(peer)
WHERE pe.obs_count >= 10
RETURN peer.id AS upazila_id, peer.demand_index AS demand_index,
       pe.base_velocity AS base_velocity, pe.obs_count AS obs_count
ORDER BY pe.obs_count DESC LIMIT 5
"""


async def get_cluster_peers(
    driver: AsyncDriver,
    upazila_id: str,
    product_id: str,
) -> list[dict]:
    return await _run(driver, CLUSTER_PEERS, {
        "upazila_id": upazila_id,
        "product_id": product_id,
    })


# ── Sub-query C: Active events with historical references ───────────

ACTIVE_EVENTS_WITH_HISTORY = """
MATCH (ae:ActiveEvent)-[:AFFECTS_UPAZILA]->(u:Upazila {id: $upazila_id})
WHERE ae.start_date <= date($period) + duration({weeks: 4})
  AND ae.end_date   >= date($period) - duration({weeks: 2})
OPTIONAL MATCH (ae)-[:SIMILAR_TO]->(he:HistoricalEvent)
RETURN ae.id AS event_id, ae.event_type AS event_type, ae.subtype AS subtype,
       ae.start_date AS start_date, ae.end_date AS end_date,
       ae.impact_possibility AS impact_possibility, ae.confidence AS confidence,
       he.id AS history_id, he.effects AS effects,
       he.lead_lag_profile AS lead_lag_profile,
       he.effect_variance AS effect_variance,
       he.tier_modifiers AS tier_modifiers, he.data_quality AS data_quality
ORDER BY ae.start_date ASC
"""


async def get_active_events_with_history(
    driver: AsyncDriver,
    upazila_id: str,
    period: str,
) -> list[dict]:
    return await _run(driver, ACTIVE_EVENTS_WITH_HISTORY, {
        "upazila_id": upazila_id,
        "period": period,
    })


# ── Sub-query D: CO_DEMANDED products ───────────────────────────────

CO_DEMANDED_PRODUCTS = """
MATCH (p:Product {id: $product_id})-[c:CO_DEMANDED]-(rel:Product)
WHERE c.co_demand_corr >= 0.4
MATCH (rel)-[rs:STOCKED_AT]->(u:Upazila {id: $upazila_id})
RETURN rel.id AS product_id, rel.name AS name, rel.category AS category,
       c.co_demand_corr AS co_demand_corr, rs.base_velocity AS base_velocity
ORDER BY c.co_demand_corr DESC LIMIT 4
"""


async def get_co_demanded_products(
    driver: AsyncDriver,
    upazila_id: str,
    product_id: str,
) -> list[dict]:
    return await _run(driver, CO_DEMANDED_PRODUCTS, {
        "upazila_id": upazila_id,
        "product_id": product_id,
    })


# ── GraphRagCache aggregate queries ─────────────────────────────────

NEIGHBOR_DI_MEAN = """
MATCH (u:Upazila {id: $upazila_id})-[e:WITHIN_DISTRICT]-(nbr:Upazila)
WHERE e.demand_corr >= 0.3
RETURN coalesce(avg(nbr.demand_index), 0.0) AS mean_di
"""

NEIGHBOR_DEMAND_CORR_MEAN = """
MATCH (u:Upazila {id: $upazila_id})-[e:WITHIN_DISTRICT]-(nbr:Upazila)
WHERE e.demand_corr >= 0.3
RETURN coalesce(avg(e.demand_corr), 0.0) AS mean_corr
"""

TOP_CO_DEMAND_CORR = """
MATCH (p:Product {id: $product_id})-[c:CO_DEMANDED]-(rel:Product)
WITH c.co_demand_corr AS corr
ORDER BY corr DESC LIMIT 1
RETURN coalesce(corr, 0.0) AS top_corr
"""


async def get_neighbor_di_mean(
    driver: AsyncDriver,
    upazila_id: str,
) -> float:
    rows = await _run(driver, NEIGHBOR_DI_MEAN, {"upazila_id": upazila_id})
    return rows[0]["mean_di"] if rows else 0.0


async def get_neighbor_demand_corr_mean(
    driver: AsyncDriver,
    upazila_id: str,
) -> float:
    rows = await _run(driver, NEIGHBOR_DEMAND_CORR_MEAN, {"upazila_id": upazila_id})
    return rows[0]["mean_corr"] if rows else 0.0


async def get_top_co_demand_corr(
    driver: AsyncDriver,
    product_id: str,
) -> float:
    rows = await _run(driver, TOP_CO_DEMAND_CORR, {"product_id": product_id})
    return rows[0]["top_corr"] if rows else 0.0


# ── Event history stats for central agent bounds ────────────────────

EVENT_HISTORY_STATS = """
MATCH (h:HistoricalEvent {event_type: $event_type})
RETURN avg(h.effects) AS effect_mean, stdev(h.effects) AS effect_std,
       count(h) AS n_obs
"""


async def get_event_history_stats(
    driver: AsyncDriver,
    event_type: str,
) -> dict:
    rows = await _run(driver, EVENT_HISTORY_STATS, {"event_type": event_type})
    return rows[0] if rows else {"effect_mean": 0.0, "effect_std": 0.0, "n_obs": 0}


# ── Utility queries ─────────────────────────────────────────────────

ALL_ACTIVE_EVENTS = """
MATCH (ae:ActiveEvent)
WHERE ae.start_date <= datetime() AND ae.end_date >= datetime()
RETURN ae.id AS event_id, ae.event_type AS event_type, ae.subtype AS subtype,
       ae.severity AS severity, ae.confidence AS confidence,
       ae.impact_possibility AS impact_possibility
ORDER BY ae.confidence DESC, ae.severity DESC
"""

AFFECTED_UPAZILAS = """
MATCH (ae:ActiveEvent {id: $event_id})-[:AFFECTS_UPAZILA]->(u:Upazila)
RETURN u.id AS upazila_id
"""

SPIKE_RELEVANT_EVENTS = """
MATCH (ae:ActiveEvent)-[:AFFECTS_UPAZILA]->(u:Upazila)
WHERE ae.start_date <= datetime() AND ae.end_date >= datetime()
  AND ae.impact_possibility >= $min_possibility
  AND ae.confidence >= $min_confidence
RETURN ae.id AS event_id, ae.event_type AS event_type, ae.subtype AS subtype,
       ae.impact_possibility AS impact_possibility,
       ae.confidence AS confidence,
       collect(DISTINCT u.id) AS affected_upazilas
ORDER BY ae.impact_possibility DESC
"""


async def get_all_active_events(driver: AsyncDriver) -> list[dict]:
    return await _run(driver, ALL_ACTIVE_EVENTS)


async def get_affected_upazilas(driver: AsyncDriver, event_id: str) -> list[dict]:
    return await _run(driver, AFFECTED_UPAZILAS, {"event_id": event_id})


async def get_spike_relevant_events(
    driver: AsyncDriver,
    min_possibility: float = 0.5,
    min_confidence: float = 0.4,
) -> list[dict]:
    return await _run(driver, SPIKE_RELEVANT_EVENTS, {
        "min_possibility": min_possibility,
        "min_confidence": min_confidence,
    })


# ── Legacy wrapper (used by local agent guardrails) ─────────────────

MACRO_COLLISION_CHECK = """
MATCH (ae:ActiveEvent)-[:AFFECTS_UPAZILA]->(u:Upazila {id: $upazila_id})
WHERE ae.start_date <= $signal_date AND ae.end_date >= $signal_date
RETURN ae.id AS event_node_id, ae.event_type AS event_type,
       ae.confidence AS confidence,
       ae.start_date AS valid_from, ae.end_date AS valid_to
ORDER BY ae.confidence DESC
"""


async def check_macro_collision(
    driver: AsyncDriver,
    upazila_id: str,
    product_id: str,
    signal_date: datetime,
) -> list[dict]:
    return await _run(driver, MACRO_COLLISION_CHECK, {
        "upazila_id": upazila_id,
        "signal_date": signal_date.isoformat(),
    })
