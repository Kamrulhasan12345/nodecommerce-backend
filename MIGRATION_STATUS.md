# v3 Migration Status

> Generated: 2026-06-10
> Target: 3-Tier Reseller Network — features as LightGBM inputs, no post-hoc overrides
> Sprint 1 complete: 10 items → 29 done / 15 remaining (~66%)

---

## Overall Progress: ~66%

| Phase | Status | Items Done | Items Remaining |
|-------|--------|-----------|-----------------|
| 1 Terminology | ✅ Done | 3 | 0 |
| 2 PostgreSQL Schema | ⚠️ Partial | Models done | No Alembic script |
| 3 Neo4j Schema | ✅ Done | 4 | 0 |
| 4 Agent Rewrite | ✅ Done | 8 | 1 (daily_central_agent job) |
| 5 Forecasting Rewrite | ✅ Done | 6 | 0 |
| 6 Feature Store | ⚠️ Partial | Writer, aggregators, event_features, lags | FAISS, graph features, warm/cool/cold, calendar |
| 7 Pipeline Jobs | ⚠️ Partial | 2 new jobs, trust removed | Central agent job, DAG updates, seed data |
| 8 API Endpoints | ⚠️ Partial | Forecasts+SHAP, dashboard, health | Signal endpoint, new agent/signal route |
| 9 Configuration | ⚠️ Partial | Agent config added | 15+ missing v3 settings |
| 10 E2E Validation | ❌ Not started | 0 | Alembic script, dry run |

---

## ✅ Done (29 items)

### Phase 1 — Terminology
- [x] SQLAlchemy models renamed: `node_id`→`upazila_id`, `forecast_date`→`period`, etc.
- [x] `FeatureStore`: JSON blob → 94 typed columns across 10 groups (agent group removed — post-model adjustment)
- [x] `AgentTrust` model removed

### Phase 3 — Neo4j Schema (Sprint 1.2)
- [x] `schema.py`: Constraints for `District`, `Upazila`, `LocalReseller`, `Product`, `HistoricalEvent`, `ActiveEvent`
- [x] `ekg/query.py`: 4 sub-queries (WITHIN_DISTRICT, SAME_CLUSTER, EventHistory with SIMILAR_TO, CO_DEMANDED) + GraphRagCache aggregates + event history stats for bounds
- [x] `ekg/writer.py`: 15 write functions for all v3 node/edge types with batch variants
- [x] `materialize.py`: Upserts v3 nodes, WITHIN_DISTRICT edges, STOCKED_AT edges; computes GraphRagCache via sub-queries (neighbor_di_mean, neighbor_demand_corr_mean, top_co_demand_corr)

### Phase 4 — Agent: Local
- [x] `local/agent.py`: LLM produces `requested_qty`, `surplus_qty`, `current_stock`, `sales_rate`, `confidence` instead of multiplier
- [x] `local/kg_writeback.py`: Writes typed `AgentSignal` rows, Neo4j `PastSignal` with `requested_qty`/`surplus_qty`
- [x] `local/guardrails.py`: Feature-based checks (qty sanity) instead of multiplier caps
- [x] `local/graph_rag.py` (Sprint 1.5): Removed multiplier reads, updated to v3 SKG queries (STOCKED_AT instead of AFFINITY, LocalReseller/Upazila labels)
- [x] `orchestrator.py`: Routes typed feature signals
- [x] `config.py`: Added `LOCAL_AGENT_MAX_REQUESTED_QTY`
- [x] `trust.py`: Deleted (accuracy tracked as `trust_score` EMA — post-model adjustment)

### Phase 4 — Agent: Central (Sprint 1.3-1.4)
- [x] `central/agent.py`: LLM produces event features (event_type/subtype/confidence/impact_possibility), not multipliers. Guards against empty EventHistory (impacts_possibility ≤ 0.1). Writes ActiveEvent nodes.
- [x] `central/kg_writeback.py`: No multiplier functions. `write_active_event()` creates ActiveEvent + AFFECTS_UPAZILA edges.
- [x] `central/guardrails.py`: Impact_possibility scaling, no multiplier caps.
- [x] `memory/long_term.py`: `ltm_store_ekg_event()` uses new writer functions (upsert_active_event), no old EventNode/IMPACTS/AFFECTS.

