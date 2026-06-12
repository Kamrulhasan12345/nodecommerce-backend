# Implementation Guide — Demand Forecasting & Supply Matchmaking

> **Architecture:** v3 — 3-Tier Reseller Network
> **Stack:** Python 3.14, LightGBM, PostgreSQL 16, Neo4j 5, Redis 7, Groq API
> **Scale:** 495 upazilas × 20 products × 5 periods = 49,500 forecast targets

---

## Table of Contents

1. [System Architecture](#1-system-architecture)
2. [Database Schema (PostgreSQL)](#2-database-schema-postgresql)
3. [Neo4j Graph Schema](#3-neo4j-graph-schema)
4. [Data Pipeline Flow](#4-data-pipeline-flow)
5. [Feature Engineering Math & Code](#5-feature-engineering-math--code)
6. [LightGBM Training & Inference](#6-lightgbm-training--inference)
7. [Agent Feature Pipeline](#7-agent-feature-pipeline)
8. [Event Feature Pipeline](#8-event-feature-pipeline)
9. [Cold-Start Imputation](#9-cold-start-imputation)
10. [Feedback Loop](#10-feedback-loop)
11. [System Design Principles](#11-system-design-principles)
12. [Failure Modes & Graceful Degradation](#12-failure-modes--graceful-degradation)

---

## 1. System Architecture

```mermaid
graph TB
    subgraph Postgres["PostgreSQL 16"]
        direction TB
        L1["Layer 1: Raw<br/>nodes, products,<br/>transactions, inventory"]
        L2["Layer 2: Forecasting<br/>feature_store, demand_forecasts,<br/>lgb_model, qstar_params"]
        L4["Layer 4: Agent<br/>seller_requests, local_signals<br/>hitl_escalations"]
        L5["Layer 5: Central<br/>central_findings<br/>central_research_runs"]
        L6["Layer 6: ACO<br/>aco_paths, fulfillment_queue<br/>pheromone_trails"]
    end

    subgraph Neo4j["Neo4j 5 Community"]
        direction TB
        SKG["SKG<br/>:Upazila :Product :LocalReseller<br/>:WITHIN_DISTRICT :STOCKED_AT"]
        EKG["EKG<br/>:ActiveEvent :HistoricalEvent<br/>:AFFECTS_UPAZILA :SIMILAR_TO"]
    end

    subgraph ML["LightGBM (CPU)"]
        LGB["Global Model<br/>700 trees, 31 leaves<br/>94 features"]
        QSTAR["q* Safety Factor<br/>P75 allocation"]
        CALIB["Cold-Start Multiplier<br/>obs_count < 52 → wider CI"]
    end

    subgraph LLM["Groq API / llama-3.1-8b"]
        EVENT_LLM["Event Feature Generator<br/>~90 calls/week"]
        NEWS_LLM["News Extractor<br/>~1,400 calls/week"]
    end

    subgraph Agents["Agent System"]
        LOCAL_AGENT["Local Reseller Agent<br/>Converts voice/text → signals"]
        AGENT_CB["Circuit Breaker<br/>5 failures → 30s OPEN"]
        TRACK["Accuracy Tracker<br/>lag1_accuracy → feature"]
    end

    subgraph Pipeline["Cron Pipeline"]
        F_DAILY["daily-features 7am<br/>EM impute → lags → BD cal"]
        F_TRAIN["weekly-train Sun 8am<br/>(monthly: retrain LightGBM)"]
        F_INFER["daily-infer 9am<br/>predict 49,500 targets"]
        F_EVENT["central-agent 12pm<br/>event detection → features"]
        F_GRAPH["hourly-graphrag :10<br/>Neo4j materialize → Redis"]
    end

    subgraph API["FastAPI (4 workers)"]
        FC["GET /forecast/{upazila}/{product}<br/>+ ?explain (SHAP)"]
        SIGNAL["POST /agent/signal"]
        HITL["POST /hitl/{id}/approve"]
        HEALTH["GET /health<br/>8 checks"]
    end

    subgraph Cache["Redis 7"]
        STM["Short-Term Memory<br/>agent sessions"]
        GRAPH_CACHE["GraphRAG cache<br/>2hr TTL"]
    end

    %% ── Data flows ──────────────────────────────
    L1 -->|transactions| L2
    L1 -->|nodes + products| LGB
    L1 -->|inventory| AGENT_CB

    L2 -->|feature rows| LGB
    LGB -->|predictions| L2
    QSTAR -->|allocation qty| L2

    SKG -->|subgraph A, B, D| LGB
    EKG -->|subgraph C → effects| EVENT_LLM
    EVENT_LLM -->|event features| L2
    NEWS_LLM -->|active events| EKG

    LOCAL_AGENT -->|signals| L4
    L4 -->|aggregated features| L2
    L2 -->|lag1_accuracy| TRACK
    TRACK -->|next period feature| L2

    L2 -->|forecasts| API
    L4 -->|escalations| HITL
    L6 -->|paths| API

    STM --> LOCAL_AGENT
    GRAPH_CACHE --> EVENT_LLM

    F_DAILY --> L1
    F_TRAIN --> LGB
    F_INFER --> LGB
    F_EVENT --> EVENT_LLM
    F_GRAPH --> SKG

    classDef pg fill:#336791,stroke:#fff,stroke-width:1px,color:#fff
    classDef neo4j fill:#008CC1,stroke:#fff,stroke-width:1px,color:#fff
    classDef ml fill:#7B1FA2,stroke:#fff,stroke-width:1px,color:#fff
    classDef llm fill:#E65100,stroke:#fff,stroke-width:1px,color:#fff
    classDef agent fill:#2E7D32,stroke:#fff,stroke-width:1px,color:#fff
    classDef cron fill:#1565C0,stroke:#fff,stroke-width:1px,color:#fff
    classDef api fill:#C62828,stroke:#fff,stroke-width:1px,color:#fff
    classDef cache fill:#F57F17,stroke:#fff,stroke-width:1px,color:#fff

    class L1,L2,L4,L5,L6 pg
    class SKG,EKG neo4j
    class LGB,QSTAR,CALIB ml
    class EVENT_LLM,NEWS_LLM llm
    class LOCAL_AGENT,AGENT_CB,TRACK agent
    class F_DAILY,F_TRAIN,F_INFER,F_EVENT,F_GRAPH cron
    class FC,SIGNAL,HITL,HEALTH api
    class STM,GRAPH_CACHE cache
```

### Data Flow Summary

```
1. PostgreSQL transactions → EM imputation → lag features
2. Neo4j SKG + EKG → historical event effects
3. Groq LLM → event features from history (NOT forecast adjustment)
4. Local agent conversations → aggregated signal features
5. All features → LightGBM → P50 forecast → q* allocation
6. Forecasts → API explain endpoint (SHAP decomposition)
7. Actuals arrive → feedback loop (velocities, accuracy, bias)
```

---

## 2. Database Schema (PostgreSQL)

### 2.1 Layer 1 — Raw Business Data

```sql
-- Nodes: Districts, Upazilas, Local Resellers
CREATE TABLE nodes (
    node_id         TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    tier            TEXT NOT NULL CHECK (tier IN ('district', 'upazila', 'local_reseller')),
    parent_node_id  TEXT REFERENCES nodes(node_id),
    district_id     TEXT,           -- district node_id for upazilas
    upazila_id      TEXT,           -- upazila node_id for resellers
    city            TEXT,
    location        TEXT,
    capacity        REAL,
    is_active       BOOLEAN NOT NULL DEFAULT true,
    metadata        JSONB
);
CREATE INDEX idx_nodes_tier ON nodes(tier);
CREATE INDEX idx_nodes_district ON nodes(district_id);

-- Products
CREATE TABLE products (
    product_id      TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    category        TEXT,
    base_price      REAL NOT NULL,
    holding_cost    REAL NOT NULL,
    description     TEXT,
    image_url       TEXT,
    seasonality_flag BOOLEAN DEFAULT false,
    product_type    TEXT
);

-- Transactions (daily sales records)
CREATE TABLE transactions (
    txn_id          TEXT PRIMARY KEY,
    from_node_id    TEXT NOT NULL REFERENCES nodes(node_id),
    to_node_id      TEXT REFERENCES nodes(node_id),
    order_type      TEXT NOT NULL CHECK (order_type IN ('sale', 'transfer', 'return', 'procurement')),
    product_id      TEXT NOT NULL REFERENCES products(product_id),
    quantity        REAL NOT NULL,
    unit_price      REAL NOT NULL,
    txn_date        DATE NOT NULL,
    is_censored     BOOLEAN DEFAULT false,  -- TRUE if stockout truncated
    censoring_point REAL,                   -- stock level at time of txn
    created_at      TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX idx_txn_node_product ON transactions(from_node_id, product_id, txn_date);
CREATE INDEX idx_txn_date ON transactions(txn_date);
CREATE INDEX idx_txn_censored ON transactions(is_censored) WHERE is_censored = true;

-- Inventory snapshots (from Pi edge or manual)
CREATE TABLE inventory_state (
    node_id         TEXT NOT NULL REFERENCES nodes(node_id),
    product_id      TEXT NOT NULL REFERENCES products(product_id),
    current_stock   REAL NOT NULL,
    last_updated    TIMESTAMPTZ NOT NULL,
    sales_rate      REAL,                  -- avg daily sales for cover calculation
    PRIMARY KEY (node_id, product_id)
);

-- Delivery costs (district-to-district routing)
CREATE TABLE delivery_costs (
    from_node_id    TEXT NOT NULL REFERENCES nodes(node_id),
    to_node_id      TEXT NOT NULL REFERENCES nodes(node_id),
    cost_per_unit   REAL NOT NULL,
    distance_km     REAL NOT NULL,
    PRIMARY KEY (from_node_id, to_node_id)
);

-- Rejection log (overstock / failed delivery)
CREATE TABLE rejection_log (
    rejection_id    TEXT PRIMARY KEY,
    node_id         TEXT NOT NULL REFERENCES nodes(node_id),
    product_id      TEXT NOT NULL REFERENCES products(product_id),
    qty_rejected    REAL NOT NULL,
    reason          TEXT NOT NULL,
    event_date      DATE NOT NULL
);

-- Seller-district links (reseller → district hub)
CREATE TABLE seller_district_links (
    seller_node_id  TEXT NOT NULL REFERENCES nodes(node_id),
    district_id     TEXT NOT NULL REFERENCES nodes(node_id),
    is_active       BOOLEAN DEFAULT true,
    PRIMARY KEY (seller_node_id, district_id)
);

-- Customers (for demand index by population)
CREATE TABLE customers (
    customer_id     TEXT PRIMARY KEY,
    upazila_id      TEXT NOT NULL REFERENCES nodes(node_id),
    district_id     TEXT NOT NULL,
    signup_date     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    status          TEXT NOT NULL DEFAULT 'active',
    address_raw     TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

### 2.2 Layer 2 — Forecasting Derived

```sql
-- Feature store: one row per (upazila, product, period), 94 columns
CREATE TABLE feature_store (
    upazila_id      TEXT NOT NULL,
    product_id      TEXT NOT NULL,
    period          DATE NOT NULL,

    -- Time series features (13 cols)
    f_ts_lag_1      REAL,        -- d_corrected(T-1)
    f_ts_lag_2      REAL,        -- d_corrected(T-2)
    f_ts_lag_4      REAL,        -- d_corrected(T-4)
    f_ts_lag_8      REAL,        -- d_corrected(T-8)
    f_ts_lag_12     REAL,        -- d_corrected(T-12)
    f_ts_lag_52     REAL,        -- d_corrected(T-52) year-ago
    f_ts_roll_mean_4  REAL,      -- avg(lag_1..lag_4)
    f_ts_roll_mean_12 REAL,      -- avg(lag_1..lag_12)
    f_ts_roll_std_4   REAL,
    f_ts_roll_std_12  REAL,
    f_ts_yoy_ratio    REAL,      -- d(T)/d(T-52)
    f_ts_trend_slope  REAL,      -- OLS slope trailing 12 weeks
    f_ts_obs_count    INT,       -- total weeks of history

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

    -- Holiday event features (6 cols per subtype, 4 subtypes = 24)
    f_holiday_eid_adha_effect      REAL,   -- etc. for each subtype
    f_holiday_eid_adha_lead_lag    REAL,
    f_holiday_eid_adha_weeks_to_start INT,
    f_holiday_eid_adha_weeks_since_end INT,
    f_holiday_eid_adha_uncertainty REAL,
    f_holiday_eid_adha_impact_poss REAL,

    -- Weather event features (6 cols per type, 3 types = 18)
    f_weather_cyclone_effect       REAL,   -- etc.

    -- Supply disruption features (8 cols)
    f_supply_disruption_effect     REAL,   -- etc.

    -- Economic event features (5 cols)
    f_economic_inflation_rate      REAL,   -- etc.

    -- Social event features (4 cols)
    f_social_hartal_is_active      INT,    -- etc.

    -- Agent features (17 cols)
    -- f_agent_* columns removed — agent signals drive post-model trust-weighted adjustment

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

-- Demand forecasts: one row per prediction
CREATE TABLE demand_forecasts (
    upazila_id      TEXT NOT NULL,
    product_id      TEXT NOT NULL,
    period          DATE NOT NULL,

    -- Quantile forecasts
    F_P50           REAL NOT NULL,   -- median prediction
    F_P75           REAL NOT NULL,   -- allocation quantity
    F_P90           REAL NOT NULL,   -- upper bound
    IW              REAL,            -- interval width (P90 - P50) / P50

    -- SHAP decomposition
    delta_baseline  REAL,
    delta_ts        REAL,
    delta_upazila   REAL,
    delta_holiday   REAL,
    delta_event     REAL,
    agent_adjustment REAL,  -- post-model trust-weighted adjustment (not SHAP)
    delta_affinity  REAL,
    delta_calendar  REAL,

    -- Agent context (for monitoring)
    agent_participation REAL,
    agent_surge_ratio   REAL,
    agent_days_of_cover REAL,

    -- Cold-start flag
    obs_count       INT,
    is_cold_start   BOOLEAN DEFAULT false,

    -- Active events during this period
    active_events   JSONB,

    model_version   TEXT NOT NULL,
    generated_at    TIMESTAMPTZ DEFAULT NOW(),

    PRIMARY KEY (upazila_id, product_id, period)
);
CREATE INDEX idx_df_period ON demand_forecasts(period);
CREATE INDEX idx_df_upazila ON demand_forecasts(upazila_id);

-- LightGBM model storage
CREATE TABLE lgb_model (
    model_version   TEXT PRIMARY KEY,
    model_blob      BYTEA NOT NULL,
    trained_date    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    cv_mae_mean     REAL,
    best_iteration  INT,
    n_features      INT,
    feature_names   TEXT[],
    feature_importance JSONB,
    training_rows   INT,
    training_period TEXT
);

-- q* safety factors per product
CREATE TABLE qstar_params (
    product_id      TEXT PRIMARY KEY REFERENCES products(product_id),
    safety_factor   REAL NOT NULL,
    n_obs           INT NOT NULL,
    cv_error        REAL,           -- trailing 12-week CV of |actual-P50|/P50
    computed_date   DATE NOT NULL
);

-- Pipeline checkpointing (prevents re-runs)
CREATE TABLE pipeline_checkpoints (
    job_name        TEXT NOT NULL,
    checkpoint_date DATE NOT NULL,
    horizon         INT NOT NULL DEFAULT 7,
    status          TEXT NOT NULL,
    started_at      TIMESTAMPTZ,
    completed_at    TIMESTAMPTZ,
    error_message   TEXT,
    metadata        JSONB,
    PRIMARY KEY (job_name, checkpoint_date, horizon)
);

-- Monitoring imputation stats
CREATE TABLE monitoring_imputation_stats (
    stat_id         SERIAL PRIMARY KEY,
    product_id      TEXT NOT NULL,
    computed_date   DATE NOT NULL,
    imputation_ratio REAL,
    mu_estimate     REAL,
    sigma_estimate  REAL,
    n_obs           INT
);

-- Dead letter queue (failed agent signals, event features, etc.)
CREATE TABLE dead_letter_queue (
    id              SERIAL PRIMARY KEY,
    source          TEXT NOT NULL,   -- 'agent_pipeline', 'event_llm', 'feature_engineering'
    payload         JSONB NOT NULL,
    error           TEXT,
    created_at      TIMESTAMPTZ DEFAULT NOW(),
    resolved_at     TIMESTAMPTZ
);

-- RecSys affinity scores
CREATE TABLE recsys_scores (
    node_id         TEXT NOT NULL REFERENCES nodes(node_id),
    product_id      TEXT NOT NULL REFERENCES products(product_id),
    score_date      DATE NOT NULL,
    affinity_score  REAL NOT NULL,
    PRIMARY KEY (node_id, product_id, score_date)
);

-- GraphRAG cache (pre-computed context for API)
CREATE TABLE graphrag_cache (
    cache_id        TEXT PRIMARY KEY,
    upazila_id      TEXT NOT NULL,
    product_id      TEXT NOT NULL,
    cache_type      TEXT NOT NULL,   -- 'cold_start', 'event_history', 'neighborhood'
    payload         JSONB NOT NULL,
    computed_at     TIMESTAMPTZ DEFAULT NOW(),
    expires_at      TIMESTAMPTZ
);
CREATE INDEX idx_gc_upazila ON graphrag_cache(upazila_id);

-- Agent trust & signals
CREATE TABLE agent_trust (
    upazila_id      TEXT NOT NULL,
    product_id      TEXT,
    trust_score     REAL NOT NULL DEFAULT 0.5,
    signal_reliability REAL NOT NULL DEFAULT 0.5,
    n_observations  INT DEFAULT 0,
    last_updated    TIMESTAMPTZ DEFAULT NOW(),
    PRIMARY KEY (upazila_id, product_id)
);

CREATE TABLE agent_signals (
    signal_id       TEXT PRIMARY KEY,
    reseller_id     TEXT NOT NULL,
    upazila_id      TEXT NOT NULL,
    product_id      TEXT NOT NULL,
    requested_qty   REAL NOT NULL,
    surplus_qty     REAL DEFAULT 0,
    current_stock   REAL,
    sales_rate      REAL,
    confidence      TEXT CHECK (confidence IN ('high', 'medium', 'low')),
    logged_at       TIMESTAMPTZ DEFAULT NOW(),
    period          DATE NOT NULL,
    is_outlier      BOOLEAN DEFAULT false,
    outlier_reason  TEXT
);
CREATE INDEX idx_as_period ON agent_signals(period, upazila_id);
```

### 2.3 Layer 4 — Local Agent

```sql
CREATE TABLE seller_requests (
    request_id      TEXT PRIMARY KEY,
    seller_node_id  TEXT NOT NULL REFERENCES nodes(node_id),
    product_id      TEXT NOT NULL REFERENCES products(product_id),
    requested_qty   REAL NOT NULL,
    surplus_qty     REAL DEFAULT 0,
    current_stock   REAL,
    confidence      TEXT,
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE local_signals (
    signal_id       TEXT PRIMARY KEY,
    upazila_id      TEXT NOT NULL,
    product_id      TEXT NOT NULL,
    aggregation_date DATE NOT NULL,
    features        JSONB NOT NULL,  -- agent signal metrics (surge_ratio, participation_rate, etc.)
    n_resellers     INT NOT NULL,
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE local_guardrail_logs (
    log_id          TEXT PRIMARY KEY,
    upazila_id      TEXT NOT NULL,
    product_id      TEXT NOT NULL,
    guardrail_type  TEXT NOT NULL,
    triggered       BOOLEAN NOT NULL DEFAULT false,
    details         JSONB,
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE hitl_escalations (
    escalation_id   TEXT PRIMARY KEY,
    upazila_id      TEXT NOT NULL,
    product_id      TEXT NOT NULL,
    reason          TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'pending',
    resolved_by     TEXT,
    resolved_at     TIMESTAMPTZ,
    created_at      TIMESTAMPTZ DEFAULT NOW()
);
```

### 2.4 Layer 5 — Central Agent

```sql
CREATE TABLE central_findings (
    finding_id      TEXT PRIMARY KEY,
    event_type      TEXT NOT NULL,
    subtype         TEXT,
    title           TEXT NOT NULL,
    source          TEXT,
    url             TEXT,
    confidence      REAL,
    published_at    TIMESTAMPTZ,
    extracted_at    TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE central_research_runs (
    run_id          TEXT PRIMARY KEY,
    started_at      TIMESTAMPTZ NOT NULL,
    completed_at    TIMESTAMPTZ,
    n_sources       INT,
    n_findings      INT,
    status          TEXT
);
```

### 2.5 Layer 6 — ACO Execution

```sql
CREATE TABLE fulfillment_queue (
    queue_id        TEXT PRIMARY KEY,
    from_node_id    TEXT NOT NULL REFERENCES nodes(node_id),
    to_node_id      TEXT NOT NULL REFERENCES nodes(node_id),
    product_id      TEXT NOT NULL REFERENCES products(product_id),
    qty             REAL NOT NULL,
    priority        INT DEFAULT 0,
    status          TEXT NOT NULL DEFAULT 'pending',
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE aco_paths (
    path_id         TEXT PRIMARY KEY,
    run_id          TEXT NOT NULL REFERENCES aco_runs(run_id),
    nodes_ordered   TEXT[] NOT NULL,
    total_cost      REAL NOT NULL,
    total_distance  REAL,
    rank            INT
);

CREATE TABLE aco_runs (
    run_id          TEXT PRIMARY KEY,
    trigger_type    TEXT NOT NULL,
    started_at      TIMESTAMPTZ NOT NULL,
    completed_at    TIMESTAMPTZ,
    n_paths         INT,
    status          TEXT
);
```

---

## 3. Neo4j Graph Schema

### 3.1 Node Labels & Properties

```cypher
// ── District Node ──
CREATE CONSTRAINT district_id FOR (n:District) REQUIRE n.id IS UNIQUE;

// ── Upazila Node ──
CREATE CONSTRAINT upazila_id FOR (n:Upazila) REQUIRE n.id IS UNIQUE;
// Properties: id, name, demand_index, urban_score, population, median_income,
//             connectivity_score, local_reseller_count, seasonality_cluster

// ── LocalReseller Node ──
CREATE CONSTRAINT reseller_id FOR (n:LocalReseller) REQUIRE n.id IS UNIQUE;
// Properties: id, name, district_id, upazila_id, signal_bias, is_active

// ── Product Node ──
CREATE CONSTRAINT product_id FOR (n:Product) REQUIRE n.id IS UNIQUE;
// Properties: id, name, category, base_price

// ── HistoricalEvent Node ──
CREATE CONSTRAINT hevt_id FOR (n:HistoricalEvent) REQUIRE n.id IS UNIQUE;
// Properties: id, event_type, subtype, name, start_date, end_date, scope,
//             effects (map), lead_lag_profile (map), effect_variance (map),
//             tier_modifiers (map), n_upazilas_observed, data_quality, last_updated

// ── ActiveEvent Node ──
CREATE CONSTRAINT aevt_id FOR (n:ActiveEvent) REQUIRE n.id IS UNIQUE;
// Properties: id, event_type, subtype, name, start_date, end_date, scope,
//             source, confidence, impact_possibility, last_updated
```

### 3.2 Relationship Types

```cypher
// ── Structural edges ──
// Upazila → District membership
MATCH (u:Upazila), (d:District {id: u.district_id})
CREATE (u)-[:WITHIN_DISTRICT {
    demand_corr: 0.0,           // updated monthly
    spillover_coeff: 0.0        // Moran's I based
}]->(d);

// Upazila ↔ Upazila (intra-district)
MATCH (u1:Upazila), (u2:Upazila)
WHERE u1.district_id = u2.district_id AND u1.id < u2.id
CREATE (u1)-[:WITHIN_DISTRICT {
    demand_corr: 0.5,           // updated monthly from actuals
    distance_km: 0.0
}]->(u2);

// Upazila ↔ Upazila (same seasonality cluster)
MATCH (u1:Upazila), (u2:Upazila)
WHERE u1.seasonality_cluster = u2.seasonality_cluster AND u1.id < u2.id
CREATE (u1)-[:SAME_CLUSTER {}]->(u2);

// LocalReseller → Upazila membership
MATCH (r:LocalReseller), (u:Upazila {id: r.upazila_id})
CREATE (r)-[:LOCATED_IN]->(u);

// Product → Upazila (stocked at)
MATCH (p:Product), (u:Upazila)
// One edge per upazila that stocks this product
CREATE (p)-[:STOCKED_AT {
    base_velocity: 0.0,         // updated weekly
    obs_count: 0,
    last_velocity: 0.0,
    velocity_M2: 0.0
}]->(u);

// Product ↔ Product (co-demanded)
MATCH (p1:Product), (p2:Product)
WHERE p1.category = p2.category AND p1.id < p2.id
CREATE (p1)-[:CO_DEMANDED {
    co_demand_corr: 0.0         // updated monthly
}]->(p2);

// ── Event edges ──
// ActiveEvent → Upazila
MATCH (ae:ActiveEvent), (u:Upazila {id: $upazila_id})
CREATE (ae)-[:AFFECTS_UPAZILA {
    event_type: ae.event_type,
    subtype: ae.subtype,
    impact_possibility: ae.impact_possibility,
    expected_intensity: 'normal',
    lag_weeks: 0
}]->(u);

// ActiveEvent → HistoricalEvent (similar)
MATCH (ae:ActiveEvent), (he:HistoricalEvent)
WHERE ae.subtype = he.subtype
CREATE (ae)-[:SIMILAR_TO {
    similarity_score: 0.95,
    basis: 'same_subtype'
}]->(he);

// Upazila → HistoricalEvent (experienced)
MATCH (u:Upazila), (he:HistoricalEvent)
CREATE (u)-[:HAD_EVENT {
    actual_effect: 0.0,         // observed log-ratio
    deviation_from_national: 0.0
}]->(he);
```

### 3.3 Key Cypher Queries

**Sub-query A** — Within-district neighbors for cold-start / neighborhood features:
```cypher
MATCH (u:Upazila {id: $upazila_id})-[e:WITHIN_DISTRICT]-(nbr:Upazila)
WHERE e.demand_corr >= 0.3
OPTIONAL MATCH (p:Product {id: $product_id})-[se:STOCKED_AT]->(nbr)
RETURN nbr.id, nbr.demand_index, e.demand_corr, e.spillover_coeff,
       se.base_velocity, se.obs_count
ORDER BY e.demand_corr DESC LIMIT 6
```

**Sub-query B** — Cluster peers with product history:
```cypher
MATCH (u:Upazila {id: $upazila_id})-[:SAME_CLUSTER]-(peer:Upazila)
MATCH (p:Product {id: $product_id})-[pe:STOCKED_AT]->(peer)
WHERE pe.obs_count >= 10
RETURN peer.id, peer.demand_index, pe.base_velocity, pe.obs_count
ORDER BY pe.obs_count DESC LIMIT 5
```

**Sub-query C** — Active events with historical references:
```cypher
MATCH (ae:ActiveEvent)-[:AFFECTS_UPAZILA]->(u:Upazila {id: $upazila_id})
WHERE ae.start_date <= date($period) + duration({weeks: 4})
  AND ae.end_date   >= date($period) - duration({weeks: 2})
OPTIONAL MATCH (ae)-[:SIMILAR_TO]->(he:HistoricalEvent)
RETURN ae.id, ae.event_type, ae.subtype, ae.start_date, ae.end_date,
       ae.impact_possibility, ae.confidence,
       he.id, he.effects, he.lead_lag_profile, he.effect_variance,
       he.tier_modifiers, he.data_quality
ORDER BY ae.start_date ASC
```

**Sub-query D** — Co-demanded products:
```cypher
MATCH (p:Product {id: $product_id})-[c:CO_DEMANDED]-(rel:Product)
WHERE c.co_demand_corr >= 0.4
MATCH (rel)-[rs:STOCKED_AT]->(u:Upazila {id: $upazila_id})
RETURN rel.id, rel.name, rel.category, c.co_demand_corr, rs.base_velocity
ORDER BY c.co_demand_corr DESC LIMIT 4
```

---

## 4. Data Pipeline Flow

### 4.1 Weekly Training Pipeline

```
┌──────────────┐     ┌──────────────────┐     ┌──────────────────────┐
│ transactions │────▶│ EM Censored      │────▶│ lag features (7d/14d)│
│ last 24 mo   │     │ Imputation       │     │ BD calendar          │
└──────────────┘     └──────────────────┘     └──────────┬───────────┘
                                                          │
┌──────────────┐     ┌──────────────────┐               │
│ Neo4j SKG    │────▶│ GraphRAG queries │               │
│ + EKG        │     │ (A, B, C, D)     │               │
└──────────────┘     └────────┬─────────┘               │
                              │                         │
                              ▼                         ▼
                     ┌─────────────────────────────────────┐
                     │      Feature Table Assembly          │
                     │  94 columns × 49,500 rows/period    │
                     │                                     │
                     │  - ts_lags from d_corrected          │
                     │  - upz features from Node table      │
                     │  - prd features from Product table   │
                     │  - graph features from Neo4j (A,B,D) │
                     │  - agent features from local_signals  │
                     │  - event features from EventHistory  │
                     │  - calendar features from period     │
                     └────────────────┬────────────────────┘
                                      │
                                      ▼
                     ┌─────────────────────────────────────┐
                     │      LightGBM Training               │
                     │                                      │
                     │  objective: regression_l1            │
                     │  n_estimators: 700, lr: 0.04         │
                     │  num_leaves: 31, min_child: 20       │
                     │                                      │
                     │  TimeSeriesSplit(3)                   │
                     │  early_stopping(10)                   │
                     │  feature_importance monitoring        │
                     └────────────────┬────────────────────┘
                                      │
                                      ▼
                     ┌─────────────────────────────────────┐
                     │      Model + q* Persisted             │
                     │  lgb_model table (blob)               │
                     │  qstar_params (safety factor)         │
                     │  feature_importance logged            │
                     └──────────────────────────────────────┘
```

### 4.2 Daily Inference Pipeline

```
┌──────────────┐     ┌──────────────────┐
│ Load model   │     │ Load feature row │
│ latest blob  │     │ for (U,P,period) │
└──────┬───────┘     └────────┬─────────┘
       │                      │
       └──────────┬───────────┘
                  ▼
     ┌────────────────────────────┐
     │  LightGBM predict(X)       │
     │  → F_P50 (raw)            │
     └────────────┬───────────────┘
                  │
                  ▼
     ┌────────────────────────────┐
     │  q* Adjustment             │
     │                            │
     │  cv_err = product.cv_error │
     │  cold_penalty = max(0,     │
     │    1 - obs_count / 52)     │
     │                            │
     │  F_P75 = F_P50 ×           │
     │    (1 + cv×(1+cold_penalty))│
     │  F_P90 = F_P50 × 1.5× same │
     └────────────┬───────────────┘
                  │
                  ▼
     ┌────────────────────────────┐
     │  SHAP Decomposition        │
     │  (TreeExplainer,           │
     │   background=200 rows)     │
     │                            │
     │  Group by feature prefix   │
     │  → 6 delta components      │
     └────────────┬───────────────┘
                  │
                  ▼
     ┌────────────────────────────┐
     │  Write demand_forecasts     │
     │  F_P50, F_P75, F_P90, IW  │
     │  SHAP deltas, context      │
     └────────────────────────────┘
```

### 4.3 Intra-Day Revision Flow

```
┌──────────────┐
│ 1. Trigger   │  (BMD weather, agent surge cluster, or news)
└──────┬───────┘
       │
       ▼
┌──────────────────────────────────────┐
│ 2. Identify affected upazilas       │
│    (weather: district list)         │
│    (agent surge: single upazila)    │
│    (news: upazila-tagged districts)  │
└──────────────┬───────────────────────┘
               │
               ▼
┌──────────────────────────────────────┐
│ 3. Recompute features               │
│    weather: new event features      │
│    agent: new agent features        │
│    news: new supply features        │
│                                     │
│    LightGBM predict per (U,P) pair  │
│    ~15ms per upazila × 100 products │
└──────────────┬───────────────────────┘
               │
               ▼
┌──────────────────────────────────────┐
│ 4. Write revised forecasts          │
│    UPSERT demand_forecasts          │
│    Notify affected districts        │
└──────────────────────────────────────┘
```

---

## 5. Feature Engineering Math & Code

### 5.1 Censored Demand EM Imputation

**Problem**: During stockouts, observed demand is `min(d_true, stock_level)`. Training on observed values would teach the model that demand drops to zero during stockouts — exactly wrong.

**Detection**: A transaction is censored if `qty_distributed >= 0.98 × stock_received`.

**Model**: Assume log-normal demand: `log(d_true) ∼ N(μ, σ²)`.

**E-step**: For each censored observation with censoring point `c = stock_level`:

```
E[log(d_true) | d_true > c, μ, σ] = μ + σ · φ(z) / (1 - Φ(z))

where:
  z = (log(c) - μ) / σ
  φ(z) = exp(-z²/2) / √(2π)     (standard normal PDF)
  Φ(z) = 0.5 · (1 + erf(z/√2))  (standard normal CDF)
```

**M-step**: Re-estimate μ, σ from all values (observed + imputed):

```
μ = mean(log(d_corrected))
σ = std(log(d_corrected))
```

**Convergence**: When `|Δμ| < 1e-4` and `|Δσ| < 1e-4`, or after 50 iterations.

```python
import numpy as np
from math import erf, sqrt, exp, log

def em_impute_demand(observed: np.ndarray, censored: np.ndarray,
                      censoring_point: float,
                      max_iter: int = 50, tol: float = 1e-4) -> np.ndarray:
    """EM algorithm for right-censored log-normal demand.
    
    Args:
        observed: Array of observed demand values
        censored: Boolean array, True where censored (stockout occurred)
        censoring_point: Stock level at time of censoring
    
    Returns:
        d_corrected: Array with censored observations imputed
    """
    corrected = observed.copy()
    uncensored_logs = np.log(observed[~censored & (observed > 0)])
    
    if len(uncensored_logs) == 0:
        return corrected
    
    mu = float(uncensored_logs.mean())
    sigma = max(float(uncensored_logs.std()), 0.1)
    
    for iteration in range(max_iter):
        mu_old, sigma_old = mu, sigma
        
        # ── E-step ──
        for i in range(len(observed)):
            if not censored[i]:
                continue
            log_c = log(max(censoring_point, 1.0))
            z = (log_c - mu) / sigma
            
            if z < -10:
                # Far below mean: expected value just above censor point
                corrected[i] = exp(log_c) * 1.05
            elif z > 10:
                # Very high censor point: not really censored
                corrected[i] = observed[i]
            else:
                phi_z = exp(-0.5 * z**2) / sqrt(2 * np.pi)
                Phi_z = 0.5 * (1 + erf(z / sqrt(2)))
                denom = 1.0 - Phi_z
                if denom < 1e-10:
                    denom = 1e-10
                e_log_y = mu + sigma * phi_z / denom
                corrected[i] = exp(min(e_log_y, 50.0))
        
        # ── M-step ──
        log_vals = np.log(corrected[corrected > 0])
        if len(log_vals) == 0:
            break
        mu = float(log_vals.mean())
        sigma = max(float(log_vals.std()), 0.1)
        
        if abs(mu - mu_old) < tol and abs(sigma - sigma_old) < tol:
            break
    
    return corrected
```

### 5.2 Upazila Demand Index

**Raw demand** (trailing 12 weeks, one product category C):
```
D_raw(U, C) = Σ_{T=T-W+1}^{T} Σ_{P ∈ C} d_corrected(U, P, T)
```

**Population-normalized**:
```
D_norm(U, C) = D_raw(U, C) / population(U)
```

**National index** (used in Cold-start, Node2Vec φ(U)):
```
DI_national(U, C) = D_norm(U, C) / mean_{all U'} D_norm(U', C)
```

**District index** (used for spatial smoothing):
```
DI_district(U, C) = D_norm(U, C) / mean_{U' ∈ District(U)} D_norm(U', C)
```

```python
def compute_demand_indices(upazila_ids: list[str],
                            product_ids: list[str],
                            d_corrected: dict,     # (U, P, period) → float
                            populations: dict,      # U → int
                            period: int,
                            window: int = 12) -> tuple[dict, dict]:
    """Compute national and district demand indices."""
    # Aggregate to category level
    # D_raw(U, C) = sum over products in category C
    di_national = {}
    di_district = {}
    
    for uid in upazila_ids:
        for cat in product_categories(product_ids):
            d_sum = sum(
                d_corrected.get((uid, pid, t), 0)
                for pid in products_in_category(cat)
                for t in range(period - window + 1, period + 1)
            )
            d_norm = d_sum / populations[uid]
            di_national[(uid, cat)] = d_norm
    
    # Normalize by national mean
    for cat in set(c for (_, c) in di_national):
        cat_vals = [v for (u, c), v in di_national.items() if c == cat]
        mean_val = np.mean(cat_vals) if cat_vals else 1.0
        for uid in upazila_ids:
            di_national[(uid, cat)] = di_national[(uid, cat)] / max(mean_val, 0.01)
    
    return di_national, di_district
```

### 5.3 Seasonality Profile

```
s_w(U) = (1/3) Σ_{y=1}^{3} [ demand_in_week_w_year_y / average_weekly_demand_year_y ]
```

```python
def compute_seasonal_profile(upazila_id: str, d_corrected: dict,
                              product_ids: list[str],
                              n_weeks: int = 52) -> np.ndarray:
    """52-week seasonal profile: ratio of week demand to annual average."""
    weekly_demand = np.zeros(n_weeks)
    weekly_count = np.zeros(n_weeks)
    
    for pid in product_ids:
        for (u, p, t), val in d_corrected.items():
            if u == upazila_id and p == pid and t < n_weeks * 3:
                week = t % n_weeks
                weekly_demand[week] += val
                weekly_count[week] += 1
    
    # Avoid division by zero
    weekly_avg = np.divide(weekly_demand, weekly_count,
                          out=np.zeros_like(weekly_demand),
                          where=weekly_count > 0)
    annual_avg = np.mean(weekly_avg) if np.mean(weekly_avg) > 0 else 1.0
    
    return weekly_avg / annual_avg
```

### 5.4 Feature Lag Construction (Leakage-Proof)

```python
def build_feature_row(period: int, d_corrected: dict,
                       upazila_features: dict, product_features: dict,
                       agent_features: dict, event_features: dict,
                       graph_features: dict) -> dict:
    """Build a single feature row for (U, P, period).
    
    CRITICAL: Agent features use period-1, not period.
    """
    row = {}
    
    # ── Time series features (leakage-proof) ──
    row["f_ts_lag_1"] = d_corrected.get((U, P, period - 1), 0)
    row["f_ts_lag_2"] = d_corrected.get((U, P, period - 2), 0)
    row["f_ts_lag_4"] = d_corrected.get((U, P, period - 4), 0)
    row["f_ts_lag_8"] = d_corrected.get((U, P, period - 8), 0)
    row["f_ts_lag_12"] = d_corrected.get((U, P, period - 12), 0)
    row["f_ts_lag_52"] = d_corrected.get((U, P, period - 52), 0)
    
    lags = [row["f_ts_lag_1"], row["f_ts_lag_2"],
            row["f_ts_lag_4"], row["f_ts_lag_8"],
            row["f_ts_lag_12"]]
    row["f_ts_roll_mean_4"] = np.mean(lags[:4])
    row["f_ts_roll_mean_12"] = np.mean(lags)
    row["f_ts_roll_std_4"] = np.std(lags[:4])
    row["f_ts_roll_std_12"] = np.std(lags)
    row["f_ts_yoy_ratio"] = (row["f_ts_lag_1"] / max(row["f_ts_lag_52"], 1) 
                              if row["f_ts_lag_52"] > 0 else 1.0)
    
    # OLS slope (simplified)
    xs = np.array([1, 2, 4, 8, 12])
    ys = np.array([row["f_ts_lag_1"], row["f_ts_lag_2"],
                   row["f_ts_lag_4"], row["f_ts_lag_8"],
                   row["f_ts_lag_12"]])
    if np.std(xs) > 0 and np.std(ys) > 0:
        row["f_ts_trend_slope"] = np.corrcoef(xs, ys)[0, 1] * np.std(ys) / np.std(xs)
    else:
        row["f_ts_trend_slope"] = 0.0
    
    # ── Agent signals: NOT in feature store ──
    # Agent signals drive a post-model trust-weighted adjustment (Δ_agent).
    # No f_agent_* columns in LightGBM. See ARCHITECTURE.md §5.
    
    # ── Event features (already lag-safe — computed before period starts) ──
    ef = event_features.get((U, P, period), {})
    for key, val in ef.items():
        row[f"f_holiday_{key}"] = val
    
    # ── Upazila features (static, no leakage) ──
    uf = upazila_features.get(U, {})
    for key, val in uf.items():
        row[f"f_upz_{key}"] = val
    
    # ── Product features (no leakage) ──
    pf = product_features.get(P, {})
    for key, val in pf.items():
        row[f"f_prd_{key}"] = val
    
    # ── Graph features (static, no leakage) ──
    gf = graph_features.get((U, P), {})
    for key, val in gf.items():
        row[f"f_graph_{key}"] = val
    
    # ── Calendar features ──
    week = period % 52
    month = (period % 52) // 4 + 1
    row["f_cal_week_of_year"] = week
    row["f_cal_month"] = month
    row["f_cal_is_monsoon"] = 1 if 6 <= month <= 10 else 0
    row["f_cal_is_cyclone_season"] = 1 if 5 <= month <= 11 else 0
    
    row["f_ts_obs_count"] = get_obs_count(U, P, period)
    
    return row
```

---

## 6. LightGBM Training & Inference

### 6.1 Training

```python
import lightgbm as lgb
import numpy as np
from sklearn.model_selection import TimeSeriesSplit

def train_lightgbm(X: pd.DataFrame, y: np.ndarray,
                    feature_names: list[str],
                    categorical_features: list[str]) -> dict:
    """Train LightGBM P50 model with TimeSeries CV."""
    
    tscv = TimeSeriesSplit(n_splits=3)
    best_models = []
    best_scores = []
    
    for train_idx, val_idx in tscv.split(X):
        X_train, X_val = X.iloc[train_idx], X.iloc[val_idx]
        y_train, y_val = y[train_idx], y[val_idx]
        
        train_data = lgb.Dataset(
            X_train, y_train,
            feature_name=feature_names,
            categorical_feature=categorical_features
        )
        val_data = lgb.Dataset(
            X_val, y_val,
            feature_name=feature_names,
            categorical_feature=categorical_features,
            reference=train_data
        )
        
        params = {
            "objective": "regression_l1",
            "metric": "mae",
            "n_estimators": 700,
            "learning_rate": 0.04,
            "num_leaves": 31,
            "min_child_samples": 20,
            "subsample": 0.8,
            "colsample_bytree": 0.7,
            "reg_alpha": 0.1,
            "reg_lambda": 0.4,
            "verbosity": -1,
        }
        
        model = lgb.train(
            params,
            train_data,
            valid_sets=[val_data],
            callbacks=[lgb.early_stopping(10), lgb.log_evaluation(0)]
        )
        
        best_models.append(model)
        best_scores.append(model.best_score["valid_0"]["l1"])
    
    # Retrain on full data
    full_data = lgb.Dataset(
        X, y,
        feature_name=feature_names,
        categorical_feature=categorical_features
    )
    
    final_model = lgb.train(
        params,
        full_data,
        num_boost_round=max(m.best_iteration for m in best_models),
    )
    
    # Feature importance by group
    importance = dict(zip(feature_names, final_model.feature_importances_))
    group_importance = defaultdict(float)
    for fname, imp in importance.items():
        group = fname.split("_")[1]
        group_importance[group] += imp
    total = sum(group_importance.values())
    group_importance = {k: v / total * 100 for k, v in group_importance.items()}
    
    # Leakage check: if f_agent > f_ts, alert
    if group_importance.get("agent", 0) > group_importance.get("ts", 0):
        logger.warning("Agent feature importance exceeds time series — check for leakage")
    
    return {
        "model": final_model,
        "cv_scores": best_scores,
        "cv_mae_mean": np.mean(best_scores),
        "best_iteration": final_model.best_iteration,
        "group_importance": group_importance,
    }
```

### 6.2 Inference

```python
def predict_quantiles(model: lgb.Booster, X_row: pd.DataFrame,
                       product_cv: float, obs_count: int) -> dict:
    """Predict P50, derive P75 and P90 with cold-start penalty."""
    
    F_P50 = max(model.predict(X_row)[0], 10.0)
    
    # Cold-start penalty: widen intervals for new upazilas
    cold_penalty = max(0, 1 - obs_count / 52)
    effective_cv = product_cv * (1 + cold_penalty)
    
    F_P75 = F_P50 * (1 + effective_cv)
    F_P90 = F_P50 * (1 + 1.5 * effective_cv)
    IW = (F_P90 - F_P50) / F_P50
    
    return {
        "F_P50": F_P50,
        "F_P75": F_P75,
        "F_P90": F_P90,
        "IW": IW,
    }


def compute_qstar_allocation(product_id: str, qstar_params: dict) -> float:
    """Newsvendor critical ratio: allocation = P75 given 3:1 cost ratio."""
    # Default: P75
    return qstar_params.get(product_id, {}).get("safety_factor", 0.75)
```

### 6.3 SHAP Decomposition

```python
import shap

def compute_shap_decomposition(model: lgb.Booster,
                                 X_row: pd.DataFrame,
                                 background: pd.DataFrame,
                                 feature_names: list[str]) -> dict[str, float]:
    """Compute SHAP decomposition grouped by feature prefix."""
    
    explainer = shap.TreeExplainer(
        model,
        feature_perturbation="interventional",
        data=background
    )
    shap_values = explainer.shap_values(X_row)[0]
    
    # Group by feature prefix
    groups = defaultdict(float)
    for name, val in zip(feature_names, shap_values):
        prefix = name.split("_")[1]  # f_ts_lag_1 → "ts"
        if prefix in ("weather", "supply", "economic", "social"):
            prefix = "event"
        groups[prefix] += val
    
    baseline = explainer.expected_value
    
    return {
        "baseline": float(baseline),
        "ts": groups.get("ts", 0),
        "upazila": groups.get("upz", 0),
        "holiday": groups.get("holiday", 0),
        "event": groups.get("event", 0),
        "agent": groups.get("agent", 0),
        "affinity": groups.get("graph", 0),
        "calendar": groups.get("cal", 0),
    }
    # Guarantee: sum of all components = predict(X_row)
```

---

## 7. Agent Feature Pipeline

### 7.1 Signal Bias Correction

```python
def bias_correct_request(raw_qty: float, bias: float) -> float:
    """Correct a reseller's raw request by their historical bias.
    
    bias = 0.12 means the reseller over-requests by 12% on average.
    Correction: raw / (1 + bias)
    """
    return max(0.0, raw_qty / (1 + bias))


def update_signal_bias(requested_qty: float, actual_needed: float,
                        old_bias: float, beta: float = 0.2) -> float:
    """EMA update of signal bias after actuals arrive.
    
    log_ratio > 0 means reseller over-requested.
    log_ratio < 0 means reseller under-requested.
    Clamped to [-1.0, 1.0] to prevent single-event oscillation.
    """
    if actual_needed <= 0:
        return old_bias
    
    log_ratio = max(min(log(requested_qty / actual_needed), 1.0), -1.0)
    old_bias_log = log(1 + max(old_bias, -0.5))
    new_bias_log = beta * log_ratio + (1 - beta) * old_bias_log
    
    return exp(new_bias_log) - 1
```

### 7.2 Outlier Exclusion

```python
def filter_outliers(signals: list[Signal], forecast_p50: float,
                     n_total_resellers: int) -> list[Signal]:
    """Exclude extreme signals using 3×IQR + absolute cap."""
    qtys = np.array([s.requested_qty for s in signals])
    q1, q3 = np.percentile(qtys, [25, 75])
    iqr = q3 - q1
    lower = q1 - 3.0 * iqr
    upper = q3 + 3.0 * iqr
    median_share = forecast_p50 / max(n_total_resellers, 1)
    abs_upper = 4.0 * median_share
    
    filtered = []
    for s, q in zip(signals, qtys):
        if lower <= q <= upper and q <= abs_upper:
            filtered.append(s)
    
    return filtered
```

### 7.3 Upazila-Level Aggregation

```python
def aggregate_agent_features(signals: list[Signal],
                              n_total: int,
                              historical_baseline: float,
                              forecast_p50: float) -> dict:
    """Aggregate filtered, bias-corrected signals to upazila features."""
    if not signals:
        return zero_agent_features()
    
    qtys = np.array([bias_correct_request(s.requested_qty, s.signal_bias)
                     for s in signals])
    doc = np.array([s.current_stock / max(s.sales_rate, 0.01)
                    for s in signals])
    
    total = qtys.sum()
    participation = len(signals) / max(n_total, 1)
    extrapolated = total / max(participation, 0.01)
    surge_ratio = extrapolated / max(historical_baseline, 1.0)
    cv = std(qtys) / max(mean(qtys), 1.0)
    
    return {
        "participation_rate": participation,
        "n_signals": len(signals),
        "requested_qty_total": extrapolated,
        "requested_qty_mean": mean(qtys),
        "requested_qty_cv": min(cv, 10.0),
        "surplus_qty_total": sum(s.surplus_qty for s in signals),
        "surplus_reporters": sum(1 for s in signals if s.surplus_qty > 0),
        "mean_days_of_cover": mean(doc),
        "fraction_below_3day": mean(doc < 3),
        "fraction_stockout": mean(doc < 0.5),
        "mean_confidence": mean([CONF_MAP[s.confidence] for s in signals]),
        "surge_ratio": surge_ratio,
        "surge_coherence": 1.0 - min(cv, 1.0),
    }
```

---

## 8. Event Feature Pipeline

### 8.1 Historical Reference Computation

```python
def compute_reference_effects(historical_events: list[HistoricalEvent],
                               category: str,
                               upazila_tier: str,
                               current_year: int = 2025) -> dict:
    """Weighted average of historical event effects.
    
    Weights: data_quality × exp(-0.2 × years_ago)
    Returns mean, std, lead/lag profile, and tier modifier.
    """
    if not historical_events:
        return {"mean_log_effect": 0.0, "std_log_effect": 1.0,
                "lead_lag_profile": {}, "tier_modifier": 1.0}
    
    weights = []
    effects = []
    for ev in historical_events:
        years_ago = max(current_year - int(ev.start_date[:4]), 0)
        w = ev.data_quality * exp(-0.2 * years_ago)
        weights.append(w)
        effects.append(ev.effects.get(category, 0.0))
    
    weights = np.array(weights) / sum(weights)
    
    mean_effect = sum(w * e for w, e in zip(weights, effects))
    variance = sum(w * (e - mean_effect)**2 for w, e in zip(weights, effects))
    std_effect = sqrt(variance) if variance > 0 else 0.1
    
    # Lead/lag profile
    all_lags = set()
    for ev in historical_events:
        all_lags |= set(ev.lead_lag_profile.get(category, {}).keys())
    profile = {}
    for lag in all_lags:
        vals = [ev.lead_lag_profile.get(category, {}).get(lag, 0.0)
                for ev in historical_events]
        profile[lag] = sum(w * v for w, v in zip(weights, vals))
    
    # Tier modifier
    mods = [ev.tier_modifiers.get(upazila_tier, {}).get(category, 1.0)
            for ev in historical_events]
    tier_mod = sum(w * m for w, m in zip(weights, mods))
    
    return {
        "mean_log_effect": mean_effect,
        "std_log_effect": std_effect,
        "lead_lag_profile": profile,
        "tier_modifier": tier_mod,
    }
```

### 8.2 Event Feature Generation — CRITICAL GUARD

```python
def generate_event_features(active_event: ActiveEvent,
                             upazila: Upazila,
                             product: Product,
                             period: date,
                             historical_refs: list[HistoricalEvent],
                             groq_client) -> dict:
    """Generate typed event features for one (event, category, tier).
    
    CRITICAL: If historical_refs is empty, return zero features.
    Never call the LLM with unbounded scale factor range.
    """
    category = product.category
    tier = upazila.tier
    
    # ── GUARD: empty historical refs → return zero features ──
    if not historical_refs:
        logger.warning(f"No historical refs for {active_event.subtype} "
                       f"/ {category} / {tier} — returning zero features")
        return null_event_features(active_event.event_type)
    
    ref = compute_reference_effects(historical_refs, category, tier)
    
    # ── LLM scale factor (constrained) ──
    # Only call if we have meaningful data
    if abs(ref["mean_log_effect"]) > 0.01:
        llm_prompt = build_event_feature_prompt(
            active_event, upazila, product, period, ref
        )
        llm_response = groq_client.complete(llm_prompt, temperature=0.0, max_tokens=128)
        scale_factor = parse_llm_scale_factor(llm_response)
        
        # Clamp to [mean - 1.5σ, mean + 1.5σ] / mean
        denom = max(abs(ref["mean_log_effect"]), 0.01)
        lower = 1.0 - 1.5 * ref["std_log_effect"] / denom
        upper = 1.0 + 1.5 * ref["std_log_effect"] / denom
        scale_factor = max(min(scale_factor, upper), lower)
    else:
        scale_factor = 1.0  # near-zero effect: no adjustment needed
    
    raw_effect = ref["mean_log_effect"] * scale_factor
    tiered_effect = raw_effect * ref["tier_modifier"]
    prob_weighted = tiered_effect * active_event.impact_possibility
    
    weeks_offset = (period - active_event.start_date).days // 7
    lag_key = str(max(-2, min(3, weeks_offset)))
    lead_lag = ref["lead_lag_profile"].get(lag_key, 0.0) * active_event.impact_possibility
    
    return {
        f"f_{active_event.event_type}_{active_event.subtype}_effect": prob_weighted,
        f"f_{active_event.event_type}_{active_event.subtype}_lead_lag": lead_lag,
        f"f_{active_event.event_type}_{active_event.subtype}_weeks_to_start": max(0, weeks_offset),
        f"f_{active_event.event_type}_{active_event.subtype}_weeks_since_end": max(0, -weeks_offset),
        f"f_{active_event.event_type}_{active_event.subtype}_uncertainty": ref["std_log_effect"],
        f"f_{active_event.event_type}_{active_event.subtype}_impact_poss": active_event.impact_possibility,
    }
```

### 8.3 LLM Prompt (Constrained)

```python
def build_event_feature_prompt(event, upazila, product, period, ref):
    denom = max(abs(ref["mean_log_effect"]), 0.01)
    lower = 1.0 - 1.5 * ref["std_log_effect"] / denom
    upper = 1.0 + 1.5 * ref["std_log_effect"] / denom
    weeks_to = max(0, (event.start_date - period).days // 7)
    
    return f"""
HISTORICAL REFERENCE ({len(ref['n_historical'])} past events):
  Event type: {event.event_type} / {event.subtype}
  Product category: {product.category}
  Historical mean log-effect: {ref['mean_log_effect']:.3f}
    (= {exp(ref['mean_log_effect']):.2f}x demand change)
  Historical std: {ref['std_log_effect']:.3f}
  Upazila tier modifier: {ref['tier_modifier']:.2f}x
  Weeks to event start: {weeks_to}

CURRENT CONTEXT:
  Upazila: {upazila.name} (tier: {upazila.tier})
  Impact possibility: {event.impact_possibility:.2f}

TASK:
Output a scale_factor that adjusts the historical mean effect.
Allowed range: [{lower:.2f}, {upper:.2f}]
Only deviate from 1.0 if specific contextual reason.
Respond ONLY with JSON:
{{"scale_factor": <float>, "confidence": "<low|medium|high>",
 "reasoning": "<10 words max>"}}
"""
```

---

## 9. Cold-Start Imputation

### 9.1 FAISS Index (In-Memory)

```python
import faiss
import numpy as np

def build_feature_vector(upazila: Upazila, di_national: dict,
                          seasonal_profile: np.ndarray) -> np.ndarray:
    """Build 71-dimensional feature vector φ(U) for FAISS."""
    phi = [
        di_national.get(upazila.id, {}).get("all", 1.0),       # overall DI
        upazila.urban_score,
        log(upazila.population),
        log(upazila.median_income),
        upazila.connectivity_score,
        upazila.local_reseller_count / 100,
    ]
    # 52-week seasonal profile
    phi.extend(seasonal_profile)
    # Cluster one-hot (K=8)
    cluster = upazila.seasonality_cluster
    phi.extend([1.0 if i == cluster else 0.0 for i in range(8)])
    
    return np.array(phi, dtype=np.float32)


def build_faiss_index(upazilas: list[Upazila],
                       di_national: dict,
                       seasonal_profiles: dict) -> tuple[faiss.Index, list[str]]:
    """Build FAISS index over combined Node2Vec + φ(U) embeddings."""
    upazila_ids = []
    embeddings = []
    
    for u in upazilas:
        phi = build_feature_vector(u, di_national, seasonal_profiles.get(u.id, np.zeros(52)))
        z = phi  # or concat with Node2Vec if available
        z = z / (np.linalg.norm(z) + 1e-10)  # L2 normalize
        embeddings.append(z)
        upazila_ids.append(u.id)
    
    dim = len(embeddings[0])
    index = faiss.IndexFlatIP(dim)
    index.add(np.array(embeddings))
    
    return index, upazila_ids
```

### 9.2 Cold-Start TS Feature Imputation

```python
def impute_cold_start_ts(upazila_id: str, product_id: str,
                          period: int, faiss_index, upazila_ids: list[str],
                          upazila_data: dict,
                          seasonal_profiles: dict) -> dict:
    """Impute ts features for a cold upazila from similar warm ones.
    
    Finds K=10 most similar warm upazilas.
    Computes similarity-weighted imputed velocity.
    Scales by target's demand_index and population.
    Uses target's inherited seasonal profile for lag distribution.
    """
    # Get target embedding (compute-on-the-fly for orphans)
    target_data = upazila_data.get(upazila_id)
    if target_data is None:
        return cold_start_fallback()
    
    z_target = target_data["embedding"]
    z_target = z_target / (np.linalg.norm(z_target) + 1e-10)
    
    # Search FAISS
    distances, indices = faiss_index.search(z_target.reshape(1, -1), k=30)
    
    candidates = []
    for idx in indices[0]:
        uid = upazila_ids[idx]
        if uid == upazila_id:
            continue
        edge = upazila_data.get(uid, {}).get("edges", {}).get(product_id)
        obs = upazila_data.get(uid, {}).get("obs_count", 0)
        if edge is not None and obs >= 10:
            sim = float(distances[0][list(indices[0]).index(idx)])
            candidates.append((sim, uid, edge, obs))
        if len(candidates) >= 10:
            break
    
    if not candidates:
        return cold_start_fallback()
    
    weights = np.array([c[0] for c in candidates])
    weights = weights / weights.sum()
    
    target_di = target_data.get("demand_index", 1.0)
    target_pop = target_data.get("population", 100000)
    
    imputed_velocity = 0.0
    for w, (_, uid, edge, _) in enumerate(candidates):
        d = upazila_data[uid]
        scaled = edge.base_velocity * (target_di / d["demand_index"]) \
                                      * (target_pop / d["population"])
        imputed_velocity += weights[w] * scaled
    
    seasonal_profile = seasonal_profiles.get(upazila_id,
                                             seasonal_profiles.get(
                                                 candidates[0][1],
                                                 np.ones(52)))
    
    def week_of(p):
        return p % 52
    
    return {
        "f_ts_lag_1": imputed_velocity * seasonal_profile[week_of(period - 1)],
        "f_ts_lag_2": imputed_velocity * seasonal_profile[week_of(period - 2)],
        "f_ts_lag_4": imputed_velocity * seasonal_profile[week_of(period - 4)],
        "f_ts_lag_8": imputed_velocity * seasonal_profile[week_of(period - 8)],
        "f_ts_lag_12": imputed_velocity * seasonal_profile[week_of(period - 12)],
        "f_ts_lag_52": imputed_velocity,
        "f_ts_roll_mean_4": imputed_velocity,
        "f_ts_roll_mean_12": imputed_velocity,
        "f_ts_roll_std_4": imputed_velocity * 0.3,
        "f_ts_roll_std_12": imputed_velocity * 0.3,
        "f_ts_yoy_ratio": 1.0,
        "f_ts_trend_slope": 0.0,
        "f_ts_obs_count": 0,          # CRITICAL: model knows these are imputed
    }


def cold_start_fallback() -> dict:
    """Fallback when no similar upazila found (orphan or frozen)."""
    return {
        "f_ts_lag_1": 500, "f_ts_lag_2": 500,
        "f_ts_lag_4": 500, "f_ts_lag_8": 500,
        "f_ts_lag_12": 500, "f_ts_lag_52": 500,
        "f_ts_roll_mean_4": 500, "f_ts_roll_mean_12": 500,
        "f_ts_roll_std_4": 150, "f_ts_roll_std_12": 150,
        "f_ts_yoy_ratio": 1.0, "f_ts_trend_slope": 0.0,
        "f_ts_obs_count": 0,
    }
```

---

## 10. Feedback Loop

### 10.1 Agent Accuracy Tracking

```python
def compute_agent_accuracy(estimated_total: float, actual_demand: float) -> float:
    """How accurate was the agent's aggregate estimate?
    1.0 = perfect, 0.0 = completely wrong, 0.5 = neutral/no signal.
    """
    if estimated_total <= 0 or actual_demand <= 0:
        return 0.5
    error = min(abs(estimated_total - actual_demand) / actual_demand, 1.0)
    return 1.0 - error


def update_trust_score(upazila_id: str, period: int,
                        actual_demand: float,
                        agent_signals: dict):
    """Compute accuracy and update trust_score EMA for post-model adjustment."""
    estimated = agent_signals.get("requested_qty_total", 0) or 0
    actual = max(actual_demand, 0.01)
    accuracy = 1.0 - min(abs(estimated - actual) / actual, 1.0)
    
    # EMA update
    old_trust = get_trust_score(upazila_id)
    new_trust = 0.3 * accuracy + 0.7 * old_trust
    set_trust_score(upazila_id, new_trust)
    new = 0.2 * accuracy + 0.8 * old
    set_signal_reliability(upazila_id, new)
```

### 10.2 STOCKED_AT Velocity Update (Welford)

```python
def update_velocity(edge: dict, actual_demand: float, beta: float = 2/9):
    """Welford online update for STOCKED_AT edge velocity.
    
    Args:
        edge: {'base_velocity': float, 'velocity_M2': float, 'obs_count': int}
        actual_demand: observed d_corrected for this period
        beta: EMA weight (2/(window+1)), default 2/9 ~ window=8
    """
    old_mean = edge["base_velocity"]
    old_M2 = edge["velocity_M2"]
    n = edge["obs_count"]
    
    # EMA update for mean
    new_mean = beta * actual_demand + (1 - beta) * old_mean
    
    # Welford M2 update
    delta = actual_demand - old_mean
    new_n = n + 1
    new_M2 = old_M2 + delta * (actual_demand - new_mean)
    
    cv = sqrt(new_M2 / max(new_n - 1, 1)) / abs(new_mean) if \
         new_n > 1 and abs(new_mean) > 0.01 else 0.0
    
    return new_mean, new_M2, new_n, cv
```

### 10.3 HistoricalEvent Update Post-Event

```python
def update_historical_event(event_id: str, category: str,
                             actual_log_effect: float,
                             graph_db, n_obs: int, quality: float):
    """Update HistoricalEvent with observed effect after event completes.
    
    Weighted average: new_effect = (n_old × old_effect + 1 × new) / (n_old + 1)
    """
    event = graph_db.get_historical_event(event_id)
    old_effect = event.effects.get(category, 0.0)
    n_old = event.n_upazilas_observed
    
    updated_effect = (n_old * old_effect + actual_log_effect) / (n_old + 1)
    
    graph_db.update_historical_event_effect(
        event_id, category, updated_effect
    )
    graph_db.increment_n_upazilas_observed(event_id)
    graph_db.update_data_quality(event_id, quality)
```

### 10.4 Adaptive q* Calibration (Quarterly)

```python
def recalibrate_qstar(demand_forecasts: pd.DataFrame,
                       actuals: pd.DataFrame,
                       stockout_events: pd.DataFrame) -> dict:
    """Recompute q* based on observed stockout rate vs target.
    
    If stockout rate > 5% target, increase q* (more conservative allocation).
    If surplus rate > 10% (allocation > demand by 20%+), decrease q*.
    """
    for product_id in demand_forecasts.product_id.unique():
        fcast = demand_forecasts[demand_forecasts.product_id == product_id]
        act = actuals[actuals.product_id == product_id]
        
        merged = fcast.merge(act, on=["upazila_id", "period"])
        stockout_rate = (merged["actual"] > merged["F_P75"]).mean()
        surplus_rate = (merged["F_P75"] > merged["actual"] * 1.2).mean()
        
        current_q = get_current_qstar(product_id)
        
        if stockout_rate > 0.05 and current_q < 0.90:
            new_q = min(current_q + 0.02, 0.90)
        elif surplus_rate > 0.10 and current_q > 0.60:
            new_q = max(current_q - 0.02, 0.60)
        else:
            new_q = current_q
        
        set_current_qstar(product_id, new_q)
```

---

## 11. System Design Principles

### 11.1 Ten Invariants (Never Violate)

1. **No lookahead in agent signals**: Agent signals for period T are collected before T starts. The post-model adjustment uses only signals from `[T-7, T)`.

2. **Censored demand imputation runs before all feature computation**: Never train on `d_observed`. Always train on `d_corrected`.

3. **LightGBM is the only model that produces demand forecasts**: No post-hoc overrides, no blending with LLM output, no "multiplier" applied after the fact.

4. **Event features are typed and separate**: Never collapse holiday + weather + supply into one scalar. LightGBM learns their relative importances from data.

5. **Effect sizes come from EventHistory graph**: LLM can scale within ±1.5σ of historical mean. It cannot invent a new effect size.

6. **All feature columns have null-safe defaults**: When no event is active, event features are `0.0` (not NULL). LightGBM cannot handle NaN without imputation.

7. **Agent features are inputs, not overrides**: The model's output is final. The agent helps resellers make better decisions, and its aggregate signals feed the model as features.

8. **SHAP attribution is the decomposition**: The six-component forecast breakdown comes from SHAP values grouped by feature prefix, not from any external computation.

9. **q* = P75 is the allocation quantity**: Not P50. The model derives P75 from P50 using empirical error CV. Reviewed quarterly against observed stockout rate.

10. **Cold-start upazilas get `f_ts_obs_count = 0`**: The model must see this so it can learn to discount imputed lag features relative to agent and event features in those rows.

### 11.2 Graceful Degradation Chain

```
Neo4j down ──→ Graph features = 0, event features = LLM-only (no historical refs)
                     ↓
            ──→ Cold-start: no neighborhood → fallback to category prior
                     ↓
            ──→ Feature row still valid (ts, upz, prd, agent, cal work)

Groq API down ──→ Event features = 0 (no LLM call)
                      ↓
             ──→ Agent features still work (no LLM needed for aggregation)
                      ↓
             ──→ Forecast relies on ts + agent + graph (no event context)
                      ↓
             ──→ Circuit breaker: 5 failures → 30s OPEN → HALF-OPEN → CLOSE

PostgreSQL down ──→ No forecasts possible — all outputs depend on demand_forecasts
                        ↓
               ──→ System must be healthy before running inference

Redis down ──→ GraphRAG cache miss → query Neo4j directly (slower)
                  ↓
         ──→ Agent STM lost → fresh conversation with reseller
                  ↓
         ──→ System still works, degraded performance

All model versions corrupt ──→ Historical average per (U,P) as fallback
                                  ↓
                         ──→ obs_count still tracked; intervals widen
```

### 11.3 Monitoring Alerts

| Metric | Threshold | Action |
|---|---|---|
| Agent feature importance > ts | Δ > 5% | Check for leakage in training pipeline |
| Event feature importance > 30% | Single event type | Review EventHistory data quality |
| Cold-start predictions > 10% of total | Daily count | FAISS refresh may be stale |
| Stockout rate > 5% | Rolling 4 weeks | Recalibrate q* |
| Agent participation < 20% for 3+ days | Rolling | Check Groq circuit breaker |
| Feature store null rate > 1% | Per column | Check pipeline for missing data |
| Neo4j query latency > 2s | P99 | Check GC pauses or connection pool |
| Forecast IW > 1.5 | Per target | Flag for manual review |

### 11.4 Performance Budgets

| Operation | Budget | Actual (est.) |
|---|---|---|
| Feature construction (1 upazila) | 50ms | ~10ms |
| LightGBM predict (1 upazila × 20 products) | 50ms | ~5ms |
| EM imputation (49,500 rows) | 5 min | ~2 min |
| LightGBM training (49,500 rows) | 60 min | ~30 min |
| SHAP explain (49,500 rows) | 5 min | ~30 sec |
| FAISS search (1 query) | 10ms | <1ms |
| Neo4j sub-query (4 queries) | 200ms | ~50ms |
| LLM event feature call | 5s | ~2s |

---

## 12. Failure Modes & Graceful Degradation

| # | Failure | Effect | Degradation |
|---|---|---|---|
| 1 | Neo4j down | No graph features, no EventHistory | Graph features = 0, event features = LLM-only baseline |
| 2 | Groq API down | No event features, no agent LLM | Circuit breaker opens (30s); agent falls back to basic aggregation |
| 3 | PostgreSQL down | System inoperable | Cannot produce forecasts |
| 4 | Redis down | No GraphRAG cache, no STM | Cache miss → query Neo4j; agent STM lost → fresh conversation |
| 5 | LightGBM model stale | Old predictions | Use last known-good version (n_versions kept) |
| 6 | RecSys scores missing | affinity_score = 0 | Graph neighborhood features still work |
| 7 | Feature store stale | Missing ts features | EM imputation fills; BD calendar still applied |
| 8 | All model versions corrupt | No LightGBM predictions | Historical average per (U,P) as fallback |
| 9 | EventHistory empty (new deploy) | No historical refs | Event features = 0 until first events seeded |
| 10 | Agent trust divergence | CUSUM > threshold | Reset to prior mean (0.5) |
| 11 | FAISS index stale | Orphan upazila embeddings | On-the-fly computation + category prior fallback |
| 12 | Pi edge sensor offline | Missing inventory snapshot | Use last known inventory; flag staleness alert |
| 13 | LLM prompt regression | Malformed scale factor | Catch parse error → return 1.0 (neutral) |
| 14 | Quantile crossing | F_P75 < F_P50 | Clamp: F_P75 = max(F_P50 * 1.05, F_P75) |
| 15 | Agent feedback oscillation | Surge ratio self-reinforcing | lag1_accuracy naturally breaks cycle; monitor cross-correlation |
