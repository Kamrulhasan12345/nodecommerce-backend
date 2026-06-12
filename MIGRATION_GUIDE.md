# Migration Guide: v2 → v3 Architecture

> **Target:** 3-Tier Reseller Network with agent/event features as LightGBM inputs
> **No post-hoc overrides. No blend formula. LightGBM is sole forecast authority.**

---

## Table of Contents

1. [What Changes](#1-what-changes)
2. [Migration Phases Overview](#2-migration-phases-overview)
3. [Phase 1 — Terminology & Conceptual Renames](#3-phase-1--terminology--conceptual-renames)
4. [Phase 2 — PostgreSQL Schema Migration](#4-phase-2--postgresql-schema-migration)
5. [Phase 3 — Neo4j Schema Migration](#5-phase-3--neo4j-schema-migration)
6. [Phase 4 — Agent Module Rewrite](#6-phase-4--agent-module-rewrite)
7. [Phase 5 — Forecasting Module Rewrite](#7-phase-5--forecasting-module-rewrite)
8. [Phase 6 — Feature Store Rewrite](#8-phase-6--feature-store-rewrite)
9. [Phase 7 — Pipeline Jobs Rewrite](#9-phase-7--pipeline-jobs-rewrite)
10. [Phase 8 — API Endpoints Rewrite](#10-phase-8--api-endpoints-rewrite)
11. [Phase 9 — Configuration & Environment Changes](#11-phase-9--configuration--environment-changes)
12. [Phase 10 — E2E Validation Suite](#12-phase-10--e2e-validation-suite)
13. [Rollback Plan](#13-rollback-plan)
14. [Deployment Order & Timeline](#14-deployment-order--timeline)

---

## 1. What Changes

### Conceptual changes

| v2 (current) | v3 (target) | Why |
|---|---|---|
| Agent produces `multiplier`, applied post-hoc to forecast | Agent produces structured **signals**, applied as post-model trust-weighted **adjustment** (`Δ_agent`) | Post-hoc adjustment prevents model from learning when agent is wrong; LightGBM stays clean |
| GraphRAG `lift_pct` blended into forecast | GraphRAG feeds **cold-start imputation** + neighborhood features only | LLM should not adjust forecasts; it should generate features |
| Events collapsed into `graphrag_lift` scalar | Events are **typed & decoupled** (holiday, weather, supply, etc.) as separate feature groups | Different event types have different magnitude profiles and lead/lag patterns |
| `blended_qty = cv_adj × (1 + agent + graphrag)` | `F_P50 = LightGBM.predict(X)` — no blend formula | Feature as input, not override |
| Agent trust hardcoded as Bayesian EMA | Agent accuracy tracked as **`trust_score` EMA**, controlling post-model adjustment | Model learns credibility from data, not from a hardcoded formula |
| Feature store stores features as JSON blob | Feature store stores **94 typed columns** (no agent group) | Direct LightGBM input, no JSON parsing, queryable, indexable |
| `demand_forecasts` stores blend components | `demand_forecasts` stores **SHAP decomposition** as deltas | Decomposition comes from the model itself, not from a separate calculation |

### Schema changes

**Tables dropped:**
- `graphrag_cache` — replaced by Neo4j-only EventHistory + Redis cache
- `qstar_params` — replaced by product-level `cv_error` in `products` table
- `agent_trust` — replaced by `trust_score` EMA (post-model adjustment)
- `agent_signals` — replaced by `local_signals` with typed feature columns

**Tables altered:**
- `demand_forecasts` — P50/P75/P90 + SHAP deltas instead of blend components
- `feature_store` — JSON blob → 94 typed columns (no agent group)
- `products` — add `cv_error` column
- `transactions` — add `is_censored`, `censoring_point` columns
- `inventory_state` — add `sales_rate` column
- `local_signals` — add JSON `features` column for agent signal metrics

**Tables created:**
- `feature_store` rewritten (dropped and recreated)
- `demand_forecasts` rewritten

### Neo4j changes

**New node labels:**
- `HistoricalEvent` — stores effect sizes from past events
- `ActiveEvent` — current/upcoming events
- `District` (separate from UpazilaNode, explicit label)

**New edge types:**
- `SIMILAR_TO` — ActiveEvent → HistoricalEvent
- `AFFECTS_UPAZILA` — ActiveEvent → Upazila
- `HAD_EVENT` — Upazila → HistoricalEvent
- `WITHIN_DISTRICT` — Upazila ↔ Upazila (intra-district)
- `SAME_CLUSTER` — Upazila ↔ Upazila (same seasonality group)

**Removed:**
- `CONTAINS` edge (UpazilaNode → LocalResellerNode) — replaced by `LOCATED_IN`
- EventNode, ImpactHistory nodes — replaced by HistoricalEvent/ActiveEvent
- Kg* SQLAlchemy models (already removed in v2 migration)

---

## 2. Migration Phases Overview

| Phase | What | Effort | Risk |
|---|---|---|---|
| 1 | Terminology renames + conceptual alignment | Low | Low |
| 2 | PostgreSQL schema changes | High | Critical |
| 3 | Neo4j schema migration | Medium | Medium |
| 4 | Agent module rewrite | High | High |
| 5 | Forecasting module rewrite | High | Critical |
| 6 | Feature store rewrite | High | Critical |
| 7 | Pipeline jobs rewrite | Medium | High |
| 8 | API endpoints rewrite | Medium | Medium |
| 9 | Configuration changes | Low | Low |
| 10 | E2E validation | Medium | Low |

---

## 3. Phase 1 — Terminology & Conceptual Renames

### 3.1 What to rename

| Current | New | Files affected |
|---|---|---|
| `blended_qty` | `F_P50` | All forecasting modules |
| `cv_adj_q` | (removed — no longer needed) | inference.py, trainer.py |
| `graphrag_lift` | (removed — events are features now) | inference.py, kg_writeback.py |
| `agent_adjustment` | re-added — trust-weighted Δ_agent (post-model) | inference.py |
| `agent_term` / `graphrag_term` | (removed) | inference.py |
| `multiplier` (agent) | `requested_qty` (feature input) | local/agent.py, local/kg_writeback.py |
| `agent_trust` table | `trust_score` EMA in `reseller_trust` table | trust.py, forecasting/trust_update.py |
| `qstar_params` table | `cv_error` column in `products` table | qstar.py → deleted |
| `EventNode` + `ImpactHistory` (Neo4j) | `HistoricalEvent` + `ActiveEvent` | ekg/ |

### 3.2 File renames

None required — all files stay in place. Only internal logic changes.

---

## 4. Phase 2 — PostgreSQL Schema Migration

### 4.1 Migration file: `v3_schema_overhaul.py`

#### Add new columns

```sql
-- ── transactions ──
ALTER TABLE transactions ADD COLUMN is_censored BOOLEAN DEFAULT false;
ALTER TABLE transactions ADD COLUMN censoring_point REAL;

-- ── inventory_state ──
ALTER TABLE inventory_state ADD COLUMN sales_rate REAL;

-- ── products ──
ALTER TABLE products ADD COLUMN cv_error REAL DEFAULT 0.25;

-- ── local_signals (layer4_agentic) ──
ALTER TABLE local_signals ADD COLUMN upazila_id TEXT REFERENCES nodes(node_id);
ALTER TABLE local_signals ADD COLUMN product_id TEXT REFERENCES products(product_id);
ALTER TABLE local_signals ADD COLUMN aggregation_date DATE;
ALTER TABLE local_signals ADD COLUMN features JSONB;           -- agent signal metrics
ALTER TABLE local_signals ADD COLUMN n_resellers INT;
ALTER TABLE local_signals ADD COLUMN period DATE;

CREATE INDEX idx_ls_period ON local_signals(period, upazila_id);
```

#### Recreate `feature_store` with typed columns

```sql
DROP TABLE feature_store CASCADE;

CREATE TABLE feature_store (
    upazila_id      TEXT NOT NULL,
    product_id      TEXT NOT NULL,
    period          DATE NOT NULL,

    -- Time series features (13 cols)
    f_ts_lag_1      REAL,
    f_ts_lag_2      REAL,
    f_ts_lag_4      REAL,
    f_ts_lag_8      REAL,
    f_ts_lag_12     REAL,
    f_ts_lag_52     REAL,
    f_ts_roll_mean_4  REAL,
    f_ts_roll_mean_12 REAL,
    f_ts_roll_std_4   REAL,
    f_ts_roll_std_12  REAL,
    f_ts_yoy_ratio    REAL,
    f_ts_trend_slope  REAL,
    f_ts_obs_count    INT,

    -- Upazila features (7 cols)
    f_upz_demand_index     REAL,
    f_upz_urban_score      REAL,
    f_upz_log_population   REAL,
    f_upz_log_income       REAL,
    f_upz_connectivity     REAL,
    f_upz_seasonality_ratio REAL,
    f_upz_cluster_id       INT,

    -- Product features (4 cols)
    f_prd_log_price         REAL,
    f_prd_price_change_pct  REAL,
    f_prd_is_perishable     INT,
    f_prd_shelf_life_days   INT,

    -- Graph features (4 cols)
    f_graph_mean_di_district_nbrs  REAL,
    f_graph_mean_demand_corr       REAL,
    f_graph_top_co_demand_corr     REAL,
    f_graph_co_demand_velocity     REAL,

    -- Holiday event features (4 subtypes × 6 = 24 cols)
    f_holiday_eid_adha_effect       REAL,
    f_holiday_eid_adha_lead_lag     REAL,
    f_holiday_eid_adha_weeks_to_start INT,
    f_holiday_eid_adha_weeks_since_end INT,
    f_holiday_eid_adha_uncertainty  REAL,
    f_holiday_eid_adha_impact_poss  REAL,
    f_holiday_eid_fitr_effect       REAL,
    f_holiday_eid_fitr_lead_lag     REAL,
    f_holiday_eid_fitr_weeks_to_start INT,
    f_holiday_eid_fitr_weeks_since_end INT,
    f_holiday_eid_fitr_uncertainty  REAL,
    f_holiday_eid_fitr_impact_poss  REAL,
    f_holiday_ramadan_effect        REAL,
    f_holiday_ramadan_lead_lag      REAL,
    f_holiday_ramadan_weeks_to_start INT,
    f_holiday_ramadan_weeks_since_end INT,
    f_holiday_ramadan_uncertainty   REAL,
    f_holiday_ramadan_impact_poss   REAL,
    f_holiday_pahela_effect         REAL,
    f_holiday_pahela_lead_lag       REAL,
    f_holiday_pahela_weeks_to_start INT,
    f_holiday_pahela_weeks_since_end INT,
    f_holiday_pahela_uncertainty    REAL,
    f_holiday_pahela_impact_poss    REAL,

    -- Weather event features (3 types × 6 = 18 cols)
    f_weather_cyclone_effect        REAL,
    f_weather_cyclone_lead_lag      REAL,
    f_weather_cyclone_weeks_to_start INT,
    f_weather_cyclone_weeks_since_end INT,
    f_weather_cyclone_impact_poss   REAL,
    f_weather_cyclone_uncertainty   REAL,
    f_weather_flood_effect          REAL,
    f_weather_flood_lead_lag        REAL,
    f_weather_flood_weeks_to_start  INT,
    f_weather_flood_weeks_since_end INT,
    f_weather_flood_impact_poss     REAL,
    f_weather_flood_uncertainty     REAL,
    f_weather_heat_effect           REAL,
    f_weather_heat_lead_lag         REAL,
    f_weather_heat_weeks_to_start   INT,
    f_weather_heat_weeks_since_end  INT,
    f_weather_heat_impact_poss      REAL,
    f_weather_heat_uncertainty      REAL,

    -- Supply disruption features (8 cols)
    f_supply_disruption_effect      REAL,
    f_supply_disruption_lead_lag    REAL,
    f_supply_disruption_weeks_since_start INT,
    f_supply_disruption_is_active   INT,
    f_supply_disruption_impact_poss REAL,
    f_supply_disruption_uncertainty REAL,
    f_supply_price_shock_effect     REAL,
    f_supply_price_shock_magnitude  REAL,

    -- Economic event features (5 cols)
    f_economic_inflation_rate       REAL,
    f_economic_subsidy_change_effect REAL,
    f_economic_subsidy_change_weeks_since INT,
    f_economic_trade_restriction_effect REAL,

    -- Social event features (4 cols)
    f_social_hartal_is_active       INT,
    f_social_hartal_days_duration   INT,
    f_social_hartal_effect          REAL,
    f_social_hartal_uncertainty     REAL,

    -- Agent features (17 cols)
    f_agent_participation_rate      REAL,
    f_agent_n_signals               INT,
    f_agent_requested_qty_total     REAL,
    f_agent_requested_qty_mean      REAL,
    f_agent_requested_qty_cv        REAL,
    f_agent_surplus_qty_total       REAL,
    f_agent_surplus_reporters       INT,
    f_agent_mean_days_of_cover      REAL,
    f_agent_fraction_below_3day     REAL,
    f_agent_fraction_stockout       REAL,
    f_agent_mean_confidence         REAL,
    f_agent_signal_reliability      REAL,
    f_agent_surge_ratio             REAL,
    f_agent_surge_coherence         REAL,
    f_agent_lag1_surge_ratio        REAL,
    f_agent_lag1_participation_rate REAL,
    f_agent_lag1_accuracy           REAL,

    -- Calendar features (5 cols)
    f_cal_week_of_year  INT,
    f_cal_month         INT,
    f_cal_quarter       INT,
    f_cal_is_monsoon    INT,
    f_cal_is_cyclone_season INT,

    computed_at     TIMESTAMPTZ DEFAULT NOW(),
    PRIMARY KEY (upazila_id, product_id, period)
);

CREATE INDEX idx_fs_period ON feature_store(period);
CREATE INDEX idx_fs_upazila ON feature_store(upazila_id, period);
```

#### Recreate `demand_forecasts`

```sql
DROP TABLE demand_forecasts CASCADE;

CREATE TABLE demand_forecasts (
    upazila_id      TEXT NOT NULL,
    product_id      TEXT NOT NULL,
    period          DATE NOT NULL,

    -- Quantile forecasts
    F_P50           REAL NOT NULL,
    F_P75           REAL NOT NULL,
    F_P90           REAL NOT NULL,
    F_allocation    REAL NOT NULL,      -- = F_P75 for q*=0.75
    IW              REAL,               -- interval width

    -- SHAP decomposition (6 components)
    delta_baseline  REAL,
    delta_ts        REAL,
    delta_upazila   REAL,
    delta_holiday   REAL,
    delta_event     REAL,
    agent_adjustment     REAL,
    delta_affinity  REAL,

    -- Context (for monitoring, not used in decomposition)
    agent_participation   REAL,
    agent_surge_ratio     REAL,
    agent_days_of_cover   REAL,
    obs_count       INT,
    is_cold_start   BOOLEAN DEFAULT false,
    active_events   JSONB,
    model_version   TEXT NOT NULL,
    generated_at    TIMESTAMPTZ DEFAULT NOW(),

    PRIMARY KEY (upazila_id, product_id, period)
);

CREATE INDEX idx_df_period ON demand_forecasts(period);
CREATE INDEX idx_df_upazila ON demand_forecasts(upazila_id, period);
```

#### Drop old tables

```sql
DROP TABLE IF EXISTS graphrag_cache CASCADE;
DROP TABLE IF EXISTS qstar_params CASCADE;
DROP TABLE IF EXISTS agent_trust CASCADE;
DROP TABLE IF EXISTS agent_signals CASCADE;
```

#### ORM model changes in `layer2_forecasting.py`

```diff
- class FeatureStore(Base): ...
+ # FeatureStore rewritten — now uses dataclass-style feature access
+ # Columns match the 94 typed columns in the DDL

- class DemandForecast(Base): ...
+ # DemandForecast rewritten — P50/P75/P90/F_allocation/IW + SHAP deltas
+ # Removed: base_qty, cv_adj_q, agent_adjustment, agent_trust_weight,
+ #          graphrag_lift, blended_qty, reconciled, model_id

- class GraphRagCache(Base): ...
+ # REMOVED — no longer needed; events are features now

- class QstarParams(Base): ...
+ # REMOVED — replaced by products.cv_error

- class AgentTrust(Base): ...
+ # REMOVED — replaced by trust_score EMA (post-model adjustment)

- class AgentSignal(Base): ...
+ # REMOVED — replaced by local_signals (layer4) with typed feature values
```

---

## 5. Phase 3 — Neo4j Schema Migration

### 5.1 Create new constraints

```cypher
// New node labels
CREATE CONSTRAINT historical_event_id FOR (n:HistoricalEvent) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT active_event_id FOR (n:ActiveEvent) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT district_id FOR (n:District) REQUIRE n.id IS UNIQUE;
```

### 5.2 Create new edges

```cypher
// WITHIN_DISTRICT: all upazilas in same district
MATCH (u1:UpazilaNode), (u2:UpazilaNode)
WHERE u1.district_id = u2.district_id AND u1.node_id < u2.node_id
MERGE (u1)-[:WITHIN_DISTRICT {
    demand_corr: 0.5,
    distance_km: 0.0
}]->(u2);

// SAME_CLUSTER: upazilas in same seasonality cluster
// (run after seasonality clustering is computed)
MATCH (u1:UpazilaNode), (u2:UpazilaNode)
WHERE u1.seasonality_cluster = u2.seasonality_cluster
  AND u1.seasonality_cluster IS NOT NULL
  AND u1.node_id < u2.node_id
MERGE (u1)-[:SAME_CLUSTER {}]->(u2);

// LOCATED_IN: LocalReseller → Upazila
MATCH (r:LocalResellerNode), (u:UpazilaNode)
WHERE r.upazila_id = u.node_id
MERGE (r)-[:LOCATED_IN]->(u);
```

### 5.3 Data migration: seed HistoricalEvent nodes

```python
def seed_historical_events(graph_db, actuals_db):
    """Seed initial HistoricalEvent nodes from BBS calendar + platform data.
    
    Run once during migration. Subsequent events are added by the feedback loop.
    """
    events = [
        HistoricalEvent(
            id="HEVT-EID-ADHA-2023",
            event_type="holiday", subtype="eid_ul_adha",
            start_date="2023-06-28", end_date="2023-07-02",
            effects={"staple_grain": 0.37, "fresh_meat": 1.39},
            lead_lag_profile={
                "staple_grain": {"+3": 0.12, "+2": 0.21, "+1": 0.35,
                                "0": 0.37, "-1": -0.08, "-2": -0.02}
            },
            effect_variance={"staple_grain": 0.04, "fresh_meat": 0.18},
            tier_modifiers={"urban": {"fresh_meat": 1.2},
                           "rural": {"staple_grain": 1.1}},
            n_upazilas_observed=487, data_quality=0.94,
        ),
        HistoricalEvent(
            id="HEVT-EID-FITR-2023",
            event_type="holiday", subtype="eid_ul_fitr",
            start_date="2023-04-21", end_date="2023-04-25",
            effects={"staple_grain": 0.29, "clothing": 0.51},
            lead_lag_profile={
                "clothing": {"+3": 0.25, "+2": 0.40, "+1": 0.55,
                           "0": 0.51, "-1": -0.30, "-2": -0.15}
            },
            effect_variance={"staple_grain": 0.03, "clothing": 0.12},
            tier_modifiers={"urban": {"clothing": 1.3},
                           "rural": {"staple_grain": 1.05}},
            n_upazilas_observed=490, data_quality=0.92,
        ),
        HistoricalEvent(
            id="HEVT-RAMADAN-2024",
            event_type="holiday", subtype="ramadan",
            start_date="2024-03-11", end_date="2024-04-09",
            effects={"staple_grain": 0.22, "cooking_oil": 0.18},
            lead_lag_profile={
                "staple_grain": {"+4": 0.05, "+3": 0.10, "+2": 0.15,
                                "+1": 0.20, "0": 0.22, "-1": -0.05}
            },
            effect_variance={"staple_grain": 0.02, "cooking_oil": 0.03},
            tier_modifiers={"urban": {"cooking_oil": 1.1}},
            n_upazilas_observed=485, data_quality=0.90,
        ),
        # Add more: Eid 2024, cyclones, floods, etc.
    ]
    
    for ev in events:
        graph_db.create_historical_event(ev)
    
    # Create HAD_EVENT edges for upazilas that experienced these events
    # (use actuals from historical period to set actual_effect)
    for ev in events:
        for upazila_id in actuals_db.get_upazilas_with_actuals(
                ev.start_date, ev.end_date):
            actual_effect = actuals_db.compute_log_ratio(
                upazila_id, ev.start_date, ev.end_date)
            deviation = actual_effect - ev.effects.get("staple_grain", 0)
            graph_db.create_had_event_edge(
                upazila_id, ev.id, actual_effect, deviation)
```

### 5.4 Remove old Neo4j data

```cypher
// Remove old event nodes (will be recreated as HistoricalEvent/ActiveEvent)
MATCH (n:EventNode) DETACH DELETE n;
MATCH (n:ImpactHistory) DETACH DELETE n;

// Remove old CONTAINS edges (replaced by LOCATED_IN)
MATCH ()-[r:CONTAINS]->() DELETE r;
```

---

## 6. Phase 4 — Agent Module Rewrite

### 6.1 Changes to `packages/agents/src/agents/local/agent.py`

The agent must stop producing a `multiplier` and instead produce structured features.

**Current behavior (v2):**
```python
# agent produces a multiplier that gets written to agent_signals
result = {
    "multiplier": 1.35,       # ← this gets applied as post-hoc adjustment
    "rationale": "..."        # ← this gets stored but not used by model
}
```

**New behavior (v3):**
```python
# agent produces structured features that get written to local_signals
result = {
    "requested_qty": 3200,        # aggregate of reseller requests
    "current_stock": 2.3,         # days of cover
    "surplus_qty": 0,             # surplus reported
    "confidence": "high",         # signal confidence
    "participation_count": 22,    # number of resellers who responded
    "surge_indicator": 1.47,      # ratio vs historical baseline
}
```

**Changes needed:**
```python
# In the "reason" node of the LangGraph:
# BEFORE (v2):
signal = AgentSignal(
    node_id=context.node_id,
    product_id=product.product_id,
    multiplier=result.get("multiplier", 1.0),
    rationale=result.get("reasoning", ""),
)
session.add(signal)

# AFTER (v3):
signal = LocalSignal(
    upazila_id=context.upazila_id,
    product_id=product.product_id,
    aggregation_date=date.today(),
    period=next_period,
    features={
        "requested_qty": result["requested_qty"],
        "current_stock": result["current_stock"],
        "surplus_qty": result.get("surplus_qty", 0),
        "confidence": result.get("confidence", "medium"),
        "participation_count": result.get("participation_count", 0),
    },
    n_resellers=result.get("participation_count", 0),
)
session.add(signal)
```

### 6.2 Changes to `packages/agents/src/agents/trust.py`

The entire `trust.py` file can be deleted. Trust is no longer computed as a separate score.

```diff
- # Entire file removed
- # Bayesian EMA trust scoring is replaced by trust_score EMA (post-model adjustment)
- # computed in the feedback loop and stored as a feature column
```

The accuracy computation moves to the feedback loop in `feature_store`:
```python
# packages/feature_store/src/feature_store/feedback.py (new file)
def track_agent_accuracy(upazila_id, product_id, period, d_actual, feature_store):
    """Compute lag1_accuracy and write it to the next period's feature row."""
    ...
```

### 6.3 Changes to `packages/agents/src/agents/orchestrator.py`

The orchestrator no longer writes `agent_signals` or `agent_trust`. Instead it routes to `local_signals` aggregation:

```python
async def handle_local_signal(signal: LocalSignal, feature_store, graph_db):
    """Aggregate a local reseller signal into upazila-level features."""
    # 1. Bias-correct the request using reseller's signal_bias from Neo4j
    bias = graph_db.get_reseller_bias(signal.reseller_id)
    corrected_qty = bias_correct_request(signal.requested_qty, bias)
    
    # 2. Write raw signal to local_signals table
    session.add(signal)
    
    # 3. Update bias for next period
    # (done when actuals arrive, in feedback loop)
```

### 6.4 Changes to `packages/agents/src/agents/local/kg_writeback.py`

```diff
- # Remove: write_agent_signal (Postgres AgentSignal)
- # Remove: write_skg_intent (Neo4j Intent)
- # Remove: write_skg_signal (Neo4j PastSignal)

+ # Keep: write_local_signal (Postgres LocalSignal — already exists)
+ # Keep: Neo4j SKG node updates (reseller nodes, product nodes)
```

### 6.5 Changes to `packages/agents/src/agents/local/graph_rag.py`

```diff
- # Remove: queries for "neighbors" and "signals" — these are now features
+ # Keep: queries for upazila metadata (demand_index, population, etc.)
+ # Add: query for HistoricalEvent references (sub-query C)
+ # Add: query for WITHIN_DISTRICT neighbors (sub-query A)
```

---

## 7. Phase 5 — Forecasting Module Rewrite

### 7.1 Changes to `packages/forecasting/src/forecasting/inference.py`

**The biggest change in the entire migration.** The blend formula is removed. Events and agents are features, not adjustments.

```diff
- def daily_infer(horizon):
-     # Load model
-     # Load features
-     # Predict → F_raw
-     # Load GraphRAG lifts → graphrag_term
-     # Load agent signals → agent_term
-     # blended_qty = cv_adj_q * (1 + agent_term + graphrag_term)
-     # Write demand_forecasts

+ def daily_infer(period: date):
+     """Daily inference. LightGBM is sole authority."""
+     model = load_latest_model()
+     feature_rows = load_feature_rows(period)
+     
+     forecasts = []
+     explainer = load_shap_explainer(model)
+     
+     for (uid, pid), X_row in feature_rows.groupby(["upazila_id", "product_id"]):
+         # 1. Predict P50
+         F_P50 = max(model.predict(X_row)[0], 10.0)
+         
+         # 2. Derive P75, P90 from product error CV
+         cv_error = X_row["f_prd_cv_error"].iloc[0]
+         obs_count = X_row["f_ts_obs_count"].iloc[0]
+         cold_penalty = max(0, 1 - obs_count / 52)
+         effective_cv = cv_error * (1 + cold_penalty)
+         F_P75 = F_P50 * (1 + effective_cv)
+         F_P90 = F_P50 * (1 + 1.5 * effective_cv)
+         IW = (F_P90 - F_P50) / F_P50
+         
+         # 3. SHAP decomposition (batch for speed)
+         # (computed once for all rows, not per-target)
+         
+         # 4. Build forecast record
+         forecast = {
+             "upazila_id": uid,
+             "product_id": pid,
+             "period": period,
+             "F_P50": F_P50,
+             "F_P75": F_P75,
+             "F_P90": F_P90,
+             "F_allocation": F_P75,
+             "IW": IW,
+             "delta_baseline": ...,
+             "delta_ts": ...,
+             "delta_upazila": ...,
+             "delta_holiday": ...,
+             "delta_event": ...,
+             "agent_adjustment": delta_agent,  # post-model trust-weighted adjustment
+             "delta_affinity": ...,
+             "obs_count": obs_count,
+             "is_cold_start": obs_count == 0,
+             "agent_participation": agent_signals.get("participation_rate"),  # from agent_store, not FeatureStore
+             "agent_surge_ratio": agent_signals.get("surge_ratio"),
+             "model_version": model.version,
+         }
+         forecasts.append(forecast)
+     
+     batch_upsert_demand_forecasts(forecasts)
```

### 7.2 Changes to `packages/forecasting/src/forecasting/model.py`

```diff
- # Keep: GlobalLightGBM class — training logic is the same
+ # Add: categorical features = ["upazila_id", "f_upz_cluster_id"]
+ # Add: min_child_samples = 20 (was not set)
+ # Remove: automatic categorical encoding override
+ # Remove: q* application from predict() — q* is now in inference.py
```

### 7.3 Changes to `packages/forecasting/src/forecasting/trainer.py`

```diff
- def weekly_train():
-     # Fetch training data
-     # Train GlobalLightGBM
-     # Compute q* params (safety factors)
-     # Persist model + q* params

+ def weekly_train(period: date):
+     """Weekly training. No q* params computed separately."""
+     X, y = build_training_dataset(period)
+     model = train_global_lightgbm(X, y)
+     persist_model(model)
+     # q* is now products.cv_error, not a separate params table
+     update_product_cv_errors(model, X, y)
```

### 7.4 Changes to `packages/forecasting/src/forecasting/qstar.py`

```diff
- # File mostly preserved but repurposed:
- # calc_qstar_params → compute and update products.cv_error
- # apply_qstar → now returns the effective_cv with cold-start penalty
- # persist_qstar_params → update products table column directly
```

### 7.5 Changes to `packages/forecasting/src/forecasting/fetch.py`

```diff
- # BEFORE: fetches node_type, district_id from nodes
- #         joins feature_store (JSON) + recsys_scores
- #         creates shifted target column
- 
+ # AFTER: fetches all 94 typed columns from feature_store
+ #        joins products.cv_error
+ #        creates shifted target (d_corrected, not d_observed)
+ #        NO recsys_scores join — affinity is now f_graph_* features
```

### 7.6 Changes to `packages/forecasting/src/forecasting/impute.py`

No changes — EM algorithm is correct in v3. Only verify that `d_corrected` is used downstream.

---

## 8. Phase 6 — Feature Store Rewrite

### 8.1 New file: `packages/feature_store/src/feature_store/feedback.py`

```python
"""Feedback loop: accuracy tracking, velocity updates, signal bias."""
```

### 8.2 Changes to `packages/feature_store/src/feature_store/pipeline.py`

```diff
- # BEFORE: fetches transactions, recovers ghost, EM imputes,
- #         generates lags, applies BD calendar, saves as JSON
- 
+ # AFTER: same pipeline up to lag generation
+ #        THEN: assembles all 94 feature columns
+ #        THEN: saves to typed columns in feature_store
```

### 8.3 New feature groups to add

The following feature groups need new code:

| Group | New code needed |
|---|---|
| `f_graph_*` | Query Neo4j sub-query A + B + D for each (U, P) |
| `f_holiday_*` | Query Neo4j sub-query C + LLM event feature generator |
| `f_weather_*` | Same as holiday (different event type) |
| `f_supply_*` | Same |
| `f_economic_*` | Same |
| `f_social_*` | Same |
| `agent_*` | Aggregate from `agent_signals` table (post-model adjustment) |
| `f_upz_seasonality_ratio` | From seasonal profile vector |
| `f_cal_*` | From period date |

All existing code (`ghost.py`, `lags.py`, `calendar.py`) stays the same.

---

## 9. Phase 7 — Pipeline Jobs Rewrite

### 9.1 Changes to `daily_features.py`

```diff
- # BEFORE: fetches transactions → ghost demand → EM impute → lags → BD cal → save
+ # AFTER: same pipeline + event feature generation + agent feature aggregation
+ 
+ def run_daily_features(period: date):
+     # 1. Fetch transactions, EM impute (existing code)
+     corrected = em_impute_pipeline(period)
+     
+     # 2. Generate ts features (existing code)
+     ts_features = generate_lag_features(corrected, period)
+     
+     # 3. Generate event features (NEW)
+     event_features = generate_event_features_for_period(
+         period, graph_db, groq_client
+     )
+     
+     # 4. Aggregate agent features (NEW)
+     agent_features = aggregate_agent_features_from_signals(period)
+     
+     # 5. Assemble 94-column feature rows (REWRITTEN)
+     feature_rows = assemble_feature_rows(
+         period, ts_features, event_features, agent_features,
+         upazila_data, product_data, graph_features
+     )
+     
+     # 6. Write typed columns (REWRITTEN)
+     batch_write_feature_store(feature_rows)
```

### 9.2 Changes to `daily_inference.py`

```diff
- def run_daily_infer():
-     daily_infer(horizon=7)

+ def run_daily_infer(period: date):
+     """Load latest model, predict all (U,P) pairs, write forecasts."""
+     daily_infer(period)
```

### 9.3 Changes to `hourly_graphrag.py`

```diff
- # BEFORE: materialize_all() → Neo4j sync + graphrag_cache compute
- #         compute_trust_scores() → agent trust update

+ # AFTER: materialize_all() → Neo4j sync (SKG only, no Postgres cache)
+ #         compute_event_history() → refresh HistoricalEvent from recent actuals
+ #         seed_active_events() → update ActiveEvent nodes from calendar + news
```

### 9.4 Changes to `weekly_train.py`

```diff
- # BEFORE: fetch training data → train → persist model + q* params
+ # AFTER: fetch training data (94 columns) → train → persist model + update cv_error
+ #        Additionally: log feature group importance; check for leakage
```

### 9.5 New file: `daily_central_agent.py`

No changes needed — central agent pipeline only needs minor updates to write ActiveEvent nodes instead of old EventNode.

### 9.6 Jobs to deprecate

```diff
- # Delete: weekly_recsys.py — RecSys is now part of feature engineering, not a separate job
- # Delete: on_spike_retrigger.py — spike triggers are inline in central agent
```

---

## 10. Phase 8 — API Endpoints Rewrite

### 10.1 Changes to forecast endpoint

```python
# packages/api/src/api/routers/forecast.py

@router.get("/forecast/{upazila_id}/{product_id}")
async def get_forecast(upazila_id: str, product_id: str,
                        period: date | None = None,
                        explain: bool = False):
    """Get forecast for (U,P). Optionally get SHAP decomposition."""
    
    forecast = await get_demand_forecast(upazila_id, product_id, period)
    
    result = {
        "upazila_id": forecast.upazila_id,
        "product_id": forecast.product_id,
        "period": forecast.period.isoformat(),
        "F_P50": forecast.F_P50,
        "F_P75": forecast.F_P75,
        "F_P90": forecast.F_P90,
        "F_allocation": forecast.F_allocation,
        "IW": forecast.IW,
        "confidence": derive_confidence(forecast),
        "cold_start": forecast.is_cold_start,
    }
    
    if explain:
        result["decomposition"] = {
            "baseline": forecast.delta_baseline,
            "historical_trend": forecast.delta_ts,
            "upazila_profile": forecast.delta_upazila,
            "upcoming_holidays": forecast.delta_holiday,
            "active_events": forecast.delta_event,
            "reseller_signals": forecast.agent_adjustment,
            "product_affinity": forecast.delta_affinity,
        }
        # Verification: sum of deltas + baseline ≈ F_P50
        ver = sum(result["decomposition"].values())
        result["decomposition"]["_verification"] = round(ver - forecast.F_P50, 2)
    
    return result
```

### 10.2 Changes to signal endpoint

```python
@router.post("/agent/signal")
async def submit_agent_signal(signal: AgentSignalRequest):
    """Receive a structured signal from a local reseller agent."""
    
    local_signal = LocalSignal(
        upazila_id=signal.upazila_id,
        product_id=signal.product_id,
        aggregation_date=date.today(),
        period=next_period(),
        features=signal.features.dict(),   # typed 17-field dict
        n_resellers=signal.n_resellers,
    )
    
    await save_local_signal(local_signal)
    
    return {"status": "accepted", "signal_id": local_signal.signal_id}
```

### 10.3 Changes to health endpoint

```python
@router.get("/health")
async def health_check():
    """8 health checks. Add check: event feature coverage."""
    return {
        "feature_freshness": await check_feature_freshness(),
        "model_freshness": await check_model_freshness(),
        "forecast_coverage": await check_forecast_coverage(),
        "agent_accuracy": await check_agent_accuracy(),
        "event_coverage": await check_event_coverage(),      # NEW
        "cold_start_ratio": await check_cold_start_ratio(),  # NEW
        "dead_letter_queue": await check_dead_letter_queue(),
        "imputation_ratio": await check_imputation_ratio(),
    }
```

### 10.4 Changes to dashboard endpoints

```python
# dashboard.py — minor changes:
# - "total_forecasts" now counts rows in new demand_forecasts table
# - No "model_info.cv_mae_mean" → changed to "cv_mae" from lgb_model
# - No "model_info.best_iteration" → still available from lgb_model
```

---

## 11. Phase 9 — Configuration & Environment Changes

### 11.1 New settings in `packages/core/src/core/config.py`

```python
class Settings(BaseSettings):
    # ─── existing settings (keep) ───
    DATABASE_URL: str = ...
    REDIS_URL: str = ...
    NEO4J_URI: str = ...
    GROQ_API_KEY: str = ...
    GROQ_MODEL: str = "llama-3.1-8b-instant"
    ...
    
    # ─── v3 new settings ───
    
    # Event feature generation
    EVENT_FEATURE_LLM_ENABLED: bool = Field(
        default=True, description="Enable LLM event feature generation"
    )
    EVENT_HISTORY_MIN_QUALITY: float = Field(
        default=0.85, description="Minimum data_quality for HistoricalEvent to be used"
    )
    EVENT_HISTORY_MIN_OBS: int = Field(
        default=100, description="Minimum n_upazilas_observed for HistoricalEvent"
    )
    EVENT_FEATURE_MAX_CALLS_PER_RUN: int = Field(
        default=90, description="Max LLM calls per event feature run"
    )
    
    # Cold-start
    COLD_START_FAISS_K: int = Field(
        default=10, description="Number of similar upazilas to return from FAISS"
    )
    COLD_START_PENALTY_MAX: float = Field(
        default=2.0, description="Maximum cold-start interval width multiplier (obs_count=0 → 2×)"
    )
    
    # Agent features
    AGENT_BIAS_BETA: float = Field(
        default=0.2, description="EMA beta for signal bias update"
    )
    AGENT_OUTLIER_IQR_MULTIPLIER: float = Field(
        default=3.0, description="IQR multiplier for outlier exclusion"
    )
    AGENT_EXTRAPOLATION_MIN_PARTICIPATION: float = Field(
        default=0.01, description="Minimum participation rate for extrapolation"
    )
    
    # LightGBM v3
    LGB_MIN_CHILD_SAMPLES: int = Field(
        default=20, description="LightGBM min child samples (cold-start regularization)"
    )
    LGB_CATEGORICAL_FEATURES: list[str] = Field(
        default=["f_upz_cluster_id"], description="Categorical feature names"
    )
    
    # SHAP
    SHAP_BACKGROUND_SIZE: int = Field(
        default=200, description="Rows in SHAP TreeExplainer background dataset"
    )
    
    # P75 derivation
    P75_DEFAULT_CV_ERROR: float = Field(
        default=0.25, description="Default CV error for P75 derivation when no history"
    )
    
    # Feedback
    FEEDBACK_VELOCITY_BETA: float = Field(
        default=2/9, description="EMA beta for STOCKED_AT velocity update (window=8)"
    )
    
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", case_sensitive=True, extra="ignore"
    )


settings = Settings()
```

### 11.2 Removed settings

```diff
- # GraphRAG cache settings (no longer needed — events are features now)
- GRAPHRAG_CACHE_TTL_HOURS: REMOVED
- GRAPHRAG_CACHE_RETENTION_DAYS: REMOVED
- 
- # Agent trust settings (no longer needed — accuracy is a feature)
- AGENT_TRUST_ALPHA: REMOVED
- AGENT_TRUST_DRIFT_THRESHOLD: REMOVED
- AGENT_TRUST_DEFAULT: REMOVED
- AGENT_TRUST_INACTIVITY_DAYS: REMOVED
- AGENT_TRUST_CUSUM_THRESHOLD: REMOVED
- 
- # q* safety factor settings (replaced by products.cv_error)
- SAFETY_FACTOR_DEFAULT: REMOVED
- SAFETY_FACTOR_MAX: REMOVED
- SAFETY_FACTOR_MIN_DATA: REMOVED
- 
- # LightGBM v2 settings (replaced by v3 equivalents)
- LGB_MAX_DEPTH: REMOVED (model now uses default)
- LGB_MAX_LEAVES: REMOVED (replaced by LGB_NUM_LEAVES in v3)
```

---

## 12. Phase 10 — E2E Validation Suite

### 12.1 Migration test plan

| Test | What to verify | Expected outcome |
|---|---|---|
| 1 | Alembic migration runs without error | All tables created/altered, no FK violations |
| 2 | Neo4j constraints created | 3 new uniqueness constraints exist |
| 3 | HistoricalEvent nodes seeded | ≥ 5 historical event nodes with effects |
| 4 | Feature store has 94 typed columns | `DESCRIBE feature_store` shows 94+ columns |
| 5 | Demand forecasts has new columns | `DESCRIBE demand_forecasts` shows F_P50, F_P75, etc. |
| 6 | Old tables dropped | `graphrag_cache`, `qstar_params`, `agent_trust`, `agent_signals` do not exist |
| 7 | Agent produces features, not multiplier | LocalSignal.features JSONB is populated, no AgentSignal rows |
| 8 | Inference produces P50/P75/P90 | Sample forecast: P75 > P50 > 0, IW > 0 |
| 9 | F_allocation = F_P75 | Allocation matches P75 value |
| 10 | SHAP decomposition sums to F_P50 | baseline + Σ(delta) = F_P50 ± 0.1 |
| 11 | Cold-start rows have wider intervals | obs_count=0 → IW > warm IW |
| 12 | Feature leakage check | Agent features from T-1, not T |
| 13 | Rollback works | Down migration restores v2 schema and data |

### 12.2 Data validation queries

```sql
-- Test 1: Feature store has all 94 feature columns
SELECT count(*) FROM information_schema.columns
WHERE table_name = 'feature_store'
  AND column_name LIKE 'f\_%';

-- Test 2: No NULLs in critical features
SELECT count(*) FROM feature_store
WHERE f_ts_lag_1 IS NULL OR f_ts_obs_count IS NULL;

-- Test 3: P75 > P50 for all forecasts
SELECT count(*) FROM demand_forecasts
WHERE F_P75 <= F_P50;

-- Test 4: No old blend columns remain
SELECT column_name FROM information_schema.columns
WHERE table_name = 'demand_forecasts'
  AND column_name IN ('blended_qty', 'cv_adj_q', 'graphrag_lift', 'agent_adjustment');

-- Test 5: Agent signals migrated to local_signals
SELECT count(*) FROM local_signals
WHERE features IS NOT NULL AND period IS NOT NULL;

-- Test 6: Old tables truly dropped
SELECT table_name FROM information_schema.tables
WHERE table_name IN ('graphrag_cache', 'qstar_params', 'agent_trust', 'agent_signals');
```

### 12.3 Rollback validation

```python
def validate_rollback_readiness():
    """Verify that old v2 tables can be restored from backup."""
    checks = [
        ("v2 feature_store backup exists",
         Path("backups/v2_feature_store.dump").exists()),
        ("v2 demand_forecasts backup exists",
         Path("backups/v2_demand_forecasts.dump").exists()),
        ("graphrag_cache backup exists",
         Path("backups/v2_graphrag_cache.dump").exists()),
        ("qstar_params backup exists",
         Path("backups/v2_qstar_params.dump").exists()),
        ("agent_trust backup exists",
         Path("backups/v2_agent_trust.dump").exists()),
        ("Alembic down revision registered",
         migration_has_down_revision("v3_schema_overhaul")),
    ]
    return all(ok for _, ok in checks)
```

---

## 13. Rollback Plan

### 13.1 If migration fails at schema level

```bash
# 1. Stop all pipelines
docker stop api agent pipeline

# 2. Revert PostgreSQL
uv run alembic downgrade -1

# 3. Revert Neo4j
cat migrations/rollback/v3_neo4j_rollback.cypher | cypher-shell -u neo4j -p password

# 4. Restore v2 backups
pg_restore -d nodecommerce backups/v2_feature_store.dump
pg_restore -d nodecommerce backups/v2_demand_forecasts.dump
pg_restore -d nodecommerce backups/v2_graphrag_cache.dump
pg_restore -d nodecommerce backups/v2_qstar_params.dump
pg_restore -d nodecommerce backups/v2_agent_trust.dump

# 5. Restore code
git checkout deploy/v2

# 6. Restart
docker compose up -d
```

### 13.2 If new inference produces bad forecasts

```bash
# 1. Pin to old model version
uv run python -c "
from core.models.layer2_forecasting import LgbModel
# Set the pre-migration model as 'active' for inference
"

# 2. Run inference with old model on new schema
# (feature values will be the same — only the model changed)

# 3. Compare P50 vs old blended_qty for 1,000 random upazilas
# If |P50 - blended_qty| > 30% for > 5% of samples, roll back
```

### 13.3 Rollback Cypher for Neo4j

```cypher
// migrations/rollback/v3_neo4j_rollback.cypher

// Remove new node labels
MATCH (n:HistoricalEvent) DETACH DELETE n;
MATCH (n:ActiveEvent) DETACH DELETE n;

// Remove new edge types
MATCH ()-[r:WITHIN_DISTRICT]->() DELETE r;
MATCH ()-[r:SAME_CLUSTER]->() DELETE r;
MATCH ()-[r:LOCATED_IN]->() DELETE r;
MATCH ()-[r:SIMILAR_TO]->() DELETE r;
MATCH ()-[r:AFFECTS_UPAZILA]->() DELETE r;
MATCH ()-[r:HAD_EVENT]->() DELETE r;

// Drop new constraints
DROP CONSTRAINT historical_event_id IF EXISTS;
DROP CONSTRAINT active_event_id IF EXISTS;
DROP CONSTRAINT district_id IF EXISTS;

// Re-create old constraints
CREATE CONSTRAINT event_node_id IF NOT EXISTS
  FOR (n:EventNode) REQUIRE n.event_node_id IS UNIQUE;
```

---

## 14. Deployment Order & Timeline

### 14.1 Phase sequence

```
Phase 1: Terminology & renames                    1 day
    ↓
Phase 2: PostgreSQL schema + data migration       2 days
    ↓
Phase 3: Neo4j schema migration + seed events     1 day
    ↓
Phase 4: Agent module rewrite                     3 days
    ↓
Phase 5: Forecasting module rewrite               3 days
    ↓
Phase 6: Feature store rewrite                    2 days
    ↓
Phase 7: Pipeline jobs rewrite                    2 days
    ↓
Phase 8: API endpoints rewrite                    1 day
    ↓
Phase 9: Config changes + env update              0.5 day
    ↓
Phase 10: E2E validation                          2 days
                              ─────────
                    Total:    ~17.5 days
```

### 14.2 Deployment window

```
Week 1:  Phase 1-3 (schema + data migration)
         Mon-Wed: Code changes, testing
         Thu:     DB migration in staging
         Fri:     DB migration in production (read-only mode)

Week 2:  Phase 4-6 (agent + forecasting + feature store)
         Mon-Wed: Code changes, unit tests
         Thu-Fri: Integration tests with new schema

Week 3:  Phase 7-9 (pipelines + API + config)
         Mon-Tue: Pipeline rewrite, testing
         Wed:     Config changes, environment sync
         Thu:     Staged rollout (10% → 50% → 100%)

Week 4:  Phase 10 (validation + monitoring)
         Mon:     E2E validation
         Tue-Wed: Monitor forecasts, compare with actuals
         Thu:     Address regressions
         Fri:     Declare migration complete
```

### 14.3 Staged rollout plan

```yaml
Stage 1 (10%):  Run new inference for 10% of upazilas
                Side-by-side: compare F_P50 vs old blended_qty
                Monitor: IW, SHAP additivity, cold-start ratio

Stage 2 (50%):  Roll to 50% of upazilas
                Monitor: feature group importance, leakage check
                Alert if: agent importance > ts importance

Stage 3 (100%): Full rollout
                Old pipeline jobs disabled
                New pipeline jobs enabled
                Old tables dropped after 7 days of stability
```

---

## Appendix A: File Change Summary

| File | Action | Reason |
|---|---|---|
| `core/models/layer2_forecasting.py` | REWRITE | FeatureStore + DemandForecast typed columns; remove GraphRagCache, QstarParams, AgentTrust, AgentSignal |
| `core/config.py` | UPDATE | Add v3 settings, remove v2 settings |
| `forecasting/inference.py` | REWRITE | Remove blend formula; add SHAP decomposition; add P75/P90 derivation |
| `forecasting/trainer.py` | REWRITE | Remove q* param computation; add product cv_error update |
| `forecasting/model.py` | UPDATE | Add categorical features, min_child_samples |
| `forecasting/fetch.py` | REWRITE | Use typed feature columns; no recsys_scores join |
| `forecasting/qstar.py` | REWRITE | Convert to product cv_error updater |
| `forecasting/impute.py` | NO CHANGE | Algorithm is correct |
| `agents/trust.py` | DELETE | Replaced by trust_score EMA |
| `agents/orchestrator.py` | REWRITE | Route to local_signals, not agent_signals |
| `agents/local/agent.py` | REWRITE | Produce features, not multiplier |
| `agents/local/kg_writeback.py` | UPDATE | Remove agent_signal write, keep local_signal write |
| `agents/local/graph_rag.py` | UPDATE | Query EventHistory instead of old event nodes |
| `feature_store/pipeline.py` | REWRITE | Assemble 94 typed columns |
| `feature_store/feedback.py` | NEW | Accuracy tracking, velocity updates, bias updates |
| `feature_store/node_features.py` | UPDATE | Include upazila tier, district_id |
| `knowledge_graph/schema.py` | UPDATE | Add HistoricalEvent, ActiveEvent, District constraints |
| `knowledge_graph/materialize.py` | UPDATE | Seed HistoricalEvent nodes; remove Postgres cache write |
| `knowledge_graph/skg/query.py` | UPDATE | Add WITHIN_DISTRICT, SAME_CLUSTER queries |
| `knowledge_graph/ekg/query.py` | UPDATE | Add ActiveEvent → HistoricalEvent queries |
| `knowledge_graph/skg/writer.py` | UPDATE | Remove CONTAINS; add LOCATED_IN |
| `knowledge_graph/ekg/writer.py` | REWRITE | Write HistoricalEvent/ActiveEvent, not old EventNode |
| `pipeline/jobs/daily_features.py` | REWRITE | Add event feature + agent feature stages |
| `pipeline/jobs/daily_inference.py` | UPDATE | Use new daily_infer signature |
| `pipeline/jobs/hourly_graphrag.py` | REWRITE | Remove trust score; add event history refresh |
| `pipeline/jobs/weekly_train.py` | UPDATE | Use new trainer signature |
| `pipeline/jobs/weekly_recsys.py` | DELETE | Merged into feature engineering |
| `pipeline/jobs/on_spike_retrigger.py` | DELETE | Inline in central agent |
| `api/routers/forecast.py` | REWRITE | New forecast response format with SHAP |
| `api/routers/signal.py` | REWRITE | Accept structured features, not multiplier |
| `api/routers/health.py` | UPDATE | Add event coverage, cold-start ratio checks |
| `api/routers/dashboard.py` | UPDATE | Adapt to new demand_forecasts columns |

---

## Appendix B: Key Validation Queries After Migration

```sql
-- 1. Feature store row count by period
SELECT period, count(*) FROM feature_store
GROUP BY period ORDER BY period DESC LIMIT 5;

-- 2. Forecast quality: cold vs warm
SELECT is_cold_start,
       avg(F_P50) as avg_p50,
       avg(IW) as avg_iw,
       count(*) as n
FROM demand_forecasts
GROUP BY is_cold_start;

-- 3. SHAP additivity check
SELECT count(*) as violations FROM demand_forecasts
WHERE abs(F_P50 - (delta_baseline + coalesce(delta_ts,0)
    + coalesce(delta_upazila,0) + coalesce(delta_holiday,0)
    + coalesce(delta_event,0) + coalesce(agent_adjustment,0)
    + coalesce(delta_affinity,0))) > 1.0;

-- 4. Agent feature coverage
SELECT period,
       avg(CASE WHEN f_agent_participation_rate > 0 THEN 1 ELSE 0 END)
       as has_agent_signal
FROM feature_store
GROUP BY period ORDER BY period DESC LIMIT 10;

-- 5. Active event coverage
SELECT period,
       count(*) FILTER (WHERE f_holiday_eid_adha_effect != 0) as eid_adha_active,
       count(*) FILTER (WHERE f_weather_cyclone_effect != 0) as cyclone_active
FROM feature_store
GROUP BY period ORDER BY period DESC LIMIT 20;
```

---

## Appendix C: Quick-Reference — v2 → v3 Column Mappings

| v2 column | v3 equivalent | Notes |
|---|---|---|
| `demand_forecasts.base_qty` | (removed) | Was historical average; now LightGBM baseline from SHAP |
| `demand_forecasts.cv_adj_q` | (removed) | Was model prediction before blend; now just `F_P50` |
| `demand_forecasts.agent_adjustment` | `agent_adjustment` | Post-model trust-weighted adjustment (Δ_agent), not SHAP |
| `demand_forecasts.graphrag_lift` | `delta_holiday` + `delta_event` | SHAP contribution from event features |
| `demand_forecasts.blended_qty` | `F_P50` | Model output (no blend) |
| `demand_forecasts.p90_final` | `F_P90` | Same concept, different derivation |
| `feature_store.features` (JSON blob) | 94 typed columns | Each feature is a queryable column |
| `agent_trust.trust_score` | `trust_score` EMA | Post-model adjustment dampened by accuracy |
| `agent_signals.multiplier` | `surge_ratio` + `trust_score` | Post-model Δ_agent, not LightGBM feature |
| `graphrag_cache.lift_pct` | `f_holiday_*` + `f_weather_*` + ... | Typed event features |
| `qstar_params.safety_factor` | `products.cv_error` | P75 derived from P50 + error CV |
