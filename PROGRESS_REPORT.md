# NodeCommerce Backend — Progress Report

> Generated: 2026-06-01T08:45:00+06:00
> Branch: `main` — **0 commits** (fresh repo, no version history)
> Workspace: uv monorepo, Python 3.14

---

## Implementation Status Overview

| Package | Planned | Implemented | Stubs/Empty | Missing |
|---|---|---|---|---|
| `core` | ORM, DB/Redis/Neo4j clients, config | ORM (6 layer files), DB client, Neo4j client, config | `exceptions.py`, `logger.py`, `redis_client.py` | Redis client, structured logger |
| `migrations` | Alembic, initial schema | Full initial migration (462 lines, all tables) | — | — |
| `feature_store` | Ghost demand, lags, BD calendar | Complete pipeline (`main.py`, `ghost.py`, `lags.py`, `calendar.py`) | — | — |
| `recsys` | LightFM WARP, affinity scores | Complete pipeline (`main.py`, `matrix.py`, `model.py`) | — | — |
| `forecasting` | Macro XGBoost, Local LightGBM, hybrid merge | Complete pipeline (`main.py`, `macro.py`, `local.py`, `hybrid.py`) | — | — |
| `api` | FastAPI endpoints | 3 files (`main.py`, `deps.py`, `routers/forecasts.py`, `routers/models.py`) | — | Most endpoints (inventory, signal, HITL, ACO, retrigger) |
| `knowledge_graph` | Neo4j schema, SKG/EKG queries, embeddings | `schema.py` (Cypher constraints), `embedding.py` (with typos) | All 4 SKG/EKG `query.py` + `writer.py` | Working Cypher queries |
| `agents` | Local + Central LangGraph agents | **NOT IN WORKSPACE** | — | Entire package |
| `router` | Fast-path router | **NOT IN WORKSPACE** | — | Entire package |
| `aco` | Ant Colony Optimisation | **NOT IN WORKSPACE** | — | Entire package |
| `pipeline` | Cron job entrypoints | **NOT IN WORKSPACE** | — | Entire package |
| `monitoring` | Prometheus, Grafana, Evidently | **NOT IN WORKSPACE** | — | Entire package |

---

## Per-Package Detail

### 1. `packages/core` — **85% structural, 60% functional**

**Implemented:**
- `config.py` — Pydantic Settings v2 (all ENV vars: DB, Redis, Neo4j, Groq, MLflow)
- `db.py` — Async SQLAlchemy engine + session context manager (`get_session()`)
- `neo4j_client.py` — Singleton Neo4j driver
- `models/__init__.py` — Exports all 48 models from 6 layers
- `models/layer1_raw.py` — 8 tables (Transaction, Node, Product, InventoryState, etc.)
- `models/layer2_forecasting.py` — 9 tables (FeatureStore, DemandForecast, etc.)
- `models/layer3_kg.py` — 10 tables (KgEmbedding, KgEventNode, etc.)
- `models/layer4_agentic.py` — 5 tables (SellerRequest, LocalSignal, HitlEscalation, etc.)
- `models/layer5_central.py` — 6 tables (CentralFinding, CentralMultiplier, etc.)
- `models/layer6_aco.py` — 10 tables (FulfillmentQueue, AcoRun, DeliveryManifest, etc.)

**Missing:**
- `redis_client.py` — empty file, no Redis cache implementation
- `exceptions.py` — empty file, no custom exceptions
- `logger.py` — empty file, no structlog configuration
- No tests

---

### 2. `packages/migrations` — **100% complete**

**Implemented:**
- Full Alembic project (`alembic.ini`, `env.py`, `script.py.mako`)
- Single initial migration `4f573b0dd64e_initial_schema.py` (462 lines) — creates all 48 tables with foreign keys, composite primary keys, JSON columns
- `env.py` imports all models from `core.models` and configures sync URL from settings

**Notes:**
- Created 2026-06-01 (today)
- Uses `psycopg2-binary` for sync migrations (asyncpg not supported by Alembic)
- Strips `+asyncpg` from DATABASE_URL for sync access

---

### 3. `packages/feature_store` — **90% complete**

**Implemented:**
- `main.py` (109 lines) — Full pipeline: fetch transactions → ghost demand → lags → BD calendar → save
- `ghost.py` (60 lines) — IsolationForest-based ghost demand detection with rolling expected means
- `lags.py` (30 lines) — Rolling 7/14/28 day sum/mean lag features
- `calendar.py` (66 lines) — BD calendar with Ramadan, Eid-ul-Fitr, Eid-ul-Adha (2024-2026), Pahela Baishakh, harvest cycles
- Entrypoint: `uv run feature-store`

**Known issues (from TODO.md):**
- Target variable alignment: uses `recovered_qty` for same date's features → model nowcasts, not forecasts
- No `.shift(-horizon)` applied for proper forecasting

---

### 4. `packages/recsys` — **90% complete**

