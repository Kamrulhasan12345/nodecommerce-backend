# ARCHITECTURE.md — Demand Forecasting System

Full technical reference for the system design. Read alongside `CLAUDE.md`.
Last updated: June 2026.

---

## System overview

A Bangladesh-wide demand forecasting and supply matchmaking platform.
Sellers (nodes) at upazila level submit demand signals; the system forecasts
what stock they need, adjusts forecasts with LLM agents reacting to real-world
events, then routes fulfillment through an Ant Colony Optimisation engine.

**Two orchestration tracks exist in this codebase:**
- **Standard track:** cron jobs + (eventually) Airflow DAGs. This is the primary track.
- **UiPath track:** UiPath Orchestrator replaces cron/Airflow as the scheduler, calling the
  same Python services via REST. Stubs exist in `packages/pipeline/src/pipeline/airflow/`.
  Not implemented yet — build the standard track first.

---

## Geography and node hierarchy

```
Bangladesh
└── 8 Divisions
    └── 64 Districts          ← macro forecast granularity
        └── ~495 Upazilas     ← local forecast granularity (one model each)
            └── Nodes         ← individual sellers / warehouses / distribution points
```

- **Global node:** the entire Bangladesh network — used for cross-district coordination in ACO
- **District node (64):** unit for the macro XGBoost model and central multipliers
- **Upazila node (~495):** unit for individual LightGBM local models
- Each upazila has neighbor edges to adjacent upazilas in Neo4j (`kg_neighbor_edges` table)

---

## High-level data flow

```
Raw Sources
  │
  ▼
Feature Store  ←─────────────  RecSys (LightFM affinity scores)
  │                                        │
  ├──► Macro Feature Engineering           │
  │         └──► Macro XGBoost ──► macro_forecasts
  │                                        │
  └──► Local Feature Engineering ◄─────────┘
            └──► Local LightGBM (×495) ──► local_forecasts
                        │
                        ▼
              Agentic & LLM Layer
              ├── Local Seller Agent  ──► adjusted_local_forecasts (LF_adj)
              └── Central Research Agent ──► central_multipliers (CM)
                        │
                        ▼
                 Hybrid Merge
              w_local*LF_adj + w_macro*(MF×CM) + w_neighbor*NT
                        │
                        ▼
                 demand_forecasts
                        │
                        ▼
              Local Agent Fast-Path Router
              ├── Trivial  ──► Auto-fulfillment
              ├── Critical ──► HITL escalation
              └── Complex  ──► ACO Coordinator
                                    │
                                    ▼
                             Inventory Execution
                             └──► Feedback loop (reliability, pheromones)
```

---

## Infrastructure

### Primary server
Oracle Cloud Free ARM VM (4 vCPU, 24GB RAM) or Hetzner CAX11 (~€4/mo, 2 vCPU, 4GB RAM).
All services run via **Docker Compose** — no Kubernetes.

### Services (docker-compose.yml)
| Container | Image | Port | Purpose |
|---|---|---|---|
| `postgres` | postgres:16-alpine | 5432 | Primary database — all ERD tables |
| `redis` | redis:7-alpine | 6379 | Online feature cache + API response cache + agent STM |
| `neo4j` | neo4j:5-community | 7687 (bolt), 7474 (browser) | Knowledge graphs (SKG + EKG) |
| `api` | custom build | 8000 | FastAPI service |
| `agent` | custom build | internal | LangGraph agent processes |
| `prometheus` | prom/prometheus | 9090 | Metrics scraping |
| `grafana` | grafana/grafana | 3000 | Dashboards + alerts |

### Raspberry Pi Zero 2 W
Edge inventory sensor only. Runs a standalone FastAPI app (`infra/pi_edge/`).
**Not** a uv workspace member — uses plain `requirements.txt` because 512MB RAM.

Responsibilities:
- Reads local stock count
- Buffers in SQLite (`inventory_state`)
- Pushes to central API every 15 minutes via cron

Cannot run: model training, LLM calls, Neo4j, or any heavy dependency.

---

## Database schema — 6 layers