### Phase 5 — Forecasting
- [x] `inference.py`: No blend formula. Direct F_base from LightGBM, SHAP TreeExplainer decomposition (baseline + 6 SHAP groups: ts, upazila, holiday, event, affinity, calendar — no agent SHAP since f_agent_* removed), trust-weighted post-model Δ_agent, P75/P90 from `cv_error × (1 + cold_penalty)`
- [x] `model.py`: Params updated (700 trees, 31 leaves, 0.04 lr, 0.4 reg_lambda)
- [x] `trainer.py`: Uses `f_ts_lag_1` target, updated qstar call
- [x] `qstar.py`: Computes `cv_error`, uses new model fields (`product_id` PK, `n_obs`, `cv_error`, `computed_date`)
- [x] `fetch.py`: Reads typed `FeatureStore` columns instead of JSON

### Phase 6 — Feature Store
- [x] `writer.py`: Maps legacy feature compute outputs to new typed columns
- [x] `agent_aggregator.py`: New — aggregates agent signals for monitoring/debugging (no FeatureStore write; signals drive post-model trust-weighted adjustment)
- [x] `event_features.py`: New — converts central findings to typed event features
- [x] `lags.py` (Sprint 1.1): 13 TS features from d_corrected — sparse lags at 1/2/4/8/12/52, rolling mean/std at 7/14, yoy_ratio, trend_slope, obs_count

### Phase 7 — Pipeline Jobs
- [x] `daily_agent_features.py`: New pipeline job calling `aggregate_agent_features()`
- [x] `daily_event_features.py`: New pipeline job calling `compute_event_features()`
- [x] `hourly_graphrag.py`: Removed `compute_trust_scores()` call

### Phase 8 — API
- [x] `forecasts.py`: SHAP decomposition in explain mode, new response model
- [x] `models.py`: Response models with F_P50/F_P75/F_P90/IW + SHAP decomposition
- [x] `dashboard.py`: Updated 4 raw-SQL queries to use new column names
- [x] `health_check.py`: Replaced `AgentTrust` check with `AgentSignal` freshness check

### Phase 4 — Cross-project Fixes
- [x] SKG `writer.py`/`query.py`: Changed `multiplier`→`requested_qty`/`surplus_qty` on Neo4j `PastSignal`; updated to v3 labels (LocalReseller, Upazila, STOCKED_AT, PAST_SIGNAL, etc.)
- [x] `router/fast_path.py`, `router/router.py`: `DemandForecast.node_id`→`.upazila_id`, `.blended_qty`→`.F_P50`
- [x] `central/spike.py`: Updated queries to use new column names
- [x] `dag_daily_data_quality.py`: Updated column names
- [x] `agents/__init__.py`: Removed `compute_trust_scores` import

### Phase 4 — Log-Normal EM Imputation (Sprint 1.1)
- [x] `forecasting/impute.py`: Log-normal EM `log(d_true) ∼ N(μ, σ²)`, E-step uses truncated normal correction in log-space, capped at `exp(50)`, outputs `d_corrected` column via explicit NaN pass-through

---

## ❌ Not Done (15 items)

### Cluster 2 — Remaining Central Agent Work
| # | File | Problem |
|---|------|---------|
| 9 | `pipeline/jobs/daily_central_agent.py` | Just runs old central agent. Doesn't trigger event feature computation after agent completes. |

### Cluster 3 — Feature Pipeline (missing steps)
| # | File | Problem |
|---|------|---------|
| 11 | `feature_store/calendar.py` | Produces simple booleans + day distances. Doesn't populate `f_holiday_eid_adha_*` typed columns with effect/lead_lag/uncertainty/impact_poss. |
| 12 | **Missing: FAISS cold-start** | No FAISS index building. No orphan upazila fallback. No on-the-fly embedding + search. |
| 13 | **Missing: Graph features** | No module to compute `f_graph_mean_di_district_nbrs`, `f_graph_mean_demand_corr`, `f_graph_top_co_demand_corr`, `f_graph_co_demand_velocity` from Neo4j sub-queries A/B/D. |
| 14 | **Missing: Warm/cool/cold logic** | No classification logic. No cold-penalty integration with P75/P90 computation. |
| 15 | `dag_daily_features.py` | Doesn't trigger agent/event/graph feature computation. Only runs ghost→impute→lags→calendar. |

### Cluster 5 — API Endpoints (missing)
| # | File | Problem |
|---|------|---------|
| 17 | `api/routers/signal.py` | No integration with v3 aggregation pipeline. Imports old agent directly. |
| 18 | **Missing: POST /agent/signal** | No typed signal ingestion endpoint for v3 structured features. |

### Cluster 6 — Models & Seed Data (missing columns)
| # | File | Problem |
|---|------|---------|
| 19 | `core/models/layer4_agentic.py` | `LocalSignal` still has `proposed_multiplier`/`approved_multiplier`. Needs `upazila_id`, `features` JSONB, `n_resellers`, `aggregation_date`, `period`. |
| 20 | `pipeline/jobs/seed.py` | Missing `is_censored`/`censoring_point` on transactions, `sales_rate` on inventory_state, `cv_error` on products. |

