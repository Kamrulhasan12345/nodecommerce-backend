# CLAUDE.md — Demand Forecasting System

This file is read automatically by Claude Code and other coding agents on every session.
Do not delete it. Keep it updated as the system evolves.

---

## What this project is

A Bangladesh-wide demand forecasting and supply matchmaking system.

- **Scale:** 64 districts (macro nodes) × ~495 upazilas (local nodes)
- **Core loop:** ingest signals → feature engineering → RecSys affinity → ML forecast → LLM agentic adjustment → hybrid merge → ACO matchmaking → inventory execution
- **Language:** Python 3.12 throughout, uv workspace with 12 packages
- **No AWS.** Infrastructure is Docker Compose on a Linux VPS (Oracle Cloud free ARM or Hetzner). No managed cloud ML services.

See `ARCHITECTURE.md` for the full system design, ERD, and pipeline diagrams.

---

## Repo layout

```
demand-system/
├── packages/
│   ├── core/           # SQLAlchemy ORM models, DB/Redis/Neo4j clients, config
│   ├── migrations/     # Alembic migrations
│   ├── feature_store/  # Ghost demand detection, lag features, BD calendar
│   ├── recsys/         # LightFM node-product affinity model
│   ├── forecasting/    # Macro XGBoost + per-upazila local LightGBM + hybrid merge
│   ├── knowledge_graph/# Neo4j SKG + EKG read/write, GraphRAG queries, embeddings
│   ├── agents/         # LangGraph local seller agent + central research agent
│   ├── router/         # Fast-path / HITL / ACO routing logic
│   ├── aco/            # Ant Colony Optimisation matchmaking engine
│   ├── api/            # FastAPI service (forecasts, inventory, signals, HITL)
│   ├── pipeline/       # Cron job entrypoints + future Airflow DAGs
│   └── monitoring/     # Prometheus metrics, Grafana dashboards, Evidently checks
├── infra/
│   ├── docker/         # Dockerfiles per service
│   ├── postgres/       # init.sql (PostGIS extension etc.)
│   ├── neo4j/          # init_constraints.cypher
│   ├── redis/          # redis.conf
│   └── pi_edge/        # Raspberry Pi Zero 2 W edge inventory sensor
├── tests/              # pytest, one subfolder per package
├── docker-compose.yml
├── pyproject.toml      # uv workspace root
├── Makefile
└── .env.example
```

---

## Tech stack — exact versions matter

| Concern | Library | Notes |
|---|---|---|
| Package manager | `uv` | Workspace mode. Always `uv run`, never `python` directly |
| Web framework | `fastapi>=0.111` + `uvicorn[standard]` | Async throughout |
| ORM | `sqlalchemy[asyncio]>=2.0` + `asyncpg` | Never use sync SQLAlchemy |
| Migrations | `alembic` | In `packages/migrations` |
| Cache / feature online store | `redis[asyncio]>=5.0` | |
| Graph DB | `neo4j>=5.20` (Community) | Bolt on port 7687 |
| RecSys | `lightfm>=1.17` | NOT a two-tower model — LightFM WARP is the right call at this scale |
| Macro forecast | `xgboost>=2.0` | One model, district-level |
| Local forecast | `lightgbm>=4.3` | One model per upazila, ~495 total, trained in parallel with `joblib` |
| Ghost demand | `scikit-learn>=1.5` | IsolationForest |
| Experiment tracking | `mlflow>=2.13` | Local SQLite backend to start (`MLFLOW_TRACKING_URI=sqlite:///mlflow.db`) |
| Agents | `langgraph>=0.2` | Multi-agent graph, NOT LangChain Expression Language |
| LLM | `langchain-groq>=0.2` | Groq free-tier API. Model: `llama-3.1-8b-instant` |
| Embeddings | `sentence-transformers>=3.0` | For KG embeddings, runs on CPU |
| Observability | `prometheus-client>=0.20` + Grafana | |
| Data quality | `great-expectations>=0.18` | |
| Model monitoring | `evidently>=0.4` | Drift detection |
| Validation | `pydantic>=2.7` | v2 syntax everywhere, not v1 |
| Config | `pydantic-settings>=2.3` | Reads `.env` |
| Logging | `structlog>=24.0` | JSON logs in prod, pretty in dev |
| Testing | `pytest>=8.0` + `pytest-asyncio>=0.23` | `asyncio_mode = "auto"` |
| Linting | `ruff>=0.4` | Line length 100 |
| Types | `mypy>=1.10` | Strict mode for `core` package |