Full ERD is in `infra/postgres/`. ORM models in `packages/core/src/core/models/`.

### Layer 1 — Raw business data (`layer1_raw.py`)

| Table | Key columns | Notes |
|---|---|---|
| `transactions` | `txn_id`, `seller_node_id`, `buyer_node_id`, `product_id`, `quantity`, `unit_price`, `txn_date` | Primary interaction signal for RecSys and feature engineering |
| `behavioral_events` | `event_id`, `user_id`, `node_id`, `product_id`, `action`, `event_date` | Clickstream / app events — secondary RecSys signal |
| `external_events` | `event_id`, `source_url`, `title`, `content`, `event_type`, `affected_nodes[]`, `start_date`, `end_date` | Raw scraped events, linked to EKG |
| `nodes` | `node_id`, `name`, `node_type`, `city`, `district`, `location` (geometry), `capacity` | All sellers, warehouses, distribution points |
| `products` | `product_id`, `name`, `category`, `base_price`, `holding_cost` | Product catalog |
| `delivery_costs` | `from_node_id`, `to_node_id`, `cost_per_unit`, `avg_days`, `distance_km` | ACO cost matrix inputs |
| `inventory_state` | `node_id`, `product_id`, `current_stock`, `last_updated` | Updated by ACO execution and Pi edge sync. Single source of truth for stock. |
| `rejection_log` | `node_id`, `path_id`, `reason_code`, `qty_rejected` | ACO offer rejections — feeds reliability scoring |

### Layer 2 — Forecasting derived tables (`layer2_forecasting.py`)

| Table | Key columns | Notes |
|---|---|---|
| `feature_store` | `node_id`, `product_id`, `date`, `features` (jsonb) | Denormalised daily features — point-in-time joins, daily backfill |
| `recsys_scores` | `node_id`, `product_id`, `score_date`, `affinity_score` | LightFM output, written weekly |
| `macro_forecasts` | `district_id`, `product_id`, `forecast_date`, `p90_macro` | Single macro XGBoost model output |
| `local_models` | `node_id`, `product_id`, `model_artifacts` (jsonb), `last_trained`, `mae_local` | MLflow artifact refs per upazila |
| `local_forecasts` | `node_id`, `product_id`, `forecast_date`, `p90_local`, `confidence` | Per-upazila LightGBM output |
| `neighbor_trends` | `node_id`, `district_id`, `avg_p90_trend_7d` | Avg change last 7d on LF_adj residuals |
| `hybrid_weights` | `node_id`, `product_id`, `w_local`, `w_neighbor`, `w_macro` | Reliability-based, Optuna-tuned |
| `demand_forecasts` | `forecast_id`, `node_id`, `product_id`, `horizon_days`, `forecast_date`, `p90_final`, `reconciled` | Final output table. Fed into ACO and API. |
| `adjusted_local_forecasts` | `node_id`, `product_id`, `p90_local_base`, `residual_signal`, `p90_local_adj`, `macro_collision_checked` | LF + agent residual. `macro_collision_checked` prevents double-counting. |

### Layer 3 — Knowledge graphs relational tables (`layer3_kg.py`)

These tables mirror the Neo4j graph for auditability and SQL joins.
Source of truth is Neo4j for graph traversal; Postgres for reporting.

| Table | Purpose |
|---|---|
| `kg_embeddings` | Vector embeddings for nodes and products (sentence-transformers) |
| `kg_neighbor_edges` | Upazila-to-upazila adjacency with distance |
| `kg_affinity_edges` | RecSys affinity scores as edges (mirrors Neo4j AFFINITY rel) |
| `kg_past_signals` | Historical approved multipliers per node/product |
| `kg_seasonal_patterns` | Detected seasonal cycles per node/product |
| `kg_intents` | Time-bounded seller intent nodes (`valid_from`, `valid_to`, `status`) |
| `kg_event_nodes` | Extracted events from Central Research Agent |
| `kg_region_clusters` | District → upazila → node cluster mappings |
| `kg_event_product_links` | Which events impact which products and by how much |
| `kg_impact_history` | Historical observed multipliers from past events |

