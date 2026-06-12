"""v3 Neo4j write operations for the EKG — District, Upazila, LocalReseller,
Product, HistoricalEvent, ActiveEvent nodes with all edge types.

Edge types matching IMPLEMENTATION_GUIDE.md §3.2:
WITHIN_DISTRICT, SAME_CLUSTER, LOCATED_IN, STOCKED_AT, CO_DEMANDED,
AFFECTS_UPAZILA, SIMILAR_TO, HAD_EVENT
"""

import json
from datetime import UTC, datetime
from typing import Any

from neo4j import AsyncDriver


async def _run(driver: AsyncDriver, query: str, params: dict[str, Any] | None = None) -> None:
    async with driver.session() as session:
        result = await session.run(query, params or {})
        await result.consume()


# ── Node creation ───────────────────────────────────────────────────

UPSERT_DISTRICT = """
MERGE (d:District {id: $id})
SET d.name = $name, d.demand_index = coalesce($demand_index, 0.0),
    d.urban_score = coalesce($urban_score, 0.0),
    d.population = coalesce($population, 0),
    d.median_income = coalesce($median_income, 0.0),
    d.connectivity_score = coalesce($connectivity_score, 0.0)
"""

UPSERT_UPAZILA = """
MERGE (u:Upazila {id: $id})
SET u.name = $name, u.district_id = $district_id,
    u.demand_index = coalesce($demand_index, 0.0),
    u.urban_score = coalesce($urban_score, 0.0),
    u.population = coalesce($population, 0),
    u.median_income = coalesce($median_income, 0.0),
    u.connectivity_score = coalesce($connectivity_score, 0.0),
    u.local_reseller_count = coalesce($local_reseller_count, 0),
    u.seasonality_cluster = coalesce($seasonality_cluster, 0)
"""

UPSERT_RESELLER = """
MERGE (r:LocalReseller {id: $id})
SET r.name = $name, r.district_id = $district_id,
    r.upazila_id = $upazila_id,
    r.signal_bias = coalesce($signal_bias, 0.0),
    r.is_active = coalesce($is_active, true)
"""

UPSERT_PRODUCT = """
MERGE (p:Product {id: $id})
SET p.name = $name, p.category = $category,
    p.base_price = coalesce($base_price, 0.0)
"""

UPSERT_HISTORICAL_EVENT = """
MERGE (he:HistoricalEvent {id: $id})
SET he.event_type = $event_type, he.subtype = $subtype,
    he.name = $name, he.start_date = $start_date,
    he.end_date = $end_date, he.scope = $scope,
    he.effects = coalesce($effects, 0.0),
    he.lead_lag_profile = coalesce($lead_lag_profile, 'even'),
    he.effect_variance = coalesce($effect_variance, 0.0),
    he.tier_modifiers = coalesce($tier_modifiers, '{}'),
    he.n_upazilas_observed = coalesce($n_upazilas_observed, 0),
    he.data_quality = coalesce($data_quality, 'low'),
    he.last_updated = datetime()
"""

UPSERT_ACTIVE_EVENT = """
MERGE (ae:ActiveEvent {id: $id})
SET ae.event_type = $event_type, ae.subtype = $subtype,
    ae.name = $name, ae.start_date = $start_date,
    ae.end_date = $end_date, ae.scope = $scope,
    ae.source = $source,
    ae.confidence = coalesce($confidence, 0.5),
    ae.impact_possibility = coalesce($impact_possibility, 0.0),
    ae.severity = coalesce($severity, 0.5),
    ae.severity_trend = coalesce($severity_trend, 'stable'),
    ae.last_updated = datetime()
"""


# ── SKG edge creation ───────────────────────────────────────────────

UPSERT_WITHIN_DISTRICT = """
MATCH (u1:Upazila {id: $u1_id})
MATCH (u2:Upazila {id: $u2_id})
MERGE (u1)-[e:WITHIN_DISTRICT]-(u2)
SET e.demand_corr = coalesce($demand_corr, 0.0),
    e.spillover_coeff = coalesce($spillover_coeff, 0.0)
"""

UPSERT_SAME_CLUSTER = """
MATCH (u1:Upazila {id: $u1_id})
MATCH (u2:Upazila {id: $u2_id})
MERGE (u1)-[:SAME_CLUSTER]-(u2)
"""

UPSERT_LOCATED_IN = """
MATCH (r:LocalReseller {id: $reseller_id})
MATCH (u:Upazila {id: $upazila_id})
MERGE (r)-[:LOCATED_IN]->(u)
"""