---

## Database

**Primary DB:** PostgreSQL 16, database name `demand`, user `demand`.

Schema is organised in 6 layers (see `ARCHITECTURE.md` for full ERD):
- Layer 1 — Raw business data (`transactions`, `nodes`, `products`, `inventory_state`, etc.)
- Layer 2 — Forecasting derived tables (`feature_store`, `recsys_scores`, `demand_forecasts`, etc.)
- Layer 3 — Knowledge graph relational tables (`kg_embeddings`, `kg_affinity_edges`, `kg_intents`, etc.)
- Layer 4 — Local agentic signals (`seller_requests`, `local_signals`, `hitl_escalations`, etc.)
- Layer 5 — Central research agent (`central_multipliers`, `central_spike_detections`, etc.)
- Layer 6 — ACO and execution (`fulfillment_queue`, `aco_execution`, `pheromone_trails`, etc.)

All ORM models live in `packages/core/src/core/models/`, one file per layer.

**Get a DB session in async code:**
```python
from core.db import get_session
async with get_session() as session:
    result = await session.execute(select(DemandForecast).where(...))
```

**Never use `session.execute(text(...))` for anything that touches application data.** Raw SQL only in migrations.

---

## Neo4j

Two knowledge graphs, both in the same Neo4j instance, differentiated by node labels:

**SKG (Seller Knowledge Graph)**
- `(SellerNode)-[:AFFINITY {score, score_date}]->(Product)`
- `(SellerNode)-[:NEIGHBOR {distance_km}]->(SellerNode)`
- `(SellerNode)-[:HAS_INTENT]->(Intent {qty, valid_from, valid_to, status})`
- `(SellerNode)-[:HAS_SIGNAL]->(PastSignal {multiplier, rationale, approved})`

**EKG (Event Knowledge Graph)**
- `(EventNode {type, severity, confidence})-[:AFFECTS]->(RegionCluster)`
- `(EventNode)-[:IMPACTS {magnitude, valid_from, valid_to}]->(Product)`
- `(EventNode)-[:HAS_HISTORY]->(ImpactHistory {observed_multiplier, p90_lift})`

Cypher queries live in `packages/knowledge_graph/src/knowledge_graph/skg/queries.py` and `.../ekg/queries.py`. Do not scatter Cypher strings across the codebase.

---

## RecSys — LightFM

The RecSys model generates `affinity_score` per `(node_id, product_id)` pair.

**Training inputs:**
- Interaction matrix: `transactions` table (qty as weight) + `behavioral_events`
- Pre-filter: remove rows where stockout was likely (ghost demand detection via IsolationForest)
- User features: `node_id`, `district`, `upazila`, `node_type`, `capacity`
- Item features: `product_id`, `category`, `base_price`, `holding_cost`

**Output:** writes to `recsys_scores` Postgres table AND upserts `(SellerNode)-[:AFFINITY]->(Product)` edges in Neo4j.

**How affinity feeds into forecasting:**
- Macro FE: `avg(affinity_score)` aggregated per `district × product` → feature column
- Local FE: raw `affinity_score`, `affinity_rank`, `demand_suggestion` (binary) per `node × product` → feature columns
- Ghost-demand-recovered qty is the primary interaction signal, not raw sales

**Cold start:** new nodes and products fall back to feature-based predictions via LightFM's side information — no special handling needed beyond ensuring their features are populated.

---

## Forecasting pipeline

Three-layer hybrid:

```
final_p90 = w_local * LF_adj
           + w_macro * (MF * CM)
           + w_neighbor * NT
```