### Layer 4 — Local agentic signals (`layer4_agentic.py`)

| Table | Key columns | Notes |
|---|---|---|
| `seller_requests` | `request_id`, `node_id`, `raw_input`, `parsed_sku`, `parsed_qty`, `valid_from`, `valid_to` | Ingestion of seller chat/form/voice input |
| `local_signals` | `signal_id`, `request_id`, `proposed_multiplier`, `approved_multiplier`, `guardrail_status` | Local agent output before/after guardrails |
| `local_guardrail_logs` | `signal_id`, `check_type`, `result`, `cap_applied` | Audit trail for every guardrail check |
| `hitl_escalations` | `escalation_id`, `queue_id`, `reason_code`, `approval_status`, `approved_by`, `approved_qty` | Human-in-the-loop decisions |
| `fast_path_log` | `queue_id`, `decision`, `rationale`, `qty_fulfilled` | Auto-fulfill and defer decisions |

### Layer 5 — Central research agent (`layer5_central.py`)

| Table | Key columns | Notes |
|---|---|---|
| `central_findings` | `finding_id`, `source_url`, `content_summary`, `event_type`, `affected_regions[]`, `credibility_score` | Validated scraped events |
| `central_scraper_runs` | `scraper_type`, `items_scraped`, `items_validated` | Scraper run metadata |
| `central_research_runs` | `trigger_type`, `findings_count`, `tokens_used` | Agent run metadata + token tracking |
| `central_multipliers` | `district_id`, `product_id`, `horizon_days`, `multiplier`, `confidence_tier`, `cap_applied` | CM output: 0.5× – 3.0× range |
| `central_spike_detections` | `event_node_id`, `z_score`, `threshold`, `is_spike` | Anomaly detection results |
| `forecast_retriggers` | `spike_id`, `affected_nodes[]`, `affected_products[]`, `processed` | Queue for on-demand inference reruns |

### Layer 6 — ACO and execution (`layer6_aco.py`)

| Table | Key columns | Notes |
|---|---|---|
| `fulfillment_queue` | `queue_id`, `source_type`, `node_id`, `product_id`, `qty_required`, `status`, `priority` | Central queue fed by demand_forecasts and seller_requests |
| `inventory_reservations` | `reservation_id`, `queue_id`, `qty`, `reserved_until`, `status` | Temp holds during matchmaking. Released if ACO rejects. |
| `node_reliability` | `node_id`, `reliability_score`, `rejection_rate_30d`, `fulfillment_rate_30d` | Feeds ACO edge weights |
| `pheromone_trails` | `from_node_id`, `to_node_id`, `trail_strength` | ACO pheromone state — persisted between runs |
| `aco_runs` | `run_id`, `trigger_type`, `params` (jsonb) | |
| `aco_paths` | `path_id`, `run_id`, `nodes_ordered[]`, `total_cost`, `rank` | Top-N paths from each ACO run |
| `aco_execution` | `exec_id`, `path_id`, `node_id`, `qty_assigned`, `status`, `offered_at`, `responded_at` | Individual offer/accept/reject records |
| `margin_settlements` | `exec_id`, `node_id`, `amount_bdt`, `share_pct`, `status` | Financial settlement per execution |
| `delivery_manifests` | `exec_id`, `from_node_id`, `to_node_id`, `qty`, `tracking_number`, `status` | Physical delivery tracking |
| `node_fulfillment_rates` | `node_id`, `rate_30d` | Rolling 30d fulfillment rate — used in hybrid weight calc |

---

## Neo4j knowledge graphs

### SKG — Seller Knowledge Graph
Used by the Local Seller Agent for GraphRAG retrieval.