UPSERT_STOCKED_AT = """
MATCH (p:Product {id: $product_id})
MATCH (u:Upazila {id: $upazila_id})
MERGE (p)-[s:STOCKED_AT]->(u)
SET s.base_velocity = coalesce($base_velocity, 0.0),
    s.obs_count = coalesce($obs_count, 0),
    s.last_updated = datetime()
"""

UPSERT_CO_DEMANDED = """
MATCH (p1:Product {id: $p1_id})
MATCH (p2:Product {id: $p2_id})
MERGE (p1)-[c:CO_DEMANDED]-(p2)
SET c.co_demand_corr = coalesce($co_demand_corr, 0.0),
    c.last_updated = datetime()
"""


# ── EKG edge creation ───────────────────────────────────────────────

UPSERT_AFFECTS_UPAZILA = """
MATCH (ae:ActiveEvent {id: $event_id})
MATCH (u:Upazila {id: $upazila_id})
MERGE (ae)-[:AFFECTS_UPAZILA]->(u)
"""

UPSERT_SIMILAR_TO = """
MATCH (ae:ActiveEvent {id: $event_id})
MATCH (he:HistoricalEvent {id: $history_id})
MERGE (ae)-[:SIMILAR_TO {similarity_score: $similarity_score,
                         basis: $basis}]->(he)
"""

UPSERT_HAD_EVENT = """
MATCH (u:Upazila {id: $upazila_id})
MATCH (he:HistoricalEvent {id: $history_id})
MERGE (u)-[:HAD_EVENT {severity: $severity}]->(he)
"""


# ── High-level write functions ──────────────────────────────────────

async def upsert_district(
    driver: AsyncDriver,
    id: str,
    name: str = "",
    demand_index: float = 0.0,
    urban_score: float = 0.0,
    population: int = 0,
    median_income: float = 0.0,
    connectivity_score: float = 0.0,
) -> None:
    await _run(driver, UPSERT_DISTRICT, {
        "id": id, "name": name, "demand_index": demand_index,
        "urban_score": urban_score, "population": population,
        "median_income": median_income, "connectivity_score": connectivity_score,
    })


async def upsert_upazila(
    driver: AsyncDriver,
    id: str,
    name: str = "",
    district_id: str = "",
    demand_index: float = 0.0,
    urban_score: float = 0.0,
    population: int = 0,
    median_income: float = 0.0,
    connectivity_score: float = 0.0,
    local_reseller_count: int = 0,
    seasonality_cluster: int = 0,
) -> None:
    await _run(driver, UPSERT_UPAZILA, {
        "id": id, "name": name, "district_id": district_id,
        "demand_index": demand_index, "urban_score": urban_score,
        "population": population, "median_income": median_income,
        "connectivity_score": connectivity_score,
        "local_reseller_count": local_reseller_count,
        "seasonality_cluster": seasonality_cluster,
    })


async def upsert_reseller(driver: AsyncDriver, id: str, name: str = "", district_id: str = "", upazila_id: str = "", signal_bias: float = 0.0, is_active: bool = True) -> None:
    await _run(driver, UPSERT_RESELLER, {
        "id": id, "name": name, "district_id": district_id,
        "upazila_id": upazila_id, "signal_bias": signal_bias,
        "is_active": is_active,
    })
    if upazila_id:
        await _run(driver, UPSERT_LOCATED_IN, {
            "reseller_id": id, "upazila_id": upazila_id,
        })


async def upsert_product(driver: AsyncDriver, id: str, name: str = "", category: str = "", base_price: float = 0.0) -> None:
    await _run(driver, UPSERT_PRODUCT, {
        "id": id, "name": name, "category": category, "base_price": base_price,
    })


async def upsert_stocked_at(
    driver: AsyncDriver, product_id: str, upazila_id: str,
    base_velocity: float = 0.0, obs_count: int = 0,
) -> None:
    await _run(driver, UPSERT_STOCKED_AT, {
        "product_id": product_id, "upazila_id": upazila_id,
        "base_velocity": base_velocity, "obs_count": obs_count,
    })


async def upsert_co_demanded(
    driver: AsyncDriver, p1_id: str, p2_id: str,
    co_demand_corr: float = 0.0,
) -> None:
    await _run(driver, UPSERT_CO_DEMANDED, {
        "p1_id": p1_id, "p2_id": p2_id, "co_demand_corr": co_demand_corr,
    })


async def upsert_within_district(
    driver: AsyncDriver, u1_id: str, u2_id: str,
    demand_corr: float = 0.0, spillover_coeff: float = 0.0,
) -> None:
    await _run(driver, UPSERT_WITHIN_DISTRICT, {
        "u1_id": u1_id, "u2_id": u2_id,
        "demand_corr": demand_corr, "spillover_coeff": spillover_coeff,
    })