Where:
- `LF_adj` = local forecast + residual signal from local agent
- `MF` = macro forecast (district-level XGBoost)
- `CM` = central multiplier from central research agent (0.5× – 3.0×)
- `NT` = neighbor trend (avg 7d change in adjacent upazilas)
- `w_local`, `w_macro`, `w_neighbor` = reliability-based weights from `hybrid_weights` table

**Parallelism for local models:** `joblib.Parallel(n_jobs=-1)` over a list of `node_id`s. Each job loads that node's features, trains/runs inference on its LightGBM model, writes results. Model artifacts go to MLflow.

**BD-specific calendar features** (not optional — these matter a lot):
- Eid ul-Fitr, Eid ul-Adha (lunar, shifts yearly)
- Ramadan (demand suppression then spike)
- Pahela Baishakh (Bengali New Year, April 14)
- Harvest cycles: Boro (May), Aman (November), Aus (August)
- These live in `packages/feature_store/src/feature_store/calendar.py`

---

## Agents

Built with **LangGraph**, not raw LangChain. Two agents, one orchestrator:

**Local Seller Agent** (`packages/agents/src/agents/local/`)
- Triggered on-demand by seller request (chat/form/voice)
- GraphRAG: seeds from `seller_node` in Neo4j → BFS subgraph → rerank by affinity + recency → assemble context
- ReAct loop with MCP tools: `check_inventory`, `query_recsys`, `get_shelf_status`, `get_competitor_price`, `query_macro_coverage`
- Output: `{sku, multiplier, rationale, time_range}` → guardrails → writes `local_signals` table + SKG intent node
- Guardrails: spam filter, outlier cap, macro-collision check against EKG

**Central Research Agent** (`packages/agents/src/agents/central/`)
- Triggered by cron (every 4h) and spike retrigger webhook
- Scrapes BD news sources (Prothom Alo, Daily Star, BBS), weather, social signals
- ReAct loop with dual memory: STM (Redis session buffer), LTM (Postgres `central_findings` + Neo4j EKG)
- Spike detection: z-score ±3σ on aggregated demand signal → triggers `forecast_retriggers` row → POST to `/internal/retrigger`
- Output: `central_multipliers` table rows, graduated confidence cap

**LLM calls:**
```python
from langchain_groq import ChatGroq
llm = ChatGroq(model="mixtral-8x7b-32768", temperature=0)
```
Never hardcode the model string elsewhere — always import from `core.config`.

---

## API conventions

- All endpoints are async
- Request/response models are Pydantic v2 `BaseModel` in `routers/` — no raw dicts
- Auth: Bearer token for now (simple API key check in `deps.py`), not OAuth
- Pagination: `limit` + `offset` query params, default `limit=50`
- Errors: always return `{"detail": "...", "code": "ERROR_CODE"}` — never expose stack traces

Key endpoints:
- `GET /forecast/{node_id}/{product_id}?horizon=7` — reads `demand_forecasts`
- `POST /signal` — ingests seller request, triggers local agent
- `GET /inventory/{node_id}` — reads `inventory_state`, Redis-cached
- `POST /hitl/{escalation_id}/approve` — HITL resolution
- `POST /internal/retrigger` — spike retrigger (internal only, not public)

---

## Raspberry Pi edge node

`infra/pi_edge/` is a standalone mini-app, **not** a uv workspace member.
It uses plain `requirements.txt` because the Pi Zero 2 W has 512MB RAM — uv and the full workspace are too heavy.

It does exactly three things:
1. `GET /inventory` — reads local SQLite `inventory_state`
2. `POST /inventory` — updates local SQLite from a warehouse barcode scan or manual entry
3. Cron every 15min: pushes current stock to `POST {CENTRAL_API_URL}/inventory/{EDGE_NODE_ID}`

Do not add model inference, LLM calls, or Neo4j queries to the Pi. It is a sensor, not a compute node.

---

## Environment variables

All config is in `packages/core/src/core/config.py` as a `pydantic-settings` `Settings` class.
Never read `os.environ` directly anywhere else — always import `settings` from `core.config`.