```cypher
// Nodes
(:SellerNode {node_id, name, district, upazila, node_type})
(:Product {product_id, name, category})
(:Intent {intent_id, qty, valid_from, valid_to, status, rationale})
(:PastSignal {signal_id, multiplier, rationale, approved})
(:SeasonalPattern {cycle_type, cycle_value, month})

// Relationships
(SellerNode)-[:AFFINITY {score, score_date, rank}]->(Product)
(SellerNode)-[:NEIGHBOR {distance_km, edge_type}]->(SellerNode)
(SellerNode)-[:HAS_INTENT]->(Intent)
(Intent)-[:FOR_PRODUCT]->(Product)
(SellerNode)-[:HAS_SIGNAL]->(PastSignal)
(PastSignal)-[:ABOUT]->(Product)
(SellerNode)-[:HAS_PATTERN]->(SeasonalPattern)
(SeasonalPattern)-[:FOR_PRODUCT]->(Product)
```

**GraphRAG retrieval pattern (Local Agent):**
1. Seed: `MATCH (n:SellerNode {node_id: $node_id})`
2. k-NN: find top-K similar nodes by embedding cosine similarity (Neo4j vector index)
3. BFS subgraph: expand 2 hops to collect products, intents, past signals, patterns
4. Rerank results by `affinity.score DESC, signal.created_at DESC`
5. Compress subgraph into LLM context via token optimizer

### EKG — Event Knowledge Graph
Used by the Central Research Agent and macro-collision guardrail.

```cypher
// Nodes
(:EventNode {event_node_id, event_type, severity, confidence, extracted_at})
(:RegionCluster {cluster_id, district_id, geo_hash})
(:ImpactHistory {observed_multiplier, p90_lift, recorded_at})

// Relationships
(EventNode)-[:AFFECTS]->(RegionCluster)
(EventNode)-[:IMPACTS {magnitude, valid_from, valid_to}]->(Product)
(EventNode)-[:HAS_HISTORY]->(ImpactHistory)
(ImpactHistory)-[:FOR_PRODUCT]->(Product)
```

**Macro-collision check** (Local Agent guardrail):
```cypher
MATCH (e:EventNode)-[:AFFECTS]->(r:RegionCluster {district_id: $district_id})
WHERE e.valid_from <= $signal_date <= e.valid_to
  AND EXISTS((e)-[:IMPACTS {product_id: $product_id}]->(:Product))
RETURN e.event_node_id, e.severity, e.confidence
```
If a district + product is already covered by a high-confidence EKG event,
the local agent dampens its residual signal to avoid double-counting.

---

## RecSys — LightFM WARP

### Why LightFM, not Two-Tower
Two-Tower (deep learning) needs GPU, millions of interactions, and complex serving infra.
LightFM WARP (Weighted Approximate-Rank Pairwise) trains on CPU in minutes and produces
equivalent affinity quality at Bangladesh upazila scale. No change needed unless you
exceed ~10M interaction records.

### Training pipeline (`packages/recsys/`)

```
transactions + behavioral_events
        │
        ▼
ghost_demand.py          ← IsolationForest: flag stockout periods
spam_filter.py           ← z-score + rule filter: remove noise
        │
        ▼
dataset.py               ← build LightFM Dataset
                            user features: node_id, district, upazila, node_type, capacity
                            item features: product_id, category, base_price, holding_cost
                            interactions: qty-weighted from clean transactions
        │
        ▼
train.py                 ← fit LightFM(loss='warp', no_components=64)
                            ~5 min on 4-core ARM, weekly retrain
        │
        ▼
predict.py               ← score all (node, product) pairs
        │
        ▼
writer.py                ← upsert recsys_scores (Postgres)
                         ← upsert AFFINITY edges (Neo4j)
```

### How affinity feeds forecasting

**Into macro feature engineering:**
- `avg(affinity_score)` aggregated per `district × product` — one feature column
- `top_n_products_flag`: binary, whether this product is in top-10 affinity for this district

**Into local feature engineering (per upazila):**
- `affinity_score` — raw float feature column
- `affinity_rank` — rank of this product for this node (lower = more affinity)
- `demand_suggestion` — binary: 1 if rank ≤ 5, used to boost cold SKU forecasts

**Cold-start behaviour:**
New nodes and new products get feature-based predictions automatically because
LightFM's side information (user/item feature matrices) handles unseen IDs.
No special cold-start code path needed — just ensure features exist in `nodes` and `products`.

---

## Forecasting pipeline