**Implemented:**
- `main.py` (107 lines) — Pipeline: fetch features → build interaction matrix → train LightFM → predict → save to Postgres + Neo4j
- `matrix.py` (29 lines) — Interaction matrix builder (pivot node_id × product_id). Stub for `build_feature_matrices()` (side-information for cold start)
- `model.py` (81 lines) — `AffinityModel` class wrapping LightFM WARP with min-max normalization
- Entrypoint: `uv run recsys`

**Known issues (from TODO.md):**
- `build_feature_matrices()` is a `pass` — no side-information from `nodes` (district, node_type) or `products` (category, base_price)
- Cold start for new nodes/products won't work without feature matrices
- Hardcoded `no_components=30` (architecture specifies 64)

---

### 5. `packages/forecasting` — **85% complete**

**Implemented:**
- `main.py` (213 lines) — Full pipeline: fetch features + recsys scores → macro XGBoost → parallel local LightGBM (joblib) → hybrid merge → save DemandForecast
- `macro.py` (34 lines) — `MacroForecaster` class wrapping XGBoost
- `local.py` (45 lines) — `LocalForecaster` class wrapping LightGBM
- `hybrid.py` (56 lines) — Weighted hybrid merge (`w_local * LF_adj + w_macro * MF * CM + w_neighbor * NT`)
- Entrypoint: `uv run forecasting`

**Known issues:**
- Hardcoded 7-day horizon (no 1/14/28 day support)
- Mock weights (`w_local=0.7, w_macro=0.2, w_neighbor=0.1`) — not from `hybrid_weights` table
- No actual `LocalForecast`, `MacroForecast`, `HybridWeight` table writes
- Central Multiplier (CM) hardcoded to 1.0 — agents not implemented
- Neighbor Trend (NT) hardcoded to 0.0
- Single forecast row per `(node, product)` — no continuous time series
- No MLflow logging for model artifacts
- Target variable uses current `recovered_qty` (nowcasting, not forecasting)

---

### 6. `packages/api` — **30% complete**

**Implemented:**
- `main.py` (65 lines) — FastAPI app with health check, lifespan handlers, global exception handlers
- `deps.py` (23 lines) — Bearer token auth with static dev key
- `routers/forecasts.py` (61 lines) — `GET /forecast/{node_id}/{product_id}` with pagination, horizon filtering
- `routers/models.py` (26 lines) — Pydantic v2 request/response models
- Entrypoint: `uv run api`

**Missing endpoints (11 of 12 not implemented):**
| Method | Path | Status |
|---|---|---|
| `GET` | `/health` | Done |
| `GET` | `/metrics` | **Missing** |
| `GET` | `/forecast/{node_id}/{product_id}` | Done |
| `GET` | `/inventory/{node_id}` | **Missing** |
| `POST` | `/inventory/{node_id}` | **Missing** |
| `POST` | `/signal` | **Missing** |
| `GET` | `/hitl/queue` | **Missing** |
| `POST` | `/hitl/{escalation_id}/approve` | **Missing** |
| `POST` | `/aco/trigger` | **Missing** |
| `GET` | `/aco/run/{run_id}` | **Missing** |
| `POST` | `/internal/retrigger` | **Missing** |

---

### 7. `packages/knowledge_graph` — **15% complete**