Required vars (see `.env.example`):
```
DATABASE_URL          # postgresql+asyncpg://...
REDIS_URL             # redis://...
NEO4J_URI             # bolt://...
NEO4J_PASSWORD
GROQ_API_KEY
MLFLOW_TRACKING_URI   # sqlite:///mlflow.db  to start
```

---

## Running things

```bash
# start all infra (postgres, redis, neo4j, grafana, prometheus)
make up

# apply migrations
make migrate

# run a pipeline job directly
uv run daily-features
uv run weekly-recsys
uv run daily-infer

# dev API server with hot reload
make api

# tests
make test

# lint
make lint
```

Job entrypoints are defined in `packages/pipeline/pyproject.toml` under `[project.scripts]`.
Each calls a `main()` function in its respective job file.

---

## Code style rules

- **Async everywhere** in `api/`, `agents/`, `aco/`. Training jobs in `pipeline/` can be sync.
- **Type hints on all function signatures.** Return type included.
- **Pydantic v2 syntax.** Use `model_validator`, `field_validator`, `model_config = ConfigDict(...)` — never v1 `@validator` or `class Config`.
- **No print statements** in package code. Use `structlog.get_logger()`.
- **One SQLAlchemy model per ERD table.** No polymorphism tricks.
- **Migrations for every schema change.** Never `Base.metadata.create_all()` outside tests.
- **Tests use a real Postgres** (via `pytest-docker` or a local test DB), not mocks for DB queries. Mock the LLM and external HTTP only.
- Line length: 100. Enforced by ruff.

---

## Build order (what to build first)

This is the recommended sequence. Don't skip ahead.

1. `packages/core` — ORM models + db/redis/neo4j clients + config. Nothing works without this.
2. `packages/migrations` — Alembic, get all tables created in Postgres.
3. `packages/feature_store` — ghost demand detection + lag features + BD calendar. Run it, verify `feature_store` table populates.
4. `packages/recsys` — LightFM train + predict + write to `recsys_scores`. Verify affinity scores exist.
5. `packages/forecasting` — macro then local then hybrid merge. Verify `demand_forecasts` populates.
6. `packages/api` — `/health` and `/forecast` first. Get a working HTTP response before building agents.
7. `packages/knowledge_graph` — Neo4j schema + SKG/EKG write/read. Needed before agents.
8. `packages/agents` — local agent first, then central. Most complex piece.
9. `packages/router` + `packages/aco` — matchmaking layer, can be built after forecasting works.
10. `packages/pipeline` — wire up cron jobs once individual packages are tested.
11. `packages/monitoring` — last, once you have real data flowing.

---

## Known constraints and decisions

- **No AWS, no GCP, no Azure paid services.** Oracle Cloud free ARM tier or Hetzner CAX11.
- **No Kubernetes.** Docker Compose only until this demonstrably needs K8s.
- **No Airflow yet.** Cron + `uv run <job>` scripts. The Airflow DAG files in `packages/pipeline/src/pipeline/airflow/` are stubs for when you're ready.
- **LightFM not Two-Tower.** Two-Tower needs GPU, millions of interactions, and complex serving infra. LightFM WARP trains in minutes on CPU and produces equivalent quality affinity scores at this scale.
- **SQLite for MLflow** until you have enough experiments to justify a proper MLflow server.
- **Neo4j Community Edition** — no clustering, no enterprise features. Fine for this scale.
- **Bengali language support** is required in the local agent ingestion layer (`packages/agents/src/agents/local/ingestion.py`). Whisper for voice, multilingual NER for entity extraction.

---

## What NOT to do

- Do not use `asyncio.run()` inside FastAPI route handlers — they are already async.
- Do not call LLMs synchronously inside a web request without a background task or timeout guard.
- Do not add business logic to migration files — they should only contain DDL.
- Do not put Cypher queries inline in agent code — they belong in `knowledge_graph/` query modules.
- Do not install packages directly with `pip` — always `uv add <pkg> --package <workspace-member>`.
- Do not run training jobs inside the API process.
- Do not write to `inventory_state` from anywhere except `packages/aco/src/aco/execution.py` and the Pi edge sync endpoint.