### Macro model
- **Input:** district-level daily aggregates from `feature_store` + `recsys_scores`
- **Features:** district avg sales, avg affinity, top_n_products_flag, lag-7/14/28,
  rolling mean/std, BD calendar dummies (Eid, Ramadan, Pahela Baishakh, harvest months)
- **Model:** single XGBoost or LightGBM (benchmark both, use better WAPE)
- **Output:** `macro_forecasts` — `(district_id, product_id, forecast_date, p90_macro)`
- **Horizon:** 1, 7, 14, 28 days

### Local models (~495 upazila models)
- **Input:** node-specific time series from `feature_store` + `recsys_scores`
- **Features:** same as macro + `affinity_score`, `affinity_rank`, `demand_suggestion`,
  `neighbor_avg_affinity` (avg affinity of adjacent upazilas for this product)
- **Model:** LightGBM per upazila, trained in parallel via `joblib.Parallel(n_jobs=-1)`
- **Output:** `local_forecasts` — `(node_id, product_id, forecast_date, p90_local, confidence)`
- **Artifacts:** stored in MLflow, referenced in `local_models.model_artifacts` (jsonb with run_id)

### BD calendar features (non-negotiable)
```python
# packages/feature_store/src/feature_store/calendar.py
# These must be engineered as explicit feature columns, not left for the model to infer

FEATURES = [
    "is_ramadan",                  # lunar — shifts ~10 days earlier each year
    "days_to_eid_ul_fitr",         # ramp-up demand signal
    "days_to_eid_ul_adha",
    "is_pahela_baishakh",          # April 14 — Bengali New Year
    "is_boro_harvest",             # May — rice harvest
    "is_aman_harvest",             # November — rice harvest
    "is_aus_harvest",              # August — rice harvest
    "is_national_holiday",
    "day_of_week",
    "month",
    "week_of_year",
]
```

### Hybrid merge formula
```
final_p90 = (w_local  × LF_adj)
          + (w_macro  × MF × CM)
          + (w_neighbor × NT)

where:
  LF_adj    = p90_local_adj from adjusted_local_forecasts
  MF        = p90_macro from macro_forecasts
  CM        = multiplier from central_multipliers (default 1.0 if no event)
  NT        = avg_p90_trend_7d from neighbor_trends
  w_local + w_macro + w_neighbor = 1.0
  weights   = from hybrid_weights table (reliability-based, updated after each actuals reconciliation)
```

---

## Agentic layer

### Local Seller Agent
**Package:** `packages/agents/src/agents/local/`
**Trigger:** POST `/signal` endpoint — seller submits a request
**Framework:** LangGraph `StateGraph`

```
seller_request (chat/form/voice)
        │
ingestion.py     ← parse raw input → SellerRequest schema
                   Whisper for voice, Bengali NLP for entity extraction
        │
graph_rag.py     ← Neo4j BFS from seller_node
                   k-NN embed → subgraph → rerank affinity+recency
                   token optimizer: MMR pruning, KG summary compression
        │
tools.py         ← MCP tools available in ReAct loop:
                   check_inventory(node_id, sku)
                   query_recsys(node_id, k)
                   get_shelf_status(node_id)
                   get_competitor_price(sku)
                   query_macro_coverage(district_id, sku, horizon)
        │
agent.py (ReAct) ← reason → act (tool call) → observe → repeat
                   until signal converges or max_iterations reached
                    LLM: mixtral-8x7b-32768 (Groq free-tier)
        │
guardrails.py    ← spam_filter: LLM classifier on raw_input
                   outlier_check: proposed_multiplier vs z-score of past signals
                   cap: max multiplier = 2.0× local, dampened if macro_collision
                   macro_collision: query EKG for existing coverage
        │
        ├── FAIL → reject + log to local_guardrail_logs, optional re-prompt
        └── PASS → kg_writeback.py → writes Intent node to SKG
                                   → writes local_signals row (approved_multiplier)
                                   → triggers adjusted_local_forecasts recalc
```

