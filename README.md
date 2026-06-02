<div align="center">

# NodeCommerce Backend — Demand Forecasting & Supply Matchmaking System

**Bangladesh-wide demand intelligence platform spanning 64 districts and ~495 upazilas**

[![Python 3.14](https://img.shields.io/badge/python-3.14-blue?logo=python)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.111-009688?logo=fastapi)](https://fastapi.tiangolo.com)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql)](https://postgresql.org)
[![Neo4j](https://img.shields.io/badge/Neo4j-5-008CC1?logo=neo4j)](https://neo4j.com)
[![Redis](https://img.shields.io/badge/Redis-7-DC382D?logo=redis)](https://redis.io)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

</div>

---

## Table of Contents

- [Overview](#overview)
- [Architecture](#architecture)
- [Pipeline Data Flow](#pipeline-data-flow)
- [Tech Stack](#tech-stack)
- [Packages](#packages)
- [Database Schema](#database-schema)
- [API Reference](#api-reference)
- [Hybrid Forecast Model](#hybrid-forecast-model)
- [Agent System](#agent-system)
- [Matchmaking Engine](#matchmaking-engine)
- [Infrastructure](#infrastructure)
- [Getting Started](#getting-started)
- [Development](#development)
- [Testing](#testing)
- [Monitoring](#monitoring)
- [Project Status](#project-status)

---

## Overview

NodeCommerce Backend is a full-stack ML-powered demand forecasting and supply matchmaking system for Bangladesh. It ingests transaction data from thousands of nodes across the country, detects **ghost demand** (sales lost to stockouts), computes rich feature sets incorporating **Bangladeshi calendar events** (Eid, Ramadan, Pahela Baishakh, harvest cycles), and produces **hybrid demand forecasts** at every node-product level.

Forecasts are then enhanced through a **multi-agent LLM system** — a Local Seller Agent that processes individual seller requests via GraphRAG over a Neo4j knowledge graph, and a Central Research Agent that scrapes Bangladeshi news sources and weather data to produce confidence-graduated market multipliers. A **router** classifies fulfillment opportunities into trivial, deferred, critical, or complex paths, and the **Ant Colony Optimization** (ACO) engine solves the last-mile matching and routing problem.

The system runs entirely on self-hosted infrastructure (Oracle Cloud ARM / Hetzner) with no managed cloud ML services.

### Key Capabilities

| Capability | Description |
|---|---|
| **Ghost Demand Detection** | IsolationForest on transaction patterns identifies stockout-masked demand |
| **BD-Specific Calendar** | Ramadan, Eid ul-Fitr, Eid ul-Adha, Pahela Baishakh, 3 harvest cycles |
| **Product Affinity Scoring** | LightFM WARP recommendations per seller-product pair |
| **Hybrid Forecasting** | Macro XGBoost + Local LightGBM + weighted ensemble |
| **LLM Agentic Adjustment** | LangGraph local seller agent + central research agent |
| **GraphRAG Context** | Neo4j knowledge graphs for seller history and event impact |
| **Intelligent Routing** | TRIVIAL / DEFERRED / CRITICAL / COMPLEX classification |
| **ACO Matchmaking** | Ant Colony Optimization for fulfillment routing |
| **Spike Detection** | Real-time z-score anomaly detection on aggregated signals |
| **Bengali Language Support** | Bengali NER and ingestion in local agent pipeline |

---

## Architecture

```
                         ┌─────────────────────────────────────────────┐
                         │                PostgreSQL 16                │
                         │  Layer 1: Raw Business Data                 │
                         │  Layer 2: Forecasting Derived Tables        │
                         │  Layer 3: Knowledge Graph Mirror            │
                         │  Layer 4: Agentic Signals                   │
                         │  Layer 5: Central Research                  │
                         │  Layer 6: ACO & Execution                   │
                         └──────────┬──────────────────────────────────┘
                                    │
              ┌─────────────────────┼─────────────────────┐
              │                     │                     │
              ▼                     ▼                     ▼
     ┌────────────────┐   ┌────────────────┐   ┌──────────────────┐
     │     Redis 7    │   │   Neo4j 5      │   │   MLflow (SQLite)│
     │  Feature Cache │   │  SKG + EKG     │   │  Model Registry  │
     │  Agent STM     │   │  Knowledge     │   │  Experiment Log  │
     └────────────────┘   └────────────────┘   └──────────────────┘
                                    │
                                    ▼
     ┌────────────────────────────────────────────────────────────┐
     │                   Docker Compose (VPS)                     │
     │  ┌──────┐ ┌──────┐ ┌──────┐ ┌──────┐ ┌──────┐ ┌──────┐  │
     │  │ PG   │ │Redis │ │Neo4j │ │ API  │ │Agent │ │Prom/ │  │
     │  │16    │ │ 7    │ │ 5    │ │8000  │ │      │ │Graf  │  │
     │  └──────┘ └──────┘ └──────┘ └──────┘ └──────┘ └──────┘  │
     └────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
     ┌────────────────────────────────────────────────────────────┐
     │                  Raspberry Pi Zero 2 W                     │
     │              (Edge Inventory Sensor Nodes)                 │
     └────────────────────────────────────────────────────────────┘
```

### Six Database Schema Layers

| Layer | Tables | Purpose |
|-------|--------|---------|
| **Layer 1 — Raw Business** | `transactions`, `behavioral_events`, `external_events`, `nodes`, `products`, `delivery_costs`, `inventory_state`, `rejection_log` | All source data from business operations |
| **Layer 2 — Forecasting** | `feature_store`, `recsys_scores`, `macro_forecasts`, `local_models`, `local_forecasts`, `neighbor_trends`, `hybrid_weights`, `demand_forecasts` | Derived ML outputs |
| **Layer 3 — Knowledge Graph** | `kg_embeddings`, `kg_affinity_edges`, `kg_intents`, `kg_past_signals`, `kg_event_nodes`, `kg_region_clusters`, `kg_event_product_links`, `kg_impact_history` | Relational mirror of Neo4j for query performance |
| **Layer 4 — Agentic Signals** | `seller_requests`, `local_signals`, `local_guardrail_logs`, `hitl_escalations`, `fast_path_log` | Local agent outputs |
| **Layer 5 — Central Research** | `central_findings`, `central_scraper_runs`, `central_multipliers`, `central_spike_detections`, `forecast_retriggers` | Central agent outputs |
| **Layer 6 — ACO & Execution** | `fulfillment_queue`, `inventory_reservations`, `node_reliability`, `pheromone_trails`, `aco_runs`, `aco_paths`, `aco_execution`, `margin_settlements`, `delivery_manifests` | Matchmaking & fulfillment execution |

### Neo4j Knowledge Graphs

**SKG (Seller Knowledge Graph):**
```
(SellerNode)-[:AFFINITY {score, score_date}]→(Product)
(SellerNode)-[:NEIGHBOR {distance_km}]→(SellerNode)
(SellerNode)-[:HAS_INTENT]→(Intent {qty, valid_from, valid_to, status})
(SellerNode)-[:HAS_SIGNAL]→(PastSignal {multiplier, rationale, approved})
(SellerNode)-[:HAS_PATTERN]→(SeasonalPattern {cycle_type, cycle_value})
```

**EKG (Event Knowledge Graph):**
```
(EventNode {type, severity, confidence})-[:AFFECTS]→(RegionCluster)
(EventNode)-[:IMPACTS {magnitude, valid_from, valid_to}]→(Product)
(EventNode)-[:HAS_HISTORY]→(ImpactHistory {observed_multiplier, p90_lift})
```

---

## Pipeline Data Flow

```
┌─────────────────────────────────────────────────────────────────────────────┐
│  DAILY FEATURES (uv run daily-features)                                     │
│  ┌──────────┐   ┌───────────────┐   ┌────────────┐   ┌──────────────────┐  │
│  │ Raw Txn  │──>│ Ghost Demand  │──>│ Lag Fts    │──>│ BD Calendar Fts  │  │
│  └──────────┘   └───────────────┘   └────────────┘   └────────┬─────────┘  │
│                                                               ▼            │
│                                                     ┌──────────────────┐  │
│                                                     │  feature_store   │  │
│                                                     │  table (upsert)  │  │
│                                                     └──────────────────┘  │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  WEEKLY RECSYS (uv run weekly-recsys)                                       │
│  ┌──────────┐   ┌────────────┐   ┌────────────┐   ┌──────────────────┐  │
│  │Features  │──>│ LightFM    │──>│ Normalize  │──>│ recsys_scores    │  │
│  │          │   │ WARP 30dim │   │ [0, 1]     │   │ + Neo4j AFFINITY │  │
│  └──────────┘   └────────────┘   └────────────┘   └──────────────────┘  │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  WEEKLY MACRO/LOCAL TRAIN (uv run weekly-macro / weekly-local)              │
│  ┌──────────┐   ┌──────────────────┐   ┌──────────────────────────────┐  │
│  │Features  │──>│ Macro: XGBoost   │──>│ Local: LightGBM × ~495      │  │
│  │          │   │ (district-level) │   │ (parallel via joblib)        │  │
│  └──────────┘   └──────┬───────────┘   └────────┬─────────────────────┘  │
│                        │                         │                         │
│                        ▼                         ▼                         │
│                 ┌────────────────────────────────────────┐                  │
│                 │         MLflow Model Registry          │                  │
│                 └────────────────────────────────────────┘                  │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  DAILY INFERENCE (uv run daily-infer)                                       │
│  ┌──────────┐   ┌────────────┐   ┌────────────┐   ┌──────────────────┐  │
│  │Features  │──>│ Macro INF  │──>│ Local INF  │──>│ Hybrid Merge     │  │
│  │          │   │ XGBoost    │   │ LightGBM   │   │ w_local + w_macro│  │
│  └──────────┘   └────────────┘   └────────────┘   │ + w_neighbor     │  │
│                                                    └────────┬─────────┘  │
│                                                             ▼            │
│                                                  ┌──────────────────┐  │
│                                                  │ demand_forecasts │  │
│                                                  │ table (p90_final)│  │
│                                                  └──────────────────┘  │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  AGENTIC ADJUSTMENT LAYER                                                   │
│                                                                             │
│  ┌──────────────────────┐         ┌──────────────────────────────┐         │
│  │ Local Seller Agent   │         │ Central Research Agent       │         │
│  │ (on-demand)          │         │ (every 4h + spike retrigger) │         │
│  │                      │         │                              │         │
│  │ 1. Ingest seller msg │         │ 1. Scrape BD news sources    │         │
│  │ 2. GraphRAG context  │         │ 2. Preprocess & deduplicate  │         │
│  │ 3. ReAct reasoning   │         │ 3. LTM lookup in Neo4j EKG  │         │
│  │ 4. Guardrail checks  │         │ 4. Spike detection (z±3σ)   │         │
│  │ 5. Write signal + KG │         │ 5. Graduated confidence cap │         │
│  └──────────┬───────────┘         └────────────┬─────────────────┘         │
│             │                                  │                            │
│             ▼                                  ▼                            │
│      ┌──────────────┐                 ┌──────────────────┐                 │
│      │ local_signal │                 │ central_multiplier│                │
│      │ table + SKG  │                 │ (0.5× – 3.0×)    │                │
│      └──────────────┘                 └──────────────────┘                 │
│                                                                             │
│  ┌──────────────────────────────────────────────────────────────────────┐  │
│  │  Orchestrator — routes signals → triggers re-inference               │  │
│  └──────────────────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  MATCHMAKING & EXECUTION                                                    │
│                                                                             │
│  ┌──────────────────────────────────────────────────────────────────────┐  │
│  │  ROUTER — Classify fulfillment items                                  │  │
│  │  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────────┐       │  │
│  │  │ TRIVIAL  │  │ DEFERRED │  │ CRITICAL │  │   COMPLEX    │       │  │
│  │  │ local ≥  │  │ macro    │  │ priority │  │ → ACO engine │       │  │
│  │  │ 1.2× qty │  │ coverage │  │ ≥ 8      │  │              │       │  │
│  │  └──────────┘  └──────────┘  └──────────┘  └──────────────┘       │  │
│  └──────────────────────────────────────────────────────────────────────┘  │
│                                    │                                         │
│                                    ▼                                         │
│  ┌──────────────────────────────────────────────────────────────────────┐  │
│  │  ACO ENGINE — Ant Colony Optimization                                │  │
│  │  20 ants, 50 iterations, α=1.0, β=2.0, ρ=0.1                        │  │
│  │  Builds cost matrix from DeliveryCost × NodeReliability × Pheromone │  │
│  │  Outputs: AcoPaths → InventoryReservations → DeliveryManifests      │  │
│  └──────────────────────────────────────────────────────────────────────┘  │
│                                    │                                         │
│                                    ▼                                         │
│  ┌──────────────────────────────────────────────────────────────────────┐  │
│  │  FEEDBACK — Reliability, pheromone, fulfillment rate updates         │  │
│  └──────────────────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## Tech Stack

| Concern | Technology | Version | Rationale |
|---------|-----------|---------|-----------|
| **Language** | Python | 3.14 | Async-native, type-safe ecosystem |
| **Package Manager** | [uv](https://github.com/astral-sh/uv) | Workspace | 10–100× faster than pip, workspace isolation |
| **Web Framework** | [FastAPI](https://fastapi.tiangolo.com) | ≥0.111 | Async-native, Pydantic v2, OpenAPI docs |
| **ASGI Server** | uvicorn | ≥0.29 | Production-grade async server |
| **ORM** | SQLAlchemy 2.0 | ≥2.0.50 | Async session, modern 2.0 style |
| **DB Driver** | asyncpg | ≥0.31 | Fastest async PostgreSQL driver |
| **Database** | PostgreSQL | 16 (Alpine) | PostGIS, mature, reliable |
| **Migrations** | Alembic | ≥1.18 | Auto-generation from models |
| **Key-Value Store** | Redis | 7 (Alpine) | Feature cache, agent STM, rate limiting |
| **Graph Database** | Neo4j | 5 (Community) | Knowledge graphs for SKG + EKG |
| **Recommendations** | LightFM | ≥1.19 | WARP loss, CPU-efficient, side information |
| **Macro Forecasting** | XGBoost | ≥3.2 | District-level ensemble, handles tabular data |
| **Local Forecasting** | LightGBM | ≥4.6 | Efficient leaf-wise trees × ~495 models |
| **Ghost Demand** | scikit-learn | ≥1.8 | IsolationForest for anomaly detection |
| **Agents** | LangGraph | ≥0.2 | StateGraph multi-agent, not LCEL |
| **LLM Provider** | Groq | Free tier | `llama-3.1-8b-instant` via `langchain-groq` |
| **Embeddings** | sentence-transformers | ≥3.0 | `paraphrase-multilingual-MiniLM-L12-v2` (Bengali) |
| **Experiment Tracking** | MLflow | ≥2.13 | SQLite backend, local model registry |
| **Validation** | Pydantic | ≥2.13 | v2 syntax, strict mode |
| **Configuration** | pydantic-settings | ≥2.14 | `.env`-based settings class |
| **Logging** | structlog | ≥24.0 | JSON structured logging |
| **Metrics** | prometheus-client | ≥0.20 | 23 custom metrics |
| **Data Quality** | Great Expectations | ≥0.18 | 3 validation suites |
| **Drift Detection** | Evidently | ≥0.4 | KS-test feature + prediction drift |
| **Testing** | pytest + pytest-asyncio | ≥8.0 + ≥0.23 | `asyncio_mode = "auto"` |
| **Linting** | ruff | ≥0.4 | Line length 100, pyproject.toml config |
| **Type Checking** | mypy | ≥1.10 | Strict mode for `core` package |
| **HTTP Client** | httpx | ≥0.27 | Async HTTP for web scraping |
| **Numerics** | numpy, pandas, scipy | Latest | Data manipulation |

---

## Packages

The project is organized as a **uv workspace** with 12 Python packages under `packages/`.

### `core` — Foundation Layer
*Location: `packages/core/src/core/`*

The bedrock of the entire system. Contains:
- **Config** (`config.py`): `Settings` class via `pydantic-settings`, reads all environment variables
- **Database** (`db.py`): `AsyncSessionLocal` engine (pool_size=10, max_overflow=20), `get_session()` context manager, `transactional()` decorator
- **Redis** (`redis_client.py`): Singleton `ConnectionPool`, `get_redis()` async context manager
- **Neo4j** (`neo4j_client.py`): Singleton `GraphDatabase.driver()`
- **Logger** (`logger.py`): structlog config — JSON in production, pretty in development
- **Exceptions** (`exceptions.py`): 13 custom exception classes from `DemandForecastError` base
- **Models** (`models/`): 56 SQLAlchemy ORM models across 6 layer files

### `migrations` — Schema Migrations
*Location: `packages/migrations/`*

Alembic-powered database migration management. Single initial migration creates all 56 tables in dependency order. Auto-strips `+asyncpg` from connection URLs for Alembic's sync operations.

### `feature_store` — Feature Engineering
*Location: `packages/feature_store/src/feature_store/`*

Transforms raw transaction data into ML-ready features:

| Module | Function |
|---|---|
| `ghost.py` | 14-day rolling mean imputation on zero-sale periods; flags stockout-masked demand where expected > max(5% of median, 1.0) |
| `lags.py` | 7/14/28 day rolling sum and mean per (node, product) |
| `calendar.py` | Precomputed 2024–2026 BD calendar — Ramadan spans, Eid ul-Fitr/Adha, Pahela Baishakh, 3 harvest cycles (Boro May, Aus Aug, Aman Nov) |
| `node_features.py` | node_id, type, district, capacity |
| `product_features.py` | product_id, category, base_price, holding_cost |
| `writer.py` | Upserts JSON feature bundles to `feature_store` table |

### `recsys` — Product Affinity Scoring
*Location: `packages/recsys/src/recsys/`*

**LightFM WARP** model for seller–product affinity:

- 30 latent components, learning rate 0.05, 15 epochs
- Interaction matrix: (node × product) pivot of ghost-recovered quantities
- User features: node_id, district, upazila, node_type, capacity
- Item features: product_id, category, base_price, holding_cost
- Z-score > 3.0 spam filter on interaction weights
- Cold start: new entities default to affinity = 0.1
- Scores min-max normalized to [0, 1]
- Writes to both `recsys_scores` table and Neo4j `[:AFFINITY]` edges

### `forecasting` — Hybrid Demand Prediction
*Location: `packages/forecasting/src/forecasting/`*

Three-model ensemble with reliability-based weighting:

**Macro Model (XGBoost):**
- One model at district level
- 100 trees, max_depth=6, learning_rate=0.1
- Features: district-level aggregates of user/item features + affinity
- Logged to MLflow via `mlflow.xgboost.log_model`

**Local Model (LightGBM):**
- One model per upazila (~495 total)
- 50 trees, max_depth=5, learning_rate=0.05
- Trained in parallel via `joblib.Parallel(n_jobs=-1)`
- Logged to MLflow via `mlflow.lightgbm.log_model`

**Hybrid Merge:**
```
final_p90 = w_local × LF_adj + w_macro × (MF × CM) + w_neighbor × NT
```
- Weights stored in `hybrid_weights` table, default: w_local=0.7, w_macro=0.2, w_neighbor=0.1
- Results written to `demand_forecasts` table

### `knowledge_graph` — Neo4j Interface
*Location: `packages/knowledge_graph/src/knowledge_graph/`*

All Neo4j interactions are centralized here — never inline Cypher elsewhere:

| Module | Files | Description |
|---|---|---|
| `schema.py` | — | Node/relationship label constants |
| `embedding.py` | — | `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` embeddings |
| `skg/` | `queries.py`, `writer.py` | 9 read + 9 write Cypher operations for SKG |
| `ekg/` | `queries.py`, `writer.py` | 9 read + 8 write Cypher operations for EKG |

### `agents` — LLM Agent System
*Location: `packages/agents/src/agents/`*

**LangGraph multi-agent system** with two specialized agents and an orchestrator.

**Local Seller Agent** (`local/`):
- Triggered on-demand by seller requests
- **LangGraph StateGraph** with 5 nodes: ingest → retrieve_context → reason → guardrail → writeback
- **Ingestion** (`ingestion.py`): Regex parser for SKU, quantity, date ranges from unstructured text (Bengali + English)
- **GraphRAG** (`graph_rag.py`): Neo4j BFS subgraph → rerank by affinity × recency → LLM context
- **Tools** (`tools.py`): 5 MCP-style tools: `check_inventory`, `query_recsys`, `get_shelf_status`, `get_competitor_price`, `query_macro_coverage`
- **Guardrails** (`guardrails.py`): Spam (LLM), outlier (z-score), cap (max 2.0×), macro collision (EKG)
- **KG Writeback** (`kg_writeback.py`): LocalSignal + SKG Intent + SKG PastSignal

**Central Research Agent** (`central/`):
- Triggered by cron (every 4h) and spike retrigger webhook
- **LangGraph StateGraph** with 6 nodes: scrape → preprocess → LTM lookup → reason → detect spikes → write
- **Scraper** (`scraper.py`): Async HTTP for Daily Star, Prothom Alo, BBS, BMD
- **Preprocessor** (`preprocessor.py`): URL dedup, credibility scoring, relevance filtering
- **Spike Detection** (`spike.py`): Z-score ±3σ on aggregated demand signal → `forecast_retriggers`
- **Guardrails** (`guardrails.py`): Graduated confidence cap — low=1.2×, medium=2.0×, high=3.0×
- **KG Writeback**: CentralFindings + CentralMultiplier + EKG events

**Memory:**
- `short_term.py`: Redis session buffer with 4h TTL
- `long_term.py`: Postgres + Neo4j EKG storage

**Orchestrator** (`orchestrator.py`): Routes local signals → `local_signals` table, central multipliers → `central_multipliers` table, spike retriggers → triggers forecast re-inference.

### `router` — Fulfillment Classification
*Location: `packages/router/src/router/`*

Classifies each `FulfillmentQueue` item into one of four paths:

| Classification | Condition | Action |
|---|---|---|
| **TRIVIAL** | Local stock ≥ 1.2× requested qty | Auto-fulfill from local inventory |
| **CRITICAL** | Priority ≥ 8 (or ≥ 6 with no macro collision) | Escalate to HITL (human-in-the-loop) |
| **DEFERRED** | Macro coverage exists at lower cost | Defer to next ACO run |
| **COMPLEX** | Everything else | Route to ACO matchmaking |

Manages 10 valid queue state transitions: `pending → queued → routing → fulfilling → completed/failed`.

### `aco` — Ant Colony Optimization
*Location: `packages/aco/src/aco/`*

**Ant Colony Optimization** engine for supply matchmaking:

| Module | Function |
|---|---|
| `engine.py` | 20 ants, 50 iterations, α=1.0, β=2.0, evaporation rate = 0.1 |
| `graph_builder.py` | Builds cost matrices from DeliveryCost × NodeReliability × PheromoneTrail |
| `matchmaking.py` | Matches inventory to queue items, creates AcoExecution with 30-min timeout |
| `execution.py` | Commits accepted offers → decrements inventory → DeliveryManifest + MarginSettlement |
| `reservations.py` | CRUD + expiration for inventory reservations |
| `feedback.py` | Updates node_reliability, pheromone_trails, node_fulfillment_rates |

### `api` — FastAPI Service
*Location: `packages/api/src/api/`*

Production FastAPI application with 7 endpoint groups:

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/health` | — | Health check (DB, Redis, Neo4j connectivity) |
| `GET` | `/metrics` | — | Prometheus metrics endpoint |
| `GET` | `/forecast/{node_id}/{product_id}` | Bearer | Paginated demand forecasts |
| `GET` | `/inventory/{node_id}` | Bearer | Cached inventory state |
| `POST` | `/inventory/{node_id}` | Bearer | Bulk inventory update |
| `POST` | `/signal` | Bearer | Ingest seller request → background Local Agent |
| `GET` | `/hitl/queue` | Bearer | Open HITL escalations |
| `POST` | `/hitl/{escalation_id}/approve` | Bearer | Approve/reject HITL |
| `POST` | `/aco/trigger` | Bearer | Trigger ACO matchmaking |
| `GET` | `/aco/run/{run_id}` | Bearer | ACO run results |
| `POST` | `/internal/retrigger` | — | Internal spike retrigger webhook |

### `pipeline` — Job Orchestration
*Location: `packages/pipeline/src/pipeline/`*

Cron-driven entrypoints that orchestrate each pipeline stage:

| Command | Frequency | Description |
|---|---|---|
| `uv run daily-features` | Daily | Recalculates feature store |
| `uv run weekly-recsys` | Weekly | Retrains LightFM affinity model |
| `uv run weekly-macro` | Weekly | Retrains district-level XGBoost |
| `uv run weekly-local` | Weekly | Trains ~495 per-upazila LightGBM models in parallel |
| `uv run daily-infer` | Daily | Full hybrid inference pipeline |
| `uv run daily-central-agent` | Daily | Runs Central Research Agent |
| `uv run on-spike-retrigger` | On-demand | Processes unprocessed retriggers |

Contains Airflow DAG stubs at `src/pipeline/airflow/` for future migration from cron.

### `monitoring` — Observability
*Location: `packages/monitoring/src/monitoring/`*

| Module | Description |
|---|---|
| `metrics.py` | 23 Prometheus metrics (Counters, Gauges, Histograms for pipeline jobs, forecasts, agents) |
| `drift.py` | KS-2-sample test for feature + prediction drift via Evidently |
| `data_quality.py` | 3 Great Expectations suites: `validate_feature_store`, `validate_demand_forecasts`, `validate_recsys_scores` |

---

## API Reference

### Authentication

Currently uses Bearer token authentication via a static API key check in `deps.py`:
```
Authorization: Bearer <api-key>
```

Development token: `nodecommerce-dev-token` (configured in `deps.py`).

### Endpoint Details

#### `GET /health`
Returns service health including database, Redis, and Neo4j connectivity.

#### `GET /forecast/{node_id}/{product_id}`
Retrieves paginated demand forecasts for a specific node-product pair.

**Query Parameters:**
| Param | Type | Default | Description |
|---|---|---|---|
| `horizon` | int | 7 | Forecast horizon in days |
| `limit` | int | 50 | Results per page |
| `offset` | int | 0 | Pagination offset |

#### `GET /inventory/{node_id}`
Returns inventory state for a node, cached in Redis.

#### `POST /inventory/{node_id}`
Bulk inventory update for a node. Body accepts a list of `(product_id, quantity)` pairs.

#### `POST /signal`
Ingests a seller request and triggers the Local Seller Agent in a background task.

**Request Body:**
```json
{
  "node_id": "uuid",
  "message": "I need 500 units of SKU-1234 by next week",
  "language": "bn"
}
```

#### `GET /hitl/queue`
Returns all open HITL escalations awaiting human review.

#### `POST /hitl/{escalation_id}/approve`
Resolves a HITL escalation.

**Request Body:**
```json
{
  "approved": true,
  "reviewer_notes": "Approved with 1.5x multiplier"
}
```

#### `POST /aco/trigger`
Triggers the ACO matchmaking engine for queued fulfillment items. Returns the ACO run ID.

#### `GET /aco/run/{run_id}`
Returns ACO run results including paths, costs, and matched items.

#### `POST /internal/retrigger`
Internal webhook for spike retriggers from the Central Agent. Does not require auth (internal network only).

### Error Format

All errors return:
```json
{
  "detail": "Human-readable error message",
  "code": "ERROR_CODE"
}
```

---

## Agent System

### Local Seller Agent

```
┌───────────────────────────────────────────────────────────────┐
│                    Local Seller Agent                          │
│                                                               │
│  Seller message ──→ ingest ──→ GraphRAG ──→ ReAct ──→ guardrails ──→ writeback
│  (unstructured)   │parse      │Neo4j BFS  │LLM     │4 checks  │LocalSignal
│                    │SKU,qty,   │subgraph   │tools   │cap 2.0× │SKG Intent
│                    │dates      │rerank     │5 MCP   │          │SKG PastSignal
└───────────────────────────────────────────────────────────────┘
```

The Local Agent is triggered on-demand when a seller submits a request (via chat, form, or voice). It:
1. **Ingests** the message — parses SKU, quantity, time range from Bengali or English text
2. **Retrieves context** — performs GraphRAG: seeds from the seller's Neo4j node, BFS-traverses the subgraph, reranks by affinity × recency, and compresses into an LLM context window
3. **Reasons** — runs a ReAct loop with 5 MCP tools (check_inventory, query_recsys, get_shelf_status, get_competitor_price, query_macro_coverage)
4. **Guardrails** — applies 4 checks: spam filter, z-score outlier cap, max 2.0× multiplier cap, macro-collision check against EKG
5. **Writes back** — creates a `local_signal` row, SKG Intent node, and SKG PastSignal edge

### Central Research Agent

```
┌───────────────────────────────────────────────────────────────┐
│                   Central Research Agent                       │
│                                                               │
│  Cron ──→ scrape ──→ preprocess ──→ LTM lookup ──→ reason ──→ detect spikes ──→ write
│  4h     │4 sources │dedup       │Neo4j EKG   │LLM     │z±3σ     │CentralMultiplier
│         │Daily Star│credibility │historical  │multiplier│retrigger│EKG events
│         │Prothom   │relevance   │impacts     │0.5×–3.0×│POST     │
│         │Alo, BBS  │            │            │          │/internal│
│         │BMD       │            │            │          │/retrigger│
└───────────────────────────────────────────────────────────────┘
```

The Central Agent runs on a 4-hour cron schedule and is also triggerable via the spike retrigger webhook. It:
1. **Scrapes** — async HTTP fetches from Prothom Alo, Daily Star, BBS, and Bangladesh Meteorological Department
2. **Preprocesses** — URL deduplication, credibility validation, relevance keyword filtering
3. **LTM Lookup** — queries Neo4j EKG for historical impacts of similar events
4. **Reasons** — LLM produces a market multiplier with graduated confidence
5. **Detects Spikes** — z-score ±3σ on aggregated demand signal; if triggered, writes `forecast_retriggers` row and POSTs to `/internal/retrigger`
6. **Writes** — `central_multipliers` table, graduated confidence cap (low=1.2×, med=2.0×, high=3.0×)

### Memory Architecture

```
┌───────────────────────────────────────────────────────────────────┐
│                        Agent Memory                                │
│                                                                   │
│  ┌─────────────────────────┐    ┌─────────────────────────────┐  │
│  │  Short-Term Memory      │    │  Long-Term Memory           │  │
│  │  (Redis)                │    │  (Postgres + Neo4j)         │  │
│  │                         │    │                             │  │
│  │  • Session buffer       │    │  • Central findings table   │  │
│  │  • 4h TTL               │    │  • EKG event nodes         │  │
│  │  • Per-agent session    │    │  • Impact history           │  │
│  └─────────────────────────┘    └─────────────────────────────┘  │
└───────────────────────────────────────────────────────────────────┘
```

### Guardrails

| Guardrail | Applies To | Behavior |
|---|---|---|
| **Spam Filter** | Local Agent | LLM-based classification of spam/valid requests |
| **Outlier Cap** | Local Agent | Z-score > 3 on historical vs requested quantity |
| **Max Multiplier Cap** | Local + Central | Hard cap at 2.0× (local) or 1.2×/2.0×/3.0× (central, graduated) |
| **Macro Collision** | Local Agent | Checks EKG for active severe events that might conflict |
| **Credibility** | Central Agent | Validates news source credibility before processing |

---

## Hybrid Forecast Model

### Formula

```
final_p90 = w_local × LF_adj + w_macro × (MF × CM) + w_neighbor × NT
```

| Symbol | Meaning | Source | Default Weight |
|---|---|---|---|
| `LF_adj` | Local forecast + residual signal | LightGBM per upazila + Local Agent signal | `w_local = 0.7` |
| `MF` | Macro forecast | XGBoost per district | `w_macro = 0.2` |
| `CM` | Central multiplier | Central Research Agent (0.5×–3.0×) | — |
| `NT` | Neighbor trend | Average 7d change in adjacent upazilas | `w_neighbor = 0.1` |

### Training Pipeline

```
1. Feature Engineering (daily)
   └─ Raw transactions → ghost recovery → lag features → calendar encoding → feature_store table

2. Affinity Scoring (weekly)
   └─ Features + transactions → LightFM WARP → recsys_scores table + Neo4j AFFINITY edges

3. Macro Model Training (weekly)
   └─ District-aggregated features → XGBoost → logged to MLflow

4. Local Model Training (weekly)
   └─ Per-upazila features → LightGBM × ~495 models (parallel via joblib) → logged to MLflow

5. Daily Inference
   └─ Latest features → Macro inference + Local inference → Hybrid merge → demand_forecasts table

6. Agentic Adjustment (4h / on-demand)
   └─ Local Seller Agent → local_signals → LF_adj
   └─ Central Research Agent → central_multipliers → CM applied to MF
```

### Calendar Features (BD-Specific)

| Event | Type | Pattern |
|---|---|---|
| **Ramadan** | Lunar (shifts ~10d/year) | Demand suppression then spike |
| **Eid ul-Fitr** | Lunar | Pre-Eid buying surge |
| **Eid ul-Adha** | Lunar | Pre-Eid buying surge |
| **Pahela Baishakh** | Fixed (April 14) | Bengali New Year celebration demand |
| **Boro Harvest** | Seasonal (May) | Supply increase, price decrease |
| **Aus Harvest** | Seasonal (August) | Supply increase |
| **Aman Harvest** | Seasonal (November) | Supply increase |

---

## Infrastructure

### Docker Compose Services

```yaml
postgres:  postgres:16-alpine     :5432  # PostGIS, pg_stat_statements, uuid-ossp
redis:     redis:7-alpine         :6379  # 256MB max, LRU eviction, RDB snapshots
neo4j:     neo4j:5-community      :7474, :7687  # 5 constraints, 5 indexes
api:       custom Dockerfile      :8000  # FastAPI with all pipeline access
agent:     custom Dockerfile      :—     # Background agent runner
prometheus:prom/prometheus        :9090
grafana:   grafana/grafana        :3000  # Pre-built dashboards
```

### Raspberry Pi Edge Node

The Pi Zero 2 W edge nodes (`infra/pi_edge/`) are **standalone mini-apps** (not uv workspace members). They use plain `requirements.txt` due to memory constraints (512MB RAM). Each edge node:
1. Serves `GET /inventory` — reads local SQLite `inventory_state`
2. Accepts `POST /inventory` — updates local SQLite from barcode scans
3. Runs a cron job every 15 minutes pushing current stock to `POST {CENTRAL_API_URL}/inventory/{EDGE_NODE_ID}`

**Design rule:** The Pi is a sensor, not a compute node. No model inference, LLM calls, or Neo4j queries on edge devices.

### Environment Variables

Configuration is centralized in `packages/core/src/core/config.py` as a `pydantic-settings` Settings class. Never read `os.environ` directly.

```bash
# Required
DATABASE_URL=postgresql+asyncpg://demand:password@localhost:5432/demand
REDIS_URL=redis://localhost:6379/0
NEO4J_URI=bolt://localhost:7687
NEO4J_PASSWORD=your_neo4j_password
GROQ_API_KEY=your_groq_api_key

# Optional with defaults
MLFLOW_TRACKING_URI=sqlite:///mlflow.db
LOG_LEVEL=INFO
ENVIRONMENT=development
```

---

## Getting Started

### Prerequisites

- Python 3.14+
- [uv](https://github.com/astral-sh/uv) package manager
- Docker and Docker Compose
- Make (optional, for convenience targets)

### Installation

```bash
# 1. Clone the repository
git clone <repo-url>
cd nodecommerce-backend

# 2. Copy environment configuration
cp .env.example .env
# Edit .env with your credentials

# 3. Install all dependencies
uv sync --all-packages

# 4. Start infrastructure services
make up
# Or manually: docker compose up -d postgres redis neo4j

# 5. Run database migrations
make migrate
# Or: alembic upgrade head

# 6. Seed demo data (optional)
uv run python tests/_seed_demo_data.py

# 7. Start the API server
make api
# Or: uvicorn api.main:app --reload --port 8000
```

### Verify Installation

```bash
# Health check
curl http://localhost:8000/health

# Should return:
# {"status": "healthy", "database": "connected", "redis": "connected", "neo4j": "connected"}
```

---

## Development

### Common Commands

```bash
make install              # Install all packages
make up                   # Start Docker services
make down                 # Stop Docker services
make migrate              # Run Alembic migrations
make api                  # Start dev API server
make test                 # Run test suite
make lint                 # Run ruff + mypy
```

### Pipeline Jobs

```bash
uv run daily-features          # Recalculate features
uv run weekly-recsys           # Retrain LightFM
uv run weekly-macro            # Retrain macro XGBoost
uv run weekly-local            # Retrain local LightGBMs
uv run daily-infer             # Run full inference
uv run daily-central-agent     # Run Central Research Agent
uv run on-spike-retrigger      # Process spike retriggers
```

### Code Style

- **Async everywhere** in `api/`, `agents/`, `aco/`. Training jobs can be sync.
- **Type hints** on all function signatures
- **Pydantic v2** syntax — `model_validator`, `field_validator`, `ConfigDict`
- **No print statements** in package code — use `structlog.get_logger()`
- **One SQLAlchemy model per ERD table**
- **Line length: 100** (enforced by ruff)
- **Cypher queries** in `knowledge_graph/` — never inline in agent code

### Adding a New Dependency

```bash
uv add <package> --package <workspace-member>
# Example: uv add httpx --package agents
```

---

## Testing

### Test Structure

Tests are in the `tests/` directory, one subdirectory per package pattern:

```
tests/
├── conftest.py                       # SQLite in-memory engine, fixtures
├── test_api_health.py                # Smoke tests for API
├── test_pipeline_jobs.py             # Pipeline import/exec smoke tests
├── test_local_agent_integration.py   # Local Agent state machine (mocked LLM)
├── test_local_ingestion.py           # 12 parsing scenarios (EN + BN)
├── test_local_guardrails.py          # cap, outlier, spam, macro_collision
├── test_local_tools.py               # check_inventory, competitor_price
├── test_central_agent_integration.py # Central Agent state machine
├── test_central_guardrails.py        # 11 confidence cap boundary tests
├── test_central_spike.py             # Z-score math
├── test_central_preprocessor.py      # URL hash, relevance, credibility
├── test_orchestrator.py              # Signal routing
├── test_real_db_agents.py            # End-to-end vs live DB (LLM mocked)
├── _seed_demo_data.py                # 128 nodes, 13 products, 30d txns
├── _clean_db.py                      # Truncate all tables
└── _check_db.py                      # Row counts per table
```

### Running Tests

```bash
# All tests
make test
# Or: pytest -v --cov=packages

# Specific test file
pytest tests/test_local_ingestion.py -v

# With live database (requires Docker services running)
pytest tests/test_real_db_agents.py -v

# Integration test
pytest tests/test_local_agent_integration.py -v
```

**Note:** Some tests (LightFM, XGBoost, LightGBM) are skipped on Windows due to OpenMP access violation issues.

---

## Monitoring

### Prometheus Metrics (23 total)

| Category | Metrics |
|---|---|
| **Pipeline** | `pipeline_job_duration`, `pipeline_job_success_total`, `pipeline_job_failure_total`, `pipeline_last_success_timestamp` |
| **Forecasts** | `forecast_requests_total`, `forecast_latency_seconds`, `forecast_errors_total`, `forecast_hybrid_weight` |
| **Agents** | `agent_runs_total`, `agent_run_duration_seconds`, `agent_guardrail_blocks_total`, `agent_spam_flags_total` |
| **ACO** | `aco_runs_total`, `aco_match_rate`, `aco_avg_cost`, `aco_routing_duration` |
| **System** | `active_connections`, `redis_hit_rate`, `queue_depth`, `db_pool_size`, `db_pool_available`, `db_pool_overflow` |

### Grafana Dashboards

- **Pipeline Health**: Job duration, success/failure rate, last success timestamp
- **Forecast Accuracy**: Prediction vs actual, drift metrics, hybrid weight distribution

### Data Quality (Great Expectations)

| Suite | Validates |
|---|---|
| `validate_feature_store` | Null counts, value ranges, date monotonicity |
| `validate_demand_forecasts` | p90_final ≥ 0, weight sum ≈ 1.0, no zero variance |
| `validate_recsys_scores` | Score range [0, 1], no duplicates on (node, product) |

### Drift Detection (Evidently)

KS-2-sample test comparing training vs inference distributions for:
- **Feature drift**: All feature columns
- **Prediction drift**: Forecast output distribution

---

## Project Status

This project is in active development with the following build order (as defined in `CLAUDE.md`):

| Phase | Package | Status |
|---|---|---|
| 1 | `core` — ORM models, DB/Redis/Neo4j clients, config | Complete |
| 2 | `migrations` — Alembic, initial schema | Complete |
| 3 | `feature_store` — Ghost demand, lag features, BD calendar | Complete |
| 4 | `recsys` — LightFM model, train/predict/write | Complete |
| 5 | `forecasting` — Macro XGBoost, local LightGBM, hybrid merge | Complete |
| 6 | `api` — FastAPI service, `/health`, `/forecast` | Complete |
| 7 | `knowledge_graph` — Neo4j SKG/EKG read/write | Complete |
| 8 | `agents` — Local + Central LangGraph agents | Complete |
| 9 | `router` + `aco` — Matchmaking layer | Complete |
| 10 | `pipeline` — Cron job wiring | Complete |
| 11 | `monitoring` — Prometheus, Grafana, Evidently | Complete |

---

## License

MIT

---

<div align="center">
  <sub>Built with Python, FastAPI, and a lot of Bangladeshi chai.</sub>
</div>