async def upsert_located_in(driver: AsyncDriver, reseller_id: str, upazila_id: str) -> None:
    await _run(driver, UPSERT_LOCATED_IN, {"reseller_id": reseller_id, "upazila_id": upazila_id})


async def upsert_same_cluster(driver: AsyncDriver, u1_id: str, u2_id: str) -> None:
    await _run(driver, UPSERT_SAME_CLUSTER, {"u1_id": u1_id, "u2_id": u2_id})


async def upsert_historical_event(
    driver: AsyncDriver,
    id: str,
    event_type: str = "",
    subtype: str = "",
    name: str = "",
    start_date: str = "",
    end_date: str = "",
    scope: str = "local",
    effects: float = 0.0,
    lead_lag_profile: str = "even",
    effect_variance: float = 0.0,
    tier_modifiers: dict | None = None,
    n_upazilas_observed: int = 0,
    data_quality: str = "low",
) -> None:
    await _run(driver, UPSERT_HISTORICAL_EVENT, {
        "id": id, "event_type": event_type, "subtype": subtype,
        "name": name, "start_date": start_date, "end_date": end_date,
        "scope": scope, "effects": effects,
        "lead_lag_profile": lead_lag_profile,
        "effect_variance": effect_variance,
        "tier_modifiers": json.dumps(tier_modifiers) if tier_modifiers else None,
        "n_upazilas_observed": n_upazilas_observed,
        "data_quality": data_quality,
    })


async def upsert_active_event(
    driver: AsyncDriver,
    id: str,
    event_type: str = "",
    subtype: str = "",
    name: str = "",
    start_date: str = "",
    end_date: str = "",
    scope: str = "local",
    source: str = "central_agent",
    confidence: float = 0.5,
    impact_possibility: float = 0.0,
    severity: float = 0.5,
    severity_trend: str = "stable",
    affected_upazila_ids: list[str] | None = None,
    similar_to_history_id: str | None = None,
    similarity_score: float = 0.0,
    similarity_basis: str = "same_subtype",
) -> None:
    await _run(driver, UPSERT_ACTIVE_EVENT, {
        "id": id, "event_type": event_type, "subtype": subtype,
        "name": name, "start_date": start_date, "end_date": end_date,
        "scope": scope, "source": source, "confidence": confidence,
        "impact_possibility": impact_possibility,
        "severity": severity, "severity_trend": severity_trend,
    })
    if affected_upazila_ids:
        for uid in affected_upazila_ids:
            await _run(driver, UPSERT_AFFECTS_UPAZILA, {
                "event_id": id, "upazila_id": uid,
            })
    if similar_to_history_id:
        await _run(driver, UPSERT_SIMILAR_TO, {
            "event_id": id, "history_id": similar_to_history_id,
            "similarity_score": similarity_score, "basis": similarity_basis,
        })


async def upsert_had_event(
    driver: AsyncDriver,
    upazila_id: str,
    history_id: str,
    severity: float = 0.0,
) -> None:
    await _run(driver, UPSERT_HAD_EVENT, {
        "upazila_id": upazila_id, "history_id": history_id,
        "severity": severity,
    })


# ── Batch operations ────────────────────────────────────────────────

async def batch_upsert_stocked_at(
    driver: AsyncDriver, records: list[dict[str, Any]],
) -> None:
    query = """
    UNWIND $batch AS row
    MATCH (p:Product {id: row.product_id})
    MATCH (u:Upazila {id: row.upazila_id})
    MERGE (p)-[s:STOCKED_AT]->(u)
    SET s.base_velocity = coalesce(row.base_velocity, 0.0),
        s.obs_count = coalesce(row.obs_count, 0),
        s.last_updated = datetime()
    """
    await _run(driver, query, {"batch": records})


async def batch_upsert_within_district(
    driver: AsyncDriver, records: list[dict[str, Any]],
) -> None:
    query = """
    UNWIND $batch AS row
    MATCH (u1:Upazila {id: row.u1_id})
    MATCH (u2:Upazila {id: row.u2_id})
    MERGE (u1)-[e:WITHIN_DISTRICT]-(u2)
    SET e.demand_corr = coalesce(row.demand_corr, 0.0),
        e.spillover_coeff = coalesce(row.spillover_coeff, 0.0)
    """
    await _run(driver, query, {"batch": records})


async def deactivate_expired_events(driver: AsyncDriver) -> int:
    query = """
    MATCH (ae:ActiveEvent)
    WHERE ae.end_date < date()
    OPTIONAL MATCH (ae)-[r]-()
    DELETE r, ae
    RETURN count(ae) AS removed
    """
    async with driver.session() as session:
        result = await session.run(query)
        row = await result.single()
        return row["removed"] if row else 0