### Central Research Agent
**Package:** `packages/agents/src/agents/central/`
**Trigger:** cron every 4h + spike retrigger webhook
**Framework:** LangGraph `StateGraph` with dual memory

```
scraper.py       ← httpx async scrapers:
                   - Daily Star (dailystar.net)
                   - Prothom Alo (prothomalo.com)
                   - BBS (bbs.gov.bd) — Bangladesh Bureau of Statistics
                   - Bangladesh Meteorological Dept (bmd.gov.bd)
                   - Social signals (configurable)
        │
preprocessor.py  ← dedup by URL hash
                   validate: credibility_score via source reputation rules
                   relevance filter: does this affect BD product demand?
                   link to nodes/regions via NER + kg_region_clusters
        │
memory/
  short_term.py  ← Redis: session buffer for current agent run
  long_term.py   ← Postgres central_findings + Neo4j EKG
        │
agent.py (ReAct) ← reason → act → observe until impact_score converges
                   LTM lookup first: has a similar event been seen before?
                   tools.py: search_news, validate_source,
                             check_historical_impact, query_event_product_graph,
                             get_weather_forecast, check_social_trend
        │
spike.py         ← z-score ±3σ on aggregated demand signal from findings
                   if spike: writes central_spike_detections row
                           + writes forecast_retriggers row
                           + POST /internal/retrigger → orchestrator
        │
guardrails.py    ← graduated confidence-based cap:
                   confidence < 0.4 → cap at 1.2×
                   confidence 0.4–0.7 → cap at 2.0×
                   confidence > 0.7 → cap at 3.0×
                   full audit trail in Postgres
        │
kg_writeback.py  ← writes EventNode + IMPACTS edges to EKG
                   writes central_multipliers row
```

### Orchestrator
**File:** `packages/agents/src/agents/orchestrator.py`
- Receives `local_signal` from Local Agent and `central_multiplier` from Central Agent
- Routes spike retrigger to pipeline job trigger (POST Airflow REST API or shell script)
- Fallback: if Central Agent times out, use `CM = 1.0` (neutral multiplier)
- Shared state in LangGraph checkpointer (Redis or Postgres backend)

---

## Local Agent Fast-Path Router

**Package:** `packages/router/`
Every item in `fulfillment_queue` is classified before being sent to ACO.

```
fulfillment_queue item
        │
check_inventory()    ← MCP: real-time stock check
        │
macro_coverage?      ← EKG query: is this district+product already in a CM run?
        │
criticality_filter   ← value > 50,000 BDT
                       OR stockout_risk > 0.8
                       OR node_reliability < 0.7
        │
        ├── TRIVIAL   → local stock ≥ req × 1.2 → auto_fulfill → fast_path_log
        ├── DEFERRED  → macro already covers it → defer to scheduled run → fast_path_log
        ├── CRITICAL  → hitl_escalations → human operator → Action Center
        └── COMPLEX   → fulfillment_queue status = 'aco' → ACO Coordinator
```

**HITL threshold (adjust in `core/config.py`):**
- Order value > 50,000 BDT
- Node reliability score < 0.7
- Stockout risk > 0.8 (calculated from demand_forecasts vs inventory_state)

---

## ACO — Ant Colony Optimisation

**Package:** `packages/aco/`

Two-level ACO: global (district hubs) then local (upazila → seller cascade).

```
fulfillment_queue (status='aco')
        │
coordinator.py       ← async orchestrator, reads queue items
        │
graph_builder.py     ← builds numpy cost matrix from:
                       delivery_costs table
                       node_reliability scores (lower reliability = higher cost)
                       pheromone_trails (higher trail = lower effective cost)
        │
        ├── Global ACO (district hubs first)
        │   engine.py   ← numpy ant walks on district graph
        │                  pheromone update: Δτ = 1/total_cost for successful paths
        │   matchmaking.py ← offer to hub nodes → accept/reject
        │                    accepted → reserve stock (inventory_reservations)
        │
        └── Local ACO (cascade: district → upazila → seller)
            engine.py   ← same algorithm, smaller graph
            matchmaking.py ← offer to seller nodes
                             accepted → aco_execution row
                             rejected → rejection_log row
        │
execution.py         ← commit accepted transfers:
                       write delivery_manifests
                       write margin_settlements
                       UPDATE inventory_state (only place this happens)
        │
feedback.py          ← update node_reliability (rolling 30d)
                       update pheromone_trails (evaporation + deposit)
                       update node_fulfillment_rates
```