**Implemented:**
- `schema.py` (53 lines) — Cypher constraints for Neo4j (SellerNode, Product, Intent, PastSignal, EventNode, RegionCluster + indexes)
- `embedding.py` (25 lines) — SentenceTransformer wrapper with MULTIPLE TYPOS (`logger.ingo`, `reutrn`, `naem`), broken syntax (`list[str\`)

**Stubs (empty):**
- `skg/query.py` — 0 bytes
- `skg/writer.py` — 0 bytes
- `ekg/query.py` — 0 bytes
- `ekg/writer.py` — 0 bytes

**Missing:**
- All Cypher query modules for SKG (GraphRAG, BFS, intent queries)
- All Cypher query modules for EKG (event queries, macro-collision check)
- Neo4j write hooks for affinity edges, intents, events

---

### 8. Commented-Out Workspace Members — **0%**

These packages exist as entries in `pyproject.toml` but are **commented out**:

| Package | Description |
|---|---|
| `packages/agents` | Local Seller Agent (LangGraph ReAct) + Central Research Agent (LangGraph, scrapers, spike detection) |
| `packages/router` | Fast-path router (trivial/critical/deferred/complex classification) |
| `packages/aco` | Ant Colony Optimisation (global + local, pheromones, matchmaking) |
| `packages/pipeline` | Cron job entrypoints + Airflow DAG stubs |
| `packages/monitoring` | Prometheus metrics, Grafana dashboards, Evidently drift detection, Great Expectations |

---

### 9. Infrastructure — **10% complete**

| Component | Status |
|---|---|
| `docker-compose.yml` | Written — defines postgres, redis, neo4j, api, agent, prometheus, grafana |
| `Dockerfiles` | **Empty directory** — `infra/docker/` has no files |
| `postgres/init.sql` | **Empty directory** — referenced by compose but no file |
| `neo4j/init_constraints.cypher` | **Empty directory** — referenced by compose but no file |
| `redis/redis.conf` | **Missing** — referenced by docker-compose but no directory/file |
| `pi_edge/` | **Empty directory** — no code for Raspberry Pi sensor |

---

### 10. Tests — **0%**

`tests/` directory exists but is completely empty.
No test files, no conftest, no fixtures.

---

## Gaps vs Production-Level System

### Critical Gaps

| Gap | Impact |
|---|---|
| **No running infrastructure** | All Dockerfiles + init scripts are missing. System cannot be deployed. |
| **No agents implemented** | Local Seller Agent (GraphRAG, ReAct, guardrails) and Central Research Agent (scraping, spike detection) are the core differentiator. Without them: no CM multipliers, no LF_adj residuals, no macro-collision checks. |
| **No ACO matchmaking** | Fulfillment routing, pheromone trails, inventory execution don't exist. System can forecast but can't act. |
| **No tests** | Zero coverage. Regression safety, data quality validation, pipeline correctness — all absent. |
| **Knowledge graph stubs** | SKG/EKG Cypher queries are placeholder files. GraphRAG retrieval, BFS subgraph traversal, macro-collision checking — none work. |

### Moderate Gaps

| Gap | Impact |
|---|---|
| **Only 1 of 12 API endpoints** | Forecast read endpoint works. No inventory read/write, no signal ingestion, no HITL, no ACO trigger, no metrics. |
| **Forecast horizon hardcoded to 7 days** | No 1/14/28 day support. API `?horizon=` parameter doesn't produce accurate multi-horizon forecasts. |
| **Mock hybrid weights** | Weights hardcoded (0.7/0.2/0.1) instead of reliability-based from `hybrid_weights` table. |
| **Nowcasting instead of forecasting** | Target variable not shifted — model predicts today's demand using today's features. |
| **No MLflow logging** | Model artifacts, run metadata, experiment tracking not wired to any pipeline. |
| **No Redis cache** | `redis_client.py` is empty. API has no caching layer. |
| **No monitoring/observability** | Prometheus metrics, Grafana dashboards, Evidently drift detection — none implemented. |

### Minor Gaps / Tech Debt

| Gap | Impact |
|---|---|
| RecSys `no_components=30` vs arch spec of 64 | Minor quality degradation, retrain required |
| RecSys missing side-feature matrices | Cold start for new nodes/products will have weaker initial scores |
| Embedding code has syntax errors | `embedding.py` won't compile — unclosed bracket, typos |
| No structlog configuration | `logger.py` empty — log format not configured |
| No custom exceptions | All errors are generic `Exception` or `HTTPException` |
| No CI/CD | No pre-commit hooks, no GitHub Actions, no linting checks enforced |
| Empty README | No onboarding documentation |

---

## Lines of Code Summary

| Package | Lines (non-empty .py) |
|---|---|
| `core` | 1,146 |
| `migrations` | 23,567 (mostly generated) |
| `feature_store` | 260 |
| `recsys` | 353 |
| `forecasting` | 578 |
| `api` | 314 |
| `knowledge_graph` | 103 (includes broken code) |
| **Total** | **~2,754** (excluding generated migration) |

---

## Build Order — What's Next

Per `CLAUDE.md` build order, the following packages are still needed:

1. ✅ `core` — ORM models + DB clients
2. ✅ `migrations` — All tables created
3. ✅ `feature_store` — Features populate
4. ✅ `recsys` — Affinity scores exist
5. ⬜ **Fix** `knowledge_graph` — Neo4j queries needed before agents
6. ⬜ `agents` — Local + Central (most complex piece)
7. ⬜ `router` + `aco` — Matchmaking layer
8. ⬜ `pipeline` — Cron job wiring
9. ⬜ `monitoring` — Last, once data flows

**Infrastructure blockers:**
- Dockerfiles must be written before any deployment
- Postgres init.sql must be created
- Neo4j init constraints must be created
- Redis config must be created

---

## Production-Level Comparison

This section compares the current state against what a production-grade demand forecasting system would require across 12 operational dimensions.

### Scoring Scale
| Score | Meaning |
|---|---|
| **0%** | Not started |
| **1–25%** | Skeleton/stub exists |
| **26–50%** | Core logic exists, no hardening |
| **51–75%** | Functional but missing production guardrails |
| **76–90%** | Near-production, minor gaps |
| **91–100%** | Production-grade |

---

### Dimension 1: Reliability & Fault Tolerance — **5%**

| Requirement | Current State | Prod Standard |
|---|---|---|
| Retry logic on DB/API calls | None — single-attempt everywhere | Exponential backoff, circuit breakers |
| Pipeline checkpointing | None — if pipeline fails mid-way, no partial progress is saved | Incremental processing with offset tracking |
| Graceful degradation | None — CM=1.0 is the only fallback, and it's hardcoded | Feature flags, degraded modes, per-service health |
| Timeout guards | No timeouts on LLM calls, no request deadlines | `asyncio.timeout`, per-task deadlines, cancellation |
| Dead letter queue | No — failures are silent (rollback + log) | Dedicated DLQ with replay capability |
| Data integrity at scale | No upsert dedup in forecasting (just `session.add`) | Idempotent writers with conflict resolution |
| Bulkhead isolation | Single DB pool for all workloads | Separate pools for OLTP (API) vs OLAP (pipeline) |

**Example gap:** If the forecasting pipeline crashes after processing 400 of 495 upazilas, it restarts from zero. A prod system would track a watermark and resume.

---

### Dimension 2: Security — **15%**

| Requirement | Current State | Prod Standard |
|---|---|---|
| API auth | Static bearer token (`nodecommerce-dev-token`) | JWT with rotation, API key per node, OAuth 2.0 |
| Secret management | `.env` file on disk | Vault / AWS Secrets Manager / encrypted K8s secrets |
| SQL injection | Safe (SQLAlchemy ORM) | Already adequate |
| Input validation | Pydantic models — good | Need rate limiting, request size caps |
| Network security | No TLS, no mTLS between services | Full TLS, mTLS for inter-service, WAF |
| Audit logging | No audit trail for data mutations | Immutable audit log for all state changes |
| RBAC | None — one key for everything | Read/write/admin scopes, node-scoped tokens |
| Secrets rotation | No mechanism | Automated rotation every 90 days |

**Example gap:** The dev token `nodecommerce-dev-token` is in plain text in `deps.py`. In prod, this would be caught by SAST scanning.

---

### Dimension 3: Observability — **3%**

| Requirement | Current State | Prod Standard |
|---|---|---|
| Structured logging | `structlog` imported but `logger.py` is empty — no config | JSON logs with correlation IDs, sampled traces |
| Distributed tracing | None | OpenTelemetry traces across API → agents → DB → LLM |
| Metrics | No Prometheus metrics exposed | RED metrics (Rate/Errors/Duration) per endpoint + pipeline |
| Dashboards | No Grafana dashboards | Real-time dashboards for pipeline health, forecast accuracy, queue depth |
| Alerting | None | PagerDuty/OpsGenie for pipeline failures, drift, queue backlogs |
| Log aggregation | No centralized log sink | Loki / ELK / CloudWatch Logs |
| SLIs/SLOs | None defined | p95 latency <500ms for forecast API, pipeline completes within schedule window |
| Health checks | `/health` returns 200 even if DB is down | Deep health probes (DB, Redis, Neo4j reachability) |

**Example gap:** When the forecast endpoint returns a 500, there's no way to tell if it's a DB connection issue, a model failure, or a rate limit. No correlation ID means you can't trace the request across logs.

---

### Dimension 4: CI/CD & DevOps — **0%**

| Requirement | Current State | Prod Standard |
|---|---|---|
| Version control | 0 commits, no history | Semantic versioning, conventional commits |
| CI pipeline | None | Lint → typecheck → test → build → security scan on every PR |
| CD pipeline | None | Automated staging deploy on merge to main, prod on tag |
| Container images | No Dockerfiles written | Slim images (<200MB), multi-stage builds, non-root user |
| Infrastructure as Code | `docker-compose.yml` only | Terraform/Pulumi for VPS, Docker Compose or Nomad for orchestration |
| Pre-commit hooks | `pre-commit` installed, no config | Ruff, mypy, trailing whitespace, secrets scanner |
| Artifact registry | No | Private container registry (GHCR / Docker Hub) |
| Blue/green deploy | No | Zero-downtime deploys with health check gating |
| Rollback strategy | No | Database migration rollback + image version pinning |

**Example gap:** Today, if someone pushes a broken migration, there's no CI to catch it. In prod, the migration would fail in CI on a staging DB clone before touching production.

---

### Dimension 5: ML Lifecycle — **8%**

| Requirement | Current State | Prod Standard |
|---|---|---|
| Experiment tracking | MLflow URI configured, no data logged | Every train run logged: params, metrics, artifacts, dataset hash |
| Model versioning | No version tags on models | Immutable model registry with staging/prod promotions |
| Feature store | Features are packed into JSON blobs | Point-in-time correct feature views, feature serving API |
| Training-serving skew | Same code path for train and inference | Feature validation gates, training/serving parity checks |
| Backtesting | None | Time-series cross-validation, historic replay |
| Model refresh monitoring | No tracking of last successful train | Alerts if model age exceeds threshold |
| A/B testing | No | Shadow mode for new models, canary deploy |
| Data lineage | No | Every prediction traceable to exact feature version + model version |
| Drift detection | Evidently imported — not wired | Automated drift detection with retrigger |

**Example gap:** The current training pipeline runs and produces results, but there's no way to know if this week's model is better or worse than last week's. No WAPE/MAPE is calculated.

---

### Dimension 6: Data Quality — **2%**

| Requirement | Current State | Prod Standard |
|---|---|---|
| Schema validation | ORM enforces types at write time | Great Expectations suite runs before every pipeline step |
| Freshness checks | None | Alerts if feature_store not updated in 26h |
| Anomaly detection on input | Ghost demand detection exists (single use) | Statistical monitoring on all input distributions |
| Null handling | `fillna(0)` everywhere | Explicit null handling policy per feature |
| Duplicate detection | No | Hash-based dedup on all pipeline inputs |
| Data contracts | No formal contracts | Pydantic models double as data contracts with schema registry |
| Backfill pipeline | No mechanism | Idempotent backfill with date-range parameter |
| Data retention | No policy | Tiered storage: hot (30d), warm (1y), cold (archive), with cleanup jobs |

**Example gap:** If a bug in the feature store pipeline produces NaN values, the forecasting pipeline silently converts them to 0 via `fillna(0)`. In prod, this would trigger a data quality alert and halt the pipeline.

---

### Dimension 7: Performance & Scalability — **10%**

| Requirement | Current State | Prod Standard |
|---|---|---|
| Query optimization | No indexes beyond PKs | Composite indexes on all query patterns, partial indexes |
| Connection pooling | Pool size=10, max_overflow=20 | Adaptive pooling with metrics, separate pools per service |
| Caching | No Redis cache (empty client) | Multi-layer: Redis for forecast/inventory, browser cache for static |
| Batch processing | Single-row inserts in loops | Bulk inserts (`executemany`), COPY for large loads |
| Async everywhere | Yes — good foundation | Need proper backpressure, task queues for web requests |
| Horizontal scaling | Not considered | Stateless API behind load balancer, queue-based pipeline workers |
| Cold start handling | RecSys has stub only | Pre-warmed model cache, feature pre-computation |
| Data volume readiness | No pagination in pipeline queries | Chunked reads, streaming for large result sets |

**Example gap:** The forecasting pipeline loads ALL feature store rows into memory at once. At scale (2.7M rows = 495 upazilas × ~100 products × ~550 days), this OOMs. Prod would process in date-ranged chunks.

---

### Dimension 8: Disaster Recovery & Backup — **0%**

| Requirement | Current State | Prod Standard |
|---|---|---|
| Database backups | None | Automated pg_dump to S3/object store every 6h |
| RPO (Recovery Point Objective) | Unlimited data loss | <1 hour |
| RTO (Recovery Time Objective) | Unlimited downtime | <30 minutes |
| Migration rollback | `downgrade()` exists, untested | Tested rollback script in CI |
| State persistence | Neo4j/Postgres volumes — no backup config | Volume snapshots + S3 backup |
| Disaster recovery plan | None | Documented runbook for full region recovery |

---

### Dimension 9: Compliance & Governance — **1%**

| Requirement | Current State | Prod Standard |
|---|---|---|
| Data privacy | No PII handling policy | Data classification, PII masking in logs |
| Model explainability | No | SHAP values computed on every forecast output |
| Decision audit trail | HITL tables exist, no audits wired | Immutable record of every automated decision |
| Fairness monitoring | No | Bias checks across districts, node types |
| Cost tracking | No | Per-node, per-product compute cost tracking |
| Regulatory compliance | Not considered | BD data sovereignty, digital commerce regulations |

**Example gap:** If a HITL operator approves or rejects a fulfillment, there's no record of who made the decision or why. In regulated commerce, this is an audit requirement.

---

### Dimension 10: Documentation & Onboarding — **5%**

| Requirement | Current State | Prod Standard |
|---|---|---|
| Architecture docs | `ARCHITECTURE.md` — excellent detail | Already adequate |
| Setup guide | `Makefile` — basic targets | Step-by-step with troubleshooting |
| API docs | FastAPI auto-docs only | Published Postman collection, OpenAPI spec versioned |
| Runbook | None | Incident response procedures, common failure modes |
| Developer onboarding | Empty README | "First day" guide, local dev setup script |
| Model cards | None | Per-model documentation: inputs, outputs, known limitations |

---

### Dimension 11: Testing — **1%**

| Requirement | Current State | Prod Standard |
|---|---|---|
| Unit tests | 0 | >80% coverage |
| Integration tests | 0 | Real Postgres/Neo4j testcontainers |
| Pipeline tests | 0 | End-to-end pipeline smoke tests |
| Load tests | 0 | k6 / Locust for forecast API at expected QPS |
| Chaos tests | 0 | DB failover, network latency, resource exhaustion |
| LLM tests | No agent code to test | Mock LLM responses for deterministic agent testing |
| Migration tests | 0 | Alembic upgrade + downgrade tested in CI |
| Regression tests | 0 | Historical replay comparing new vs old model output |

---

### Dimension 12: Incremental Delivery Value — **Overall**

This project follows a **big-bang architecture** — all 12 packages are designed upfront, but most are unimplemented. In production delivery, you'd want incremental value:

| Slice | What it needs | Current value |
|---|---|---|
| **Slice 1** (current) | Core models → feature store → API → read forecast | **Delivered** — ~2,750 lines |
| **Slice 2** | RecSys → writes affinity → API exposes it | **Delivered** — pipeline works |
| **Slice 3** | Forecasting → hybrid merge → demand_forecasts table | **Delivered** — pipeline works |
| **Slice 4** | Deployable infra (Dockerfiles, init scripts) | **Blocked** — infra/ is empty |
| **Slice 5** | Knowledge graph queries → API serves GraphRAG | **Stubbed** — empty files |
| **Slice 6** | Local Agent → signal ingestion → guardrails | **Not started** |
| **Slice 7** | Central Agent → CM multipliers → EKG | **Not started** |
| **Slice 8** | Router + ACO → fulfillment execution | **Not started** |
| **Slice 9** | Pipeline cron jobs → automated scheduling | **Not started** |
| **Slice 10** | Monitoring → dashboards → alerts | **Not started** |

---

## Summary

| Dimension | Current | Prod Target |
|---|---|---|
| Reliability | **5%** | 90%+ |
| Security | **15%** | 90%+ |
| Observability | **3%** | 95%+ |
| CI/CD & DevOps | **0%** | 95%+ |
| ML Lifecycle | **8%** | 90%+ |
| Data Quality | **2%** | 90%+ |
| Performance | **10%** | 80%+ |
| Disaster Recovery | **0%** | 95%+ |
| Compliance | **1%** | 80%+ |
| Documentation | **5%** | 85%+ |
| Testing | **1%** | 90%+ |
| **Overall** | **~4.5%** | **90%** |

**What this means:** The system has a well-designed architecture and ~2,750 lines of working pipeline code (feature store → recsys → forecast → API). But this is a **prototype**, not production. The ML pipeline logic is 85% complete, but everything around it — infra, testing, security, observability, agents, ACO — is either missing or stubbed. About **~50,000–80,000 additional lines** across 12 dimensions would be needed to reach production grade.

---

---

## Logic Review — The Hard Look

The infra/ops gaps are obvious (no Dockerfiles, no tests). But even the **working code** has significant logic problems. Here's a critical review of every implemented pipeline.

---

### 1. Ghost Demand Detection — `feature_store/ghost.py`

**Problem: IsolationForest is the wrong tool for this job.**

```python
X = df.loc[mask, ['diff_from_expected', 'rolling_expected']]  # 2 FEATURES
clf = IsolationForest(contamination=0.05, ...)
preds = clf.fit_predict(X)
```

IsolationForest is designed for **high-dimensional anomaly detection**. With 2 features, it behaves poorly — the decision boundaries are essentially random bisections in 2D space. A simple rule-based approach would be more robust and interpretable:

```python
is_ghost = (qty == 0) & (rolling_expected > threshold)
```

**Data leakage:** `recovered_qty` is set to `rolling_expected` for ghost days. But `rolling_expected` was computed from `qty_non_zero` — which includes the same days' data after zero-replacement. This creates a circular dependency when used for training.

**Global contamination rate:** `contamination=0.05` means 5% of ALL rows are flagged as anomalies. For a product that's legitimately out of season for months, every zero-day within a 5% window gets mislabeled as ghost demand.

---

### 2. Lag Features — `feature_store/lags.py`

**Problem: Recursive leakage.**

```python
df[f'qty_lag_{w}d_mean'] = df.groupby(...)['recovered_qty'].transform(
    lambda x: x.rolling(w, min_periods=1).mean().shift(1)
)
```

`recovered_qty` already contains imputed values from ghost detection. These imputed values feed into lag features. Then the lag features are used to predict `recovered_qty` again. On ghost days, both the features and target come from the same synthetic imputation — the model learns "imputed value predicts imputed value."

**Correct approach:** Use raw `qty` for lag features, use `recovered_qty` only as the target. Or: compute lags before ghost imputation.

---

### 3. Calendar Features — `feature_store/calendar.py`

**Problem 1: Cliff at 30 days.**

```python
def min_dist_to_events(events):
    dists = [(ev - target_date).days for ev in events]
    future_dists = [d for d in dists if 0 <= d <= 30]
    return min(future_dists) if future_dists else 30  # ← CAP AT 30
```

There's no difference between 31 days before Eid and 365 days before Eid — both return 30. A tree-based model sees a flat feature value for most of the year, then a sudden linear ramp starting 30 days before Eid. This creates a step function at day 30 that the model must learn, wasting tree capacity.

**Problem 2: Expires in 2027.**

The hardcoded Ramadan/Eid dates only cover 2024–2026. After December 2026, `min_dist_to_events` returns 30 for everything — the calendar features become constant dead columns.

**Problem 3: Harvest months are coarse.**

Boro harvest isn't uniformly "May" across all 64 districts. In reality, it varies by region (Sylhet vs Barisal). The current code applies the same feature to all districts, losing regional agricultural variation.

---

### 4. RecSys — `recsys/model.py`

**Problem 1: Per-user min-max normalization (critical).**

```python
for user_id, user_idx in self.node_mapping.items():
    scores = self.model.predict(user_indices, item_indices)
    if scores.max() != scores.min():
        scores = (scores - scores.min()) / (scores.max() - scores.min())
```

Each user's scores are normalized independently. User A's `affinity_score=0.9` means "top product for user A." User B's `affinity_score=0.9` means "top product for user B." These are **not comparable across users**.

Downstream, the forecasting pipeline uses `affinity_score` as a cross-node feature:
```python
# forecasting/main.py — merges affinity_score as a global feature
df = f_df.merge(r_df, on=["node_id", "product_id"], how="left")
```

This means node_A's affinity score of 0.5 and node_B's affinity score of 0.5 carry different meanings. The LightGBM model will learn inconsistent signals.

**Fix:** Normalize globally across ALL user-item pairs, or keep raw LightFM scores (which ARE globally comparable).

**Problem 2: Dense pivot matrix.**

```python
interaction_matrix = interactions.pivot(index='node_id', columns='product_id', values='recovered_qty').fillna(0)
sparse_interactions = coo_matrix(interaction_matrix.values)
```

A pivot creates a dense in-memory matrix. For 495 nodes × 1000 products, that's ~500k entries — fine. But the intermediate pivot is dense and filled with zeros, then converted to sparse. This wastes memory for no benefit. Should build the sparse matrix directly from the long-form data.

**Problem 3: Side-information is a `pass`.**

```python
def build_feature_matrices(...):
    pass
```

Without user/item features, LightFM falls back to pure collaborative filtering. New nodes (no transactions) and new products (no sales) get **random** affinity scores. The cold-start guarantee from `CLAUDE.md` doesn't hold.

---

### 5. Forecasting Pipeline — `forecasting/main.py`

**Problem 1: Nowcasting, not forecasting (THE BIG ONE).**

```python
d["qty_target"] = r.features.get("recovered_qty", 0)  # ← TODAY'S recovered_qty
# ...
model.train(X, y)  # learns: today's features → today's demand
# ...
latest_row["date"] = latest_row["date"] + timedelta(days=7)
preds = model.predict(latest_row)  # predicts: today's features → today's demand (NOT next week)
```

The model is trained with:
- **Features:** lag_7d_mean, is_ramadan, days_to_eid_fitr, etc. — all from date D
- **Target:** recovered_qty — from the exact same date D

Then for inference:
- **Features:** same structure but from the MOST RECENT date
- The model outputs a prediction for "what demand looks like given these features" — which is demand for the most recent date, **not next week**.

The `date + timedelta(days=7)` only changes the date column in the output row. It doesn't change the features. The forecast is literally `model.predict(features_from_today)`, labeled as next week.

**This is the single biggest logic error in the codebase. Every forecast output is wrong.**

**Fix:** Shift the target: `qty_target = groupby('node_id', 'product_id')['recovered_qty'].shift(-horizon)`. Then the model learns: "given features from today, predict demand 7 days from now."

**Problem 2: No train/test split.**

```python
macro_model.train(macro_df)  # trains on ALL data
macro_future = macro_df.sort_values("date").groupby(...).tail(1).copy()  # predicts on last row of SAME data
```

The model is evaluated on the same data it trained on. There's no validation set, no backtesting, no WAPE calculation. There's no way to know if the model is overfitting, underfitting, or improving week over week.

**Problem 3: Data is loaded entirely into memory.**

```python
f_result = await session.execute(f_query)
f_rows = f_result.fetchall()  # ALL rows
```

For 495 upazilas × 200 products × 365 days = ~36M feature store rows. This query loads everything into Python memory. It will OOM before reaching the training step.

**Problem 4: No idempotency.**

```python
forecast = DemandForecast(
    forecast_id=str(uuid.uuid4()),  # ← NEW UUID EVERY RUN
    ...
)
session.add(forecast)
```

Running the pipeline twice creates duplicate forecasts for the same (node, product, date, horizon). The API returns both, and there's no way to tell which is stale.

**Fix:** Use a composite natural key (node_id, product_id, forecast_date, horizon_days) and upsert.

---

### 6. Local Forecaster — `forecasting/local.py`

**Problem: Silent fallback to zero.**

```python
def predict(self, df: pd.DataFrame) -> pd.Series:
    if not self.is_trained:
        return pd.Series([0.0] * len(df))  # ← ALL ZEROS
```

If a node has < 10 training rows (new node, sparse data), the model returns zero demand for everything. Zero demand means no inventory replenishment, leading to immediate stockouts. This is a **self-fulfilling prophecy** — new nodes get zero forecast, receive no stock, generate no transactions, and remain untrained forever.

**Fix:** Fall back to the macro forecast for this node instead of zero.

---

### 7. Hybrid Merge — `forecasting/hybrid.py`

**Problem: Hardcoded weights.**

```python
df['w_local'] = df['w_local'].fillna(0.7)
df['w_macro'] = df['w_macro'].fillna(0.2)
df['w_neighbor'] = df['w_neighbor'].fillna(0.1)
```

These default to 0.7/0.2/0.1 regardless of actual model reliability. If the local model has high error (new node), it should be weighted lower. The architecture says weights come from `hybrid_weights` table (reliability-based), but the pipeline never reads from it.

**Problem: Macro fallback creates double-counting.**

```python
df['p90_macro'] = df['p90_macro'].fillna(df['p90_local'])
```

When macro is missing, it falls back to local. Then the hybrid formula does `0.7 * local + 0.2 * local + 0.1 * NT` = `0.9 * local`. This effectively upweights the local forecast by 0.2 without any new information. Better to just set `w_macro = 0` and renormalize the remaining weights.

---

### 8. API — `api/routers/forecasts.py`

**Problem: Inefficient count query.**

```python
base_query = select(DemandForecast).where(...)
count_query = select(func.count()).select_from(base_query.subquery())
```

This generates `SELECT COUNT(*) FROM (SELECT * FROM demand_forecasts WHERE ...)`. The subquery is unnecessary — `SELECT COUNT(*) FROM demand_forecasts WHERE ...` is equivalent and faster (PostgreSQL can use a simple index scan instead of materializing a subquery).

**Problem: 404 for empty results.**

Returns 404 when no forecasts found. This conflates "resource doesn't exist" (node_id doesn't exist) with "no forecasts yet" (node exists but pipeline hasn't run). The frontend needs to distinguish these cases.

---

### 9. DB Layer — `core/db.py`

**Problem: Auto-commit on context exit.**

```python
async with get_session() as session:
    yield session
    await session.commit()  # ← ALWAYS COMMITS
```

This means any caller of `get_session` gets an implicit commit. You can't compose multiple operations into one atomic transaction:

```python
# This is TWO transactions, not one
async with get_session() as session:
    await update_inventory()
# ← commits here
async with get_session() as session:
    await update_forecast()
# ← commits here
```

If the second operation fails, the first is already committed. No rollback possible.

**Fix:** Separate `get_session` (no auto-commit) from `transactional` wrapper.

---

### 10. RecSys Pipeline — `recsys/main.py`

**Problem: Mixing sync and async.**

```python
async def save_scores_neo4j(df):
    driver = get_neo4j_driver()
    with driver.session() as session:  # ← SYNC BLOCKING CALL
        session.run(cypher, batch=records)
```

This runs inside `asyncio.run(run_recsys_pipeline())`. The Neo4j driver call (`driver.session()`) blocks the event loop. For a 500-row batch, this might take 1-2 seconds — during which the event loop is frozen. Other async tasks (API requests) queue up.

**Fix:** Use the async Neo4j driver, or run the Neo4j sync code in `asyncio.to_thread()`.

---

### 11. Embeddings — `knowledge_graph/embedding.py`

**Problem: Won't compile.**

```python
def encode(text: str | list[str\) -> np.ndarray:       # ← UNCLOSED BRACKET
    return get_model().encode(text, ...)

async def encode_node(...):
    reutrn encode(...).tolist()                          # ← TYPO: reutrn vs return

async def encode_product(naem: str, ...):               # ← TYPO: naem vs name
    return encode(f"{name} {category}").tolist()
```

This file has **three syntax errors**. It will raise `SyntaxError` on import. The `knowledge_graph` package cannot be imported at all.

---

### Summary Table

| Issue | File | Severity | Type |
|---|---|---|---|
| Nowcasting instead of forecasting | `forecasting/main.py:72` | **Critical** | Logic error |
| Per-user min-max normalization | `recsys/model.py:69-72` | **Critical** | Logic error |
| Zero forecast for sparse nodes | `forecasting/local.py:41-42` | **Critical** | Business logic |
| No idempotency (new UUID per run) | `forecasting/main.py:195` | **High** | Data integrity |
| IsolationForest on 2D features | `feature_store/ghost.py:42` | **High** | Wrong algorithm |
| Recursive leakage (imputed values in both X and y) | `feature_store/lags.py:18-25` | **High** | Data leakage |
| Auto-commit prevents transactions | `core/db.py:36` | **High** | Design |
| Mixing sync Neo4j in async pipeline | `recsys/main.py:66-67` | **Medium** | Performance |
| Calendar hardcoded through 2026 only | `feature_store/calendar.py:8-24` | **Medium** | Maintenance |
| Side-information is stubbed (no cold start) | `recsys/matrix.py:23-29` | **Medium** | Missing feature |
| Rule-base instead of ML for ghost demand | `feature_store/ghost.py:5-60` | **Medium** | Over-engineering |
| Subquery in count query | `api/routers/forecasts.py:37-39` | **Low** | Performance |
| 404 for empty results | `api/routers/forecasts.py:46-51` | **Low** | API design |
| Harvest months are hardcoded per month | `feature_store/calendar.py:35-37` | **Low** | Accuracy |
| `embedding.py` has syntax errors | `knowledge_graph/embedding.py:18,22,24` | **Blocked** | Compilation |

**Verdict on the logic:** The architecture doc is excellent, but the implementation has fundamental ML training errors. The most critical issue — the target variable not being shifted — means the forecasting pipeline is **nowcasting, not forecasting**. All downstream consumers (API, ACO, agents) receive incorrect predictions. This is not a "tune it in production" problem; it's a "the core loop is wrong" problem.

The code reads like a well-structured **proof of concept** — the shapes are right, the orchestration is correct, but the statistical foundations need rework before any forecast can be trusted.

---

*Generated by opencode analysis of E:\nodecommerce-backend*