### Cluster 7 — Monitoring (old column names)
| # | File | Problem |
|---|------|---------|
| 21 | `monitoring/data_quality.py` | References `node_id`, `features` blob, `p90_final` (old columns). |
| 22 | `monitoring/drift.py` | No v3 feature group awareness (10 groups). No SHAP drift monitoring. Single-score vs. multi-quantile. |
| 23 | `pipeline/jobs/monitor.py` | Missing agent accuracy and event coverage health checks. |

### Cluster 8 — Config & Infrastructure
| # | File | Problem |
|---|------|---------|
| 24 | `core/config.py` | Missing 15+ v3 settings: `COLD_START_MIN_OBS`, `COLD_START_NEIGHBOR_K`, `FAISS_INDEX_PATH`, `SHAP_ENABLED`, `FEEDBACK_ACCURACY_BETA`, `FEEDBACK_VELOCITY_BETA`, `EVENT_REFERENCE_DECAY`, `IW_CV_PENALTY_FACTOR`, `FEATURE_LEAKAGE_LAG_PERIODS`, `DRIFT_FEATURE_GROUPS`, `AGENT_N_TOTAL_RESELLERS`, `AGENT_SIGNAL_BIAS_BETA`, `AGENT_SIGNAL_CAP_HIGH`, `COLD_START_COOL_OBS`. |
| 25 | **Missing: Alembic script** | No migration script exists for v3 schema changes. |

---

## Remaining Work by Sprint

### Sprint 2 — Feature Pipeline
6. Extend `calendar.py` — 24 holiday typed columns with effect/lead_lag
7. Create FAISS cold-start module
8. Create graph feature module (Neo4j sub-queries A/B/D)
9. Update `dag_daily_features.py` — trigger agent/event/graph feature computation
10. Update `seed.py` — new columns
11. Update `layer4_agentic.py` — new LocalSignal columns

### Sprint 3 — Plumbing
12. Update `daily_central_agent.py` — trigger event feature computation
13. Update `signal.py` — typed ingestion + aggregation trigger
14. Create `POST /agent/signal` endpoint
15. Update `data_quality.py` — new column names
16. Update `drift.py` — feature group + SHAP drift
17. Update `monitor.py` — new health checks
18. Add all missing settings to `config.py`

### Sprint 4 — Validation
19. Write Alembic migration script
20. Run against staging
21. Re-run `scripts/v3_dry_run.py`

---

## Stale/Old Files Safe to Delete

### Old v1/v2 Architecture Docs
| File | Reason |
|------|--------|
| `docs/research/ARCHITECTURE_DEEP_DIVE_v1.md` | v1 architecture, superseded by v3 |
| `docs/research/AGENT_ARCHITECTURE_STRESS_TEST_v1.md` | v1 stress test, irrelevant |
| `docs/research/ARCHITECTURE_DRY_RUN_v1.md` | v1 dry run, irrelevant |
| `docs/research/REVIEW_RESPONSE_v1.md` | v1 review, irrelevant |
| `docs/research/FORECASTING_REARCHITECTURE_RESEARCH_v1.md` | v1 research, irrelevant |
| `docs/research/FIX_PLAN_v1.md` | v1 fix plan, irrelevant |
| `docs/research/AGENT_ARCHITECTURE_REDESIGN_v2.md` | v2 redesign, superseded by v3 |

### Old Schema Docs (pre-date v2)
| File | Reason |
|------|--------|
| `docs/schema_decisions/raw_business_data/_index.md` | Pre-v2 schema decisions |
| `docs/schema_decisions/raw_business_data/01_node_hierarchy_and_transactions.md` | Pre-v2 |
| `docs/schema_decisions/raw_business_data/README.md` | Pre-v2 |
| `docs/schema_decisions/raw_business_data/02_feature_store_exploration.md` | Pre-v2, references JSON blob feature store |

### Keep: These are still relevant
| File | Reason |
|------|--------|
| `ARCHITECTURE.md` | ✅ Current v3 architecture (already rewritten) |
| `IMPLEMENTATION_GUIDE.md` | ✅ v3 implementation details, DDL, formulas |
| `MIGRATION_GUIDE.md` | ✅ Phase-by-phase migration instructions |
| `scripts/v3_dry_run.py` | ✅ 10-test v3 simulation suite (66 tests) |
| `docs/research/ARCHITECTURE_FINAL_v3.md` | ✅ v3 final architecture, keep for reference |
| `docs/problem/PROBLEM_FRAMING.md` | ✅ Problem framing, domain-agnostic |