**Pheromone evaporation:** applied on every `aco_runs` completion.
`new_trail = (1 - evaporation_rate) * old_trail + Σ(deposits from successful paths)`
Default `evaporation_rate = 0.1` — tune in config.

---

## Pipeline jobs (cron schedule)

All jobs are in `packages/pipeline/src/pipeline/jobs/`.
Each has a `main()` function callable via `uv run <script-name>`.

| Job | Schedule | What it does |
|---|---|---|
| `daily_feature_refresh` | 2:00am daily | Runs full feature_store pipeline, ghost demand detection, writes Redis cache |
| `weekly_recsys_train` | 3:00am Sunday | Retrains LightFM, writes recsys_scores, updates Neo4j affinity edges |
| `weekly_macro_train` | 4:00am Sunday | Retrains macro XGBoost/LightGBM model, logs to MLflow |
| `weekly_local_train` | 5:00am Sunday | Retrains all ~495 local LightGBM models in parallel, logs to MLflow |
| `daily_inference` | 6:00am daily | Runs macro+local predict, neighbor agg, hybrid merge, writes demand_forecasts |
| `daily_central_agent` | 8am, 12pm, 4pm, 8pm | Central Research Agent run — scrape, process, write CM and EKG |
| `on_spike_retrigger` | on-demand (webhook) | Triggered by spike detection — reruns inference for affected nodes/products |

**Airflow DAG stubs** exist in `packages/pipeline/src/pipeline/airflow/` for when
you outgrow cron. Each DAG maps 1:1 to a job file. Migrate one at a time.

---

## API

**Package:** `packages/api/`
**Framework:** FastAPI, fully async, Uvicorn server

### Endpoints

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Liveness check |
| `GET` | `/metrics` | Prometheus metrics |
| `GET` | `/forecast/{node_id}/{product_id}` | Returns demand_forecasts rows. Query params: `horizon` (1/7/14/28), `date`. Redis-cached 1h. |
| `GET` | `/inventory/{node_id}` | Returns inventory_state for node. Redis-cached 15min. |
| `POST` | `/inventory/{node_id}` | Updates inventory_state (Pi edge sync endpoint) |
| `POST` | `/signal` | Ingests seller request → triggers Local Seller Agent async |
| `GET` | `/hitl/queue` | Lists open hitl_escalations |
| `POST` | `/hitl/{escalation_id}/approve` | Approves/rejects HITL item, triggers ACO if approved |
| `POST` | `/aco/trigger` | Manually triggers ACO coordinator for a queue item |
| `GET` | `/aco/run/{run_id}` | Returns ACO run status and paths |
| `POST` | `/internal/retrigger` | Spike retrigger — internal only, not exposed publicly |

### Auth
Bearer token (API key) checked in `packages/api/src/api/deps.py`.
Not OAuth — simple symmetric key for now. Add per-node keys for Pi edge devices.

---

## Monitoring

**Package:** `packages/monitoring/`

### Model accuracy (Evidently)
- MAPE and WAPE per upazila, per product category, district-level rollup
- Drift detection: feature distribution shift vs training data baseline
- Run weekly after actuals are available (`transactions` vs `demand_forecasts`)
- Dashboard: `grafana/dashboards/forecast_accuracy.json`

### Pipeline health (Prometheus + Grafana)
Key metrics exposed by pipeline jobs and API:
```python
# packages/monitoring/src/monitoring/metrics.py
pipeline_job_duration_seconds   # histogram, labels: job_name
pipeline_job_last_success       # gauge, labels: job_name — unix timestamp
forecast_table_rows_written     # counter, labels: model_type (macro/local/hybrid)
recsys_scores_written           # counter
agent_llm_tokens_used           # counter, labels: agent_type
agent_run_duration_seconds      # histogram, labels: agent_type
aco_queue_depth                 # gauge
aco_acceptance_rate             # gauge, labels: level (global/local)
hitl_queue_depth                # gauge
api_request_duration_seconds    # histogram (auto from FastAPI middleware)
```

**Critical alerts** (alert_rules.yml):
- Any pipeline job not completed within 2h of schedule → PagerDuty/email
- `pipeline_job_last_success` stale by > 26h for daily jobs → alert
- MAPE > 30% for any district → warning
- ACO acceptance rate < 0.5 for > 24h → warning
- HITL queue depth > 50 → warning

### Data quality (Great Expectations)
Suites in `packages/monitoring/src/monitoring/data_quality.py`:
- `feature_store`: no nulls in lag features, date continuity check
- `demand_forecasts`: p90_final > 0, no duplicate (node, product, date, horizon)
- `recsys_scores`: affinity_score in [0, 1], all active nodes present
- Run as first step of `daily_inference` job — halt if critical checks fail

---

## Key design decisions and rationale

| Decision | Rationale |
|---|---|
| LightFM over Two-Tower | CPU-only, trains in minutes, handles cold start natively, equivalent quality at this scale |
| Cron over Airflow (phase 1) | Simpler ops, easier to debug, no K8s required. Migrate to Airflow when DAG deps get complex. |
| Docker Compose over K8s | 512MB–24GB single node. No horizontal scaling needed yet. |
| Postgres as primary store | Full ERD is relational. Handles hundreds of GB. Free, self-hosted. |
| Neo4j Community (not cloud) | Graph traversal for GraphRAG needs a real graph DB. Community edition is sufficient. |
| LangGraph over raw LangChain | Explicit state machine is debuggable. LCEL chains are black boxes. |
| Groq API as LLM provider | Fast, free-tier models (Llama 3 / Mixtral) for cost-effective ReAct loops and graph traversal summarization. |
| Hybrid merge (not pure ML) | LLM agent signal and event multipliers are not learnable from historical data. Explicit weighted formula is auditable. |
| `inventory_state` single writer | Only `aco/execution.py` and the Pi edge sync can write inventory. Prevents race conditions. |
| Bengali language in Local Agent | Sellers are Bangladeshi — Whisper + multilingual NER for voice/text input is not optional. |

---

## Glossary

| Term | Meaning |
|---|---|
| **Macro model** | Single XGBoost/LightGBM model trained on district-level aggregates. One model for all 64 districts. |
| **Local model** | LightGBM model per upazila. ~495 models total, trained in parallel. |
| **LF_adj** | Adjusted local forecast: `p90_local + residual_signal` from Local Seller Agent |
| **CM** | Central Multiplier: scaling factor (0.5×–3.0×) output by Central Research Agent |
| **NT** | Neighbor Trend: 7-day rolling average change in adjacent upazila forecasts |
| **Ghost demand** | Suppressed demand during stockout periods — product wanted but unavailable. Detected and imputed before RecSys training. |
| **Macro-collision** | When a Local Agent signal would double-count an event already captured by CM. Checked via EKG query. |
| **SKG** | Seller Knowledge Graph — Neo4j graph of nodes, products, affinity, intents, past signals |
| **EKG** | Event Knowledge Graph — Neo4j graph of real-world events, region impact, product links |
| **GraphRAG** | Graph-based Retrieval-Augmented Generation: BFS subgraph traversal from a seed node to assemble LLM context |
| **HITL** | Human-in-the-Loop: escalation path for high-value or high-risk fulfillment decisions |
| **ACO** | Ant Colony Optimisation: bio-inspired algorithm for finding optimal supply routing paths |
| **Pheromone trail** | ACO memory: strengthened by successful paths, evaporates over time |
| **WARP** | Weighted Approximate-Rank Pairwise: LightFM loss function, optimises for ranking quality |
| **P90** | 90th percentile forecast: the quantity below which 90% of demand outcomes fall — used to avoid stockouts |
| **Retrigger** | On-demand rerun of the inference pipeline triggered by a spike detection event |
