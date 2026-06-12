# NodeCommerce v3 — Architecture & Implementation Guide

---

## 0. Codebase Structure

Monorepo at `nodecommerce-backend/`. Active v3 packages marked with ✅, legacy v2 with ⛔.

| Package | Status | Purpose |
|---|---|---|
| `packages/core/` | ✅ v3 | DB models (`layer1_raw`, `layer2_forecasting`, `layer5_central`), config, DB engine, session |
| `packages/api/` | ✅ v3 | FastAPI app: v3 dashboard, forecasts, health. Serves `investor.html` map UI |
| `packages/pipeline/` | ✅ v3 | Pipeline jobs (`daily_features`, `daily_inference`, `monitor`, etc.) + Airflow DAGs |
| `packages/forecasting/` | ✅ v3 | Feature engineering, inference (LightGBM predict + SHAP), trust update, training |
| `packages/agents/` | ✅ v3 | Local agent (conversation + signal extraction), central agent (spike + event detection) |
| `packages/feature_store/` | ✅ v3 | Feature computation: calendar, graph, holiday event features |
| `packages/knowledge_graph/` | ✅ v3 | Neo4j EKG queries, graph schema, GraphRAG retrieval |
| `packages/monitoring/` | ✅ v3 | Drift detection, data quality, health checks |
| `packages/aco/` | ⛔ v2 | Ant Colony Optimization routing (not part of v3) |
| `packages/router/` | ⛔ v2 | Fulfillment routing (not part of v3) |
| `data_generation/` | ⛔ v2 | Pre-v3 CSV generators (not used — use `seed.py` instead) |

### Key models

- `layer1_raw` — `Node`, `Product`, `Transaction`, `Customer`, `InventoryState`
- `layer2_forecasting` — `DemandForecast`, `FeatureStore`, `RecsysScore`, `LgbModel`, `GraphRagCache`, `AgentSignal`, `ResellerTrust`, `PipelineCheckpoint`
- `layer5_central` — `CentralFinding`
- `layer4_agentic` — `LocalSignal` (partial v3, still has some old nullable columns)
- `layer6_aco` — 10 ACO models (v2, DB tables exist but v3 pipeline never writes to them)

---

## 1. Architecture

### Design principle

LightGBM predicts base demand from 94 typed features (TS, calendar, holiday, graph, demographics). Agent signals are applied as a **post-model trust-weighted adjustment** — not as model features. This prevents the weekly-retrained model from being slow to adapt to today's reseller signals, and makes every reseller's impact measurable.

### Data flow

```
[Local reseller] → [Agent conversation] → [Agent signals]
                                                │
[Historical events] → [LLM queries EventHistory] → [Event features]
                                                │
              [Feature table row for (U,P,T)] ← (94 features, no agent)
                                                │
                        [LightGBM predicts F_base(U,P,T)]
                                                │
                    ┌───────────────────────────┘
                    ↓
          [Trust-weighted agent adjustment]
                    ↓
            [F_final = F_base + Δ_agent]
```

### Events are decoupled by type

Each event type gets its own feature group prefix. LightGBM learns separate importances for each.

| Event type | Feature prefix | Examples |
|---|---|---|
| Holiday | `f_holiday_*` | Eid ul-Adha, Eid ul-Fitr, Ramadan, Pahela Baishakh |
| Weather | `f_weather_*` | Cyclone, flood, heat wave |
| Supply | `f_supply_*` | Input shortage, logistics disruption |
| Economic | `f_economic_*` | Inflation, subsidy change |
| Social | `f_social_*` | Hartal/strike, mass gathering |

**Critical rule**: Agent signals never enter LightGBM. They are applied post-model as a transparent, trust-weighted line item.

---

## 2. Pipeline Jobs

### Active v3 jobs

These are defined in `packages/pipeline/src/pipeline/jobs/`. Each has a sync `main()` function that internally calls `asyncio.run()`.

| Job | Schedule | What it does |
|---|---|---|
| `daily_features.py` | Daily | Ghost → impute → compute lags → calendar features → write to `feature_store` |
| `daily_inference.py` | Daily | Load latest LightGBM model → predict F_base for all (U,P) → compute SHAP → apply trust-weighted agent adjustment → write `demand_forecasts` |
| `daily_central_agent.py` | Daily | Run central agent: spike detection, event classification → write `CentralFinding` |
| `daily_event_features.py` | Daily | Compute event features (holiday, weather, etc.) → write to `feature_store` |
| `hourly_graphrag.py` | Hourly | Query Neo4j EKG for graph features → write to `feature_store` |
| `weekly_recsys.py` | Weekly | Compute recsys affinity scores → write `recsys_scores` |
| `weekly_train.py` | Weekly | Retrain LightGBM on expanded data → write `lgb_model` |
| `monitor.py` | Daily | Coverage checks, data quality → write `PipelineCheckpoint` |

### Gaps

- `graph_features.py` exists in `feature_store/` but is **never called** by any pipeline job
- `forecasting/trust_update.py` is called by `daily_inference.py` but the trust score output isn't consumed by anything critical yet
- No FAISS cold-start module wired in (cold start uses simple sklearn fallback)

### Airflow DAGs

Defined in `packages/pipeline/src/pipeline/airflow/`. **Three are broken** — do not enable:

| DAG | Status | Problem |
|---|---|---|
| `dag_daily_cleanup.py` | ⚠️ BROKEN | Imports `layer6_execution` which doesn't exist (should be `layer6_aco`). Cleans v2 ACO tables that v3 never writes to. |
| `dag_daily_drift.py` | ⚠️ BROKEN | Uses `r.node_id`, `r.date`, `r.features` — v3 `FeatureStore` has none of these (uses `upazila_id`, `period`, 94 typed columns). Will SQL-error. |
| `dag_daily_data_quality.py` | ⚠️ BROKEN | Renames v3 columns (`upazila_id`→`node_id`, `period`→`date`, adds empty `features: {}`). `validate_feature_store()` expects `upazila_id` — will KeyError. |

Working DAGs: `dag_daily_features.py`, `dag_daily_inference.py`, `dag_weekly_macro_train.py`, `dag_weekly_recsys.py`, etc. — these call the job `main()` functions.

---

## 3. Seed Data

Entry point: `packages/pipeline/src/pipeline/jobs/seed.py`

### Commands

```bash
make seed-data-small    # Full seed: ~1.9M txns, all tables
make seed-dashboard     # Dashboard only: demand_forecasts, inventory_state, lgb_model, pipeline_checkpoints
```

### Flags

| Flag | Effect |
|---|---|
| `--drop` | Truncates ALL tables and re-seeds |
| `--small` | 467 upazilas × 20 products × ~188 days (not full 2 years) |
| `--months N` | Override date range to N months |
| `--dashboard` | Truncates only dashboard tables, seeds from existing nodes/products. Non-destructive, ~7s |

### What --dashboard seeds

| Table | Rows |
|---|---|
| `demand_forecasts` | ~29,640 (494 nodes × 20 products × 3 horizons) |
| `inventory_state` | ~9,880 (494 nodes × 20 products) |
| `lgb_model` | 3 |
| `pipeline_checkpoints` | 35 |

### SHAP decomposition in seed

Every forecast row includes realistic SHAP deltas:
- `delta_baseline`: 65–78% of F_P50
- `delta_ts`: ~7–10%
- `delta_upazila`: ~3–6%
- `delta_holiday`: ~1.5–5%
- `delta_event`: 0–3%
- `delta_affinity`: ~1.5–3%
- `delta_calendar`: ~1–2.5%
- `agent_adjustment`: ~2–4%

Sum ≈ F_P50 (within rounding).

### Inventory formula

```
stock = daily_demand × 10^uniform(-0.5, 0.5)
```

Log-normal around 1 day's cover — produces ~50% surplus, ~50% deficit nodes against forecast.

### Seed vs real pipeline discrepancies

These are intentional differences — seed exists to make the dashboard demoable without running the full ML pipeline:

| Aspect | Seed (`make seed-dashboard`) | Real pipeline |
|---|---|---|
| **SHAP deltas** | Generated for ALL rows (synthetic proportions of F_P50) | Computed via `shap.TreeExplainer` but only for first 200 rows per run (performance guard `_BACKGROUND_SIZE`) |
| **Demand data** | Synthetic log-normal noise around base_demand × district PF | Real transactions → censoring imputation → d_corrected |
| **Features** | Not generated (feature_store empty after seed) | Generated by `daily_features.py` → 94 typed columns → used for training + inference |
| **Model** | Dummy `_DummyLgb` that always predicts 50.0 | Real LightGBM trained by `weekly_train.py` on actual feature_store data |
| **Agent signals** | Not seeded (`agent_signals` table empty) | Produced by local agent from reseller conversations |
| **Quantiles** | P75/P90: random uniform multipliers on F_P50 | Derived from product-level `cv_error` via `_predict_quantiles()` |
| **Inventory** | Synthetic: `stock = daily × 10^uniform(-0.5, 0.5)` | Real inventory_state written by transaction processing |
| **Pipeline checkpoints** | Seeded with 7-day history of "completed" status | Written by each pipeline job on real run |

**Why this matters**: The dashboard shows SHAP breakdowns, surplus/deficit, and business metrics using seed data. After running the real pipeline, these numbers will change (they'll reflect actual model predictions and real transaction data). The seed is a static snapshot; the pipeline produces live, evolving forecasts.

---

## 4. API Endpoints

Base: FastAPI mounted at `/api/v1/dashboard` (router: `dashboard_v3.py`)

| Endpoint | Returns | Purpose |
|---|---|---|
| `GET /api/v1/dashboard/products` | `{products: [{product_id, name, category}]}` | Product dropdown |
| `GET /api/v1/dashboard/map?product_id=X&horizon=N` | `[{upazila_id, name, district, F_P50, F_P75, current_stock, surplus_deficit, ...}]` | Map markers with surplus/deficit |
| `GET /api/v1/dashboard/upazila/{id}/inventory?product_id=X` | `{inventory: [...], summary: {...}}` | Per-product inventory for side panel |
| `GET /api/v1/dashboard/upazila/{id}/explain?product_id=X` | `{F_P50, IW, period, components: {baseline, ts, upazila, holiday, event, affinity, calendar, agent_adjustment}}` | SHAP forecast decomposition |
| `GET /api/v1/dashboard/business-metrics` | `{total_value_at_risk_bdt, total_deficit_units, label_short}` | Aggregate ৳ value at risk |

Also mounted (some require auth token via `verify_token`):
| `GET /forecast/{upazila_id}/{product_id}?explain=true` | Full forecast history with SHAP | v3, requires token |
| `GET /dashboard/summary` | Pipeline status summary | Used by frontend for status indicator |

### Legacy v2 routers (still mounted, not v3)

| Router | Path | Status |
|---|---|---|
| `dashboard.py` | `/dashboard/*` | ⛔ Old tabbed dashboard |
| `inventory.py` | `/inventory/{node_id}` | ⛔ Old node-level inventory |
| `signal.py` | `/signal/*` | ⛔ Uses old agent directly |
| `aco.py` | `/aco/trigger` | ⛔ ACO routing |
| `hitl.py` | `/hitl/*` | ⛔ HITL tied to ACO |

---

## 5. Frontend

### Map dashboard — `investor.html`

Served at `/`. Single-page dashboard showing:
- Full-screen Leaflet map with CartoDB Dark tiles
- Circle markers per upazila, colored by surplus/deficit (red = shortage, green = surplus)
- Size scales as `sqrt(|surplus|) × 1.2`, min 6px, max 30px
- Click opens side panel with inventory + SHAP breakdown

### Upazila coordinates

File: `packages/api/src/api/static/data/upazilas.json`

Pre-processed from Wikidata extraction (497 raw → 496 deduped entries). Format:
```json
{"name": "Bagerhat Sadar", "lat": 22.6667, "lng": 89.8, "district": "Bagerhat"}
```

Frontend builds a compound lookup key `district|name` to handle 9 duplicate upazila names across districts (e.g., "Companiganj" exists in both Noakhali and Sylhet). Unmatched names (~30 out of 467) fall back to synthetic district-center scatter.

### Business metrics badge

Red badge in top bar: `৳2.6M at risk`. Computed by backend as `SUM(GREATEST(0, F_P50 - stock) × base_price)` across all products/upazilas.

### SHAP explain panel

Shown in side panel on upazila click. Horizontal bar chart with 8 components:
- Baseline (teal bar, largest)
- Time Series, Upazila, Holiday, Events, Affinity, Calendar (teal)
- Agent Adjustment (blue)
- Negative components in red

Percentages sum to ~100%. P50 shown at bottom with border-top separator.

### Color scheme

| Surplus | Color | Use |
|---|---|---|
| < -5000 | `#991B1B` | Severe shortage |
| < -1000 | `#DC2626` | Shortage |
| < 0 | `#FB923C` | Mild shortage |
| < 1000 | `#A3E635` | Mild surplus |
| < 5000 | `#22C55E` | Surplus |
| ≥ 5000 | `#059669` | High surplus |

---

## 6. Graph Schema v3

### Node types

**District, Upazila, Product, LocalReseller** — same as v2.

**HistoricalEvent** node — stores effect sizes observed from past events.

```
HistoricalEvent {
  id:               "HEVT-EID-ADHA-2023",
  event_type:       "holiday",
  subtype:          "eid_ul_adha",
  name:             "Eid ul-Adha 2023",
  start_date:       date("2023-06-28"),
  end_date:         date("2023-07-02"),
  scope:            "national",
  effects:          { "staple_grain": 0.371, "cooking_oil": 0.262, ... },
  lead_lag_profile: { "staple_grain": {"+3": 0.12, "+2": 0.21, ...} },
  effect_variance:  { "staple_grain": 0.04, ... },
  tier_modifiers:   { "urban": {"fresh_meat": 1.2}, ... },
  n_upazilas_observed: 487,
  data_quality:        0.94,
  last_updated:        datetime()
}
```

**ActiveEvent** node — current/upcoming events, linked to HistoricalEvent via SIMILAR_TO.

```
ActiveEvent {
  id:                "AEVT-EID-ADHA-2025",
  event_type:        "holiday",
  subtype:           "eid_ul_adha",
  name:              "Eid ul-Adha 2025",
  start_date:        date("2025-06-06"),
  end_date:          date("2025-06-10"),
  scope:             "national",
  source:            "bbs_calendar",
  confidence:        0.99,
  impact_possibility: 1.0,
  last_updated:      datetime()
}
```

### Edge types

| Edge | From → To | What it means |
|---|---|---|
| `SIMILAR_TO` | ActiveEvent → HistoricalEvent | "This upcoming event is like this past one" |
| `AFFECTS_UPAZILA` | ActiveEvent → Upazila | "This event affects this upazila" |
| `HAD_EVENT` | Upazila → HistoricalEvent | "This upazila experienced this past event" |

---

## 7. Event Feature Engineering

### How it works

The LLM does NOT predict demand. It computes a single number: "for this upcoming event, for this product category, for this upazila tier, what's the expected log-effect on demand?" This number goes into the feature table as one column. The model learns its weight.

### Step-by-step

1. **Query EventHistory** for similar past events.
2. **Compute weighted average effect** across past events. Weight by `data_quality` and recency.
3. **LLM adjusts within bounds**: can only scale historical mean within ±1.5σ. Cannot invent a new effect size.
4. **Multiply by `impact_possibility`** (1.0 for certain events like Eid, 0.7 for uncertain weather).
5. **Apply lead/lag**: how many weeks before/after event start is the forecast period?
6. **Write as feature columns**: effect, lead_lag, weeks_to_start, weeks_since_end, uncertainty, impact_possibility.

### ML note

When no event of a given type is active, all its features are 0.0 (not NULL). The model must see the absence of an event as a signal.

### Query fallback chain

```
1. Same subtype + quality gate → if found, use
2. Same event_type + quality gate → if found, use
3. Truly novel event → LLM produces low-confidence estimate, wide uncertainty bounds
```

---

## 8. Agent Signal Pipeline & Post-Model Adjustment

### What the agent produces

Daily, for each (upazila, product), the agent aggregates reseller signals:

| Metric | What it measures |
|---|---|
| `participation_rate` | Fraction of resellers who responded |
| `n_signals` | Raw count of signals |
| `requested_qty_total` | Sum of requested quantities |
| `requested_qty_mean` | Average per reseller |
| `requested_qty_cv` | Coefficient of variation (low = resellers agree) |
| `surplus_qty_total` | Total surplus reported |
| `mean_days_of_cover` | avg(current_stock / sales_rate) |
| `fraction_below_3day` | % of resellers with < 3 days cover |
| `fraction_stockout` | % currently stocked out |
| `surge_ratio` | Extrapolated total / historical baseline |
| `surge_coherence` | 1 - CV (high = resellers agree on direction) |

### Trust-weighted adjustment

```
Δ_agent = δ · (1 + trust_score) · surge_signal
F_final  = F_base + Δ_agent
```

Where:
- `F_base` = LightGBM's base prediction (94 features, no agent data)
- `surge_signal` = sign(surge_ratio - 1.0)
- `trust_score` ∈ [0, 1] — EMA of past forecast vs actual accuracy
- `δ` = step size tuned offline to minimize MAE

Trust score update (weekly):
```
accuracy = 1 - min(|estimate - actual| / actual, 1.0)
trust_score = 0.3 × accuracy + 0.7 × trust_score
```

### Leakage prevention

Agent signals for period T must be collected from BEFORE period T starts (`surge_ratio` from signals in window `[T-7, T)`). Naturally satisfied since adjustment is applied at prediction time, not during training.

---

## 9. LightGBM Feature Set v3

### Total: 94 features across 10 groups

| Group | Prefix | Count | What it captures |
|---|---|---|---|
| Time series | `f_ts_*` | 13 | Lags, rolling stats, YoY ratio, trend slope, obs count |
| Calendar | `f_cal_*` | 5 | Week of year, month, monsoon/cyclone season flags |
| Upazila | `f_upz_*` | 13 | Demand index, population, income, urban score, seasonality, cluster |
| Product | `f_prd_*` | 4 | Log price, price change, perishability, shelf life |
| Graph | `f_graph_*` | 4 | Neighborhood demand correlation, co-demand velocity |
| Holiday | `f_holiday_*` | 20 | 4 subtypes × 5 features (effect, lead_lag, weeks_to, weeks_since, uncertainty) |
| Weather | `f_weather_*` | 18 | 3 types × 6 features |
| Supply | `f_supply_*` | 8 | Disruption + price shock |
| Economic | `f_economic_*` | 5 | CPI, subsidy, trade |
| Social | `f_social_*` | 4 | Hartal activity, effect, uncertainty |

Agent features are **intentionally excluded** from LightGBM. Reseller signals are post-model (§8).

### Training

```
Target:          d_corrected(U, P, T) — censoring-corrected demand
Loss:            regression_l1 (MAE) — predicts median (P50)
n_estimators:    700
learning_rate:   0.04
num_leaves:      31
min_child_samples: 20
subsample:       0.8
colsample_bytree: 0.7
reg_alpha:       0.1
reg_lambda:      0.4
```

### Quantile derivation

```
P75 = P50 × (1 + cv_error_product)
P90 = P50 × (1 + 1.5 × cv_error_product)
```

### Allocation quantity

```
q* = c_short / (c_short + c_surplus)  → default 0.75 → P75
```

---

## 10. Decomposable Forecast Output

### Components

```
F(U,P,T) = F_base + Δ_agent

F_base = baseline + Δ_ts + Δ_upazila + Δ_holiday + Δ_event + Δ_affinity + Δ_calendar

Δ_agent = δ · (1 + trust_score) · surge_signal
```

8 components stored per forecast row:
| Column | Description |
|---|---|
| `delta_baseline` | Model's average prediction across training data |
| `delta_ts` | Recent demand history (lags, trends, rolling stats) |
| `delta_upazila` | Upazila characteristics (population, income, demand index) |
| `delta_holiday` | Upcoming holiday features (Eid, Ramadan, etc.) |
| `delta_event` | Active weather/supply/economic/social events |
| `delta_affinity` | Graph neighborhood / co-demand features |
| `delta_calendar` | Day-of-week / month effects |
| `agent_adjustment` | Post-model trust-weighted reseller signal adjustment |

### SHAP computation

`_compute_shap()` in `forecasting/inference.py` uses `shap.TreeExplainer` with `feature_perturbation="interventional"`. Background: 200 random training rows. Groups SHAP values by feature prefix.

**Performance guard**: Only computed for first row of each batch, until `_BACKGROUND_SIZE` (200) total rows. Remaining rows get `NULL` deltas.

### SHAP decomposition in seed

Seed generates synthetic SHAP for ALL rows (not just the first 200), so the dashboard explain panel renders correctly without running the full pipeline.

### Business metrics

```
total_value_at_risk = SUM(GREATEST(0, F_P50 - stock) × base_price)
for all (upazila, product) pairs with latest forecast
```

API returns formatted string e.g. `"৳2.6M at risk"` displayed in top bar of map dashboard.

---

## 11. Cold-Start

### Four scenarios

| Scenario | N_obs | Strategy |
|---|---|---|
| **Warm** | ≥ 52 weeks | Full feature set, model trusts its own lags |
| **Cool** | 10–51 weeks | All features work, shrinkage discounts demand index |
| **Cold** | 0 (no history) | FAISS imputation for lag features; event/agent features work normally |
| **Frozen** | 0, no similar upazila | Category-level prior; all optional features zero |

### How it works

For a cold upazila, `f_ts_*` features are imputed from similar warm upazilas (FAISS search using `z(U) ∈ ℝ^103` embedding: Node2Vec + φ(U)). `f_ts_obs_count` is set to 0 so the model knows these are imputed.

**Note**: FAISS cold-start is not fully wired in the current pipeline. The `daily_cold_start.py` job exists but uses sklearn fallback.

---

## 12. Legacy v2 (not part of v3 — not planned)

These packages/modules exist in the repo but are **not part of the v3 demand forecasting system**. They are explicitly **not planned** for v3 integration — v3 focuses exclusively on demand forecasting, agent signals, and inventory intelligence.

### Packages

| Package | What it does | Why not v3 |
|---|---|---|
| `packages/aco/` | Ant Colony Optimization — logistics routing engine, matchmaking, execution, feedback, reservations | Logistics routing is a separate product concern. v3 ends at "what stock is needed where" — not "how to ship it there." |
| `packages/router/` | Fulfillment routing — classifies orders as TRIVIAL/DEFERRED/CRITICAL/COMPLEX, handles HITL escalation | Same as ACO. No fulfillment routing planned. The forecast output (`demand_forecasts`) is the handoff point to any external logistics system. |

### ACO models in DB

`layer6_aco.py` defines 10 tables (`FulfillmentQueue`, `InventoryReservation`, `PheromoneTrail`, `AcoRun`, `AcoPath`, `AcoExecution`, `MarginSettlement`, `DeliveryManifest`, `NodeReliability`, `NodeFulfillmentRate`). These exist in the DB schema but v3 pipeline never writes to them.

### API routers still mounted

| Router | Path | Why still there |
|---|---|---|
| `aco.py` | `POST /aco/trigger` | Could be triggered manually for logistics runs |
| `hitl.py` | `GET /hitl/queue`, `POST /hitl/{id}/approve` | Tied to ACO workflow |
| `dashboard.py` | `/dashboard/*` | Old tabbed dashboard — v3 dashboard at `/api/v1/dashboard/*` replaces it |
| `inventory.py` | `/inventory/{node_id}` | Old node-level inventory |
| `signal.py` | `/signal/*` | Uses old agent directly instead of v3 pipeline |

### Static files

- `index.html` — old internal dashboard at `/internal`
- `js/app.js`, `css/style.css` — v1/v2 JS and CSS (not used by v3 dashboard)

### Broken Airflow DAGs

See §2 — `dag_daily_cleanup.py`, `dag_daily_drift.py`, `dag_daily_data_quality.py` all have v2 column references and will fail if enabled.

---

## 13. Infrastructure

### Scale estimates

| Dimension | Value |
|---|---|
| Forecast targets per period | ~49,500 (495 upazilas × 20 products × 5 horizons) |
| Feature columns per row | 94 |
| LLM calls/week for event features | ~90 (≤5 events × 6 categories × 3 tiers) |
| LLM calls at prediction time | Zero |
| FAISS index size | 495 × 103 floats ≈ 200KB |
| Feature store per period | 49,500 rows × 94 columns ≈ 18.5MB |
| Feature store per year | ~6.8GB |

### Running services

| Component | Technology | Notes |
|---|---|---|
| App server | FastAPI (uvicorn) | Serves API + static files |
| Database | PostgreSQL 16 (postgis) | `postgres:5432` — nodecommerce |
| Graph store | Neo4j Community | Used by GraphRAG + EventHistory |
| Cache | Redis 7 | Pub/sub for intra-day triggers |
| Monitoring | Prometheus + Grafana | Metrics exposed at `:9090` / `:3000` |
| ML | LightGBM (CPU) | Trains in ~30min |
| LLM | Groq API (llama-3.1-8b-instant) | Zero calls at prediction time |

### ML invariants (never violate)

1. **No lookahead in agent signals**: Agent signals for period T come from data collected before T starts.
2. **Censored demand imputation runs before all feature computation**: Never train on `d_observed`.
3. **LightGBM predicts base demand from 94 typed features**: No post-hoc overrides from agent features.
4. **Event features are typed and separate**: Never collapse into one scalar.
5. **Effect sizes come from EventHistory graph**: LLM can scale within ±1.5σ, cannot invent.
6. **All feature columns have null-safe defaults**: No event active → features = 0.0, not NULL.
7. **Agent adjustment is post-model and trust-weighted**: Transparent, bounded, tracked.
8. **SHAP is the decomposition**: 8-component breakdown from SHAP grouped by prefix. Agent adjustment is a separate line item.
9. **q* = P75 is the allocation quantity**: Reviewed quarterly against observed stockout rate.
10. **Cold-start upazilas get `f_ts_obs_count = 0`**: Model must see this to discount imputed lag features.

---

## Appendix: Stress Test Analysis

### Test 1: Five concurrent intra-day revisions

Sequential processing with explicit await/commit between steps. Redis lock per upazila prevents concurrent revisions. Safe.

### Test 2: EventHistory graph empty (greenfield)

Must guard: if `historical_refs` is empty, return zero features, no LLM call. Otherwise the LLM prompt's allowed range becomes unbounded.

### Test 3: All 5 event types active simultaneously

SHAP uses `feature_perturbation="interventional"` to handle correlated features. Individual components may be unstable during multi-event periods — document this. Aggregate as "total event" when ≥2 event types active.

### Test 4: Agent participation collapse (Groq outage)

`Δ_agent = 0` is the safe default. Post-model design inherently robust to missing agent input.

### Test 5: Neo4j GC pause during feature pipeline

Add GracefulDegradation flag and circuit breaker (3 consecutive failures → skip Neo4j features for this run).

### Test 6: FAISS index refresh race

Atomic rename for FAISS rebuild. Orphan embedding handling for upazilas added mid-quarter.

### Test 7: Monte Carlo — 10,000 random feature permutations

LightGBM robust at extremes (`num_leaves=31`, `min_child_samples=20` naturally limit overfitting). Add prediction-level bounds: if IW > 2.0, flag for review.

### Test 8: Leader-follower oscillation in agent feedback loop

Trust_score naturally breaks positive feedback cycles. Monitor cross-correlation between surge_ratio and F_final.

---

## Appendix: Flaw Analysis & Mitigations

| Flaw | Mitigation |
|---|---|
| Quantile crossing from derived P75/P90 | Multiply IW by cold-start penalty: `IW = product_cv × (1 + max(0, 1 - obs/52))` |
| Empty historical references → unbounded LLM | Guard: return zero features, never call LLM |
| FAISS index misses new upazilas | Maintain orphan embedding array, concatenate at query time |
| Agent bias oscillation | Clamp per-update `log_ratio` to ±1.0 |
| SHAP instability during multi-event | Report aggregated `Δ_total_event` when ≥2 event types active |
| No model version pinning during intra-day revision | Pin model at start of revision pipeline |
| Feature store growth unbounded | Delete rows older than 24 months, archive to Parquet |
| Node2Vec quality dependent on weak graph | Accept limitation. Monitor importance — if < 1%, drop it. |

---

## Appendix: Planned — Hierarchical Fulfillment Routing

Not implemented. This is a forward design for the layer above v3 forecasting.

### Concept

v3 produces `demand_forecasts` — "what stock is needed where." This appendix sketches the next layer: **how to get it there.**

```
[Upazila A surplus] ──┐
[Upazila B surplus] ──┤
[Upazila C surplus] ──┤
                      ↓
              ┌────────────────┐
              │  District Hub  │
              │  (warehouse)   │
              └────────────────┘
                      ↓
         Smart packaging + load optimization
                      ↓
        ┌────────────┬┴────────────┐
        ↓            ↓             ↓
  [Upazila X]   [Upazila Y]   [Upazila Z]
   (deficit)     (deficit)     (deficit)
```

### Principles

1. **Hierarchical, not point-to-point**. Surplus flows up to the district hub. Deficit is fulfilled from the hub. No direct upazila-to-upazila routing — that would create N² complexity without consolidation benefit.

2. **District hub does smart packaging**. Instead of sending 20 separate shipments (one per product), the hub consolidates:
   - Group products by冷藏/ambient storage requirement
   - Pack by destination upazila (one crate per upazila per delivery run)
   - Prioritize by stockout urgency (upazilas with < 2 days cover ship first)

3. **Load optimization**. A single delivery truck serves multiple deficit upazilas in one route. Route optimization minimizes distance subject to:
   - Perishable products delivered first
   - No truck exceeds weight/volume capacity
   - Each upazila's delivery window respected

### Relationship to v2 ACO

The v2 `packages/aco/` attempted point-to-point ACO routing between individual nodes. This design differs fundamentally:
- v2 ACO: N nodes → N routes (combinatorial explosion, no consolidation)
- Planned: Upazila → District → Upazila (tree structure, hub consolidates)
- v2 ACO: Optimized for a single product per route
- Planned: Multi-product packaging at hub

The v2 ACO code is not a starting point — this would be a from-scratch design using the hierarchical hub model.

---

### Layered implementation plan

#### Layer 0 — Foundation (bare minimum to route anything)

What we need that v3 already provides:
- `demand_forecasts` — deficit locations + quantities per product
- `inventory_state` — surplus available at each upazila
- `Node` — upazila tier, capacity, district assignment
- Upazila coordinates — distance matrix

What we need to build:

| Component | What it does | Why it's the foundation |
|---|---|---|
| **Hub assignment** | Pick one upazila per district as the district hub (criteria: urban, central location, high capacity, existing warehouse). Fallback: use district centroid. | Without hubs, there's no consolidation point — you'd be back to point-to-point. |
| **Surplus collection plan** | For each district, sum surplus per product across all non-hub upazilas. Plan inbound trips: surplus upazila → hub. One trip per source upazila per collection run. | This is the "gather" phase. Must happen before any outbound routing. |
| **Deficit fulfillment plan** | For each district, sum deficit per product across all non-hub upazilas. Match against hub inventory. Produce a pick list: "send X units of product Y to upazila Z." | The simplest possible dispatch — no route optimization, just "load truck, drive to each deficit upazila in sequence." |
| **Transfer order model** | New DB table: `transfer_orders {id, from_node, to_node, product_id, quantity, status, created_at}`. Track what was ordered, picked, shipped, delivered. | Without tracking, you can't measure whether routing is working. |

**Layer 0 output**: A daily CSV/work order: "Hub H ships [product, qty] to upazila U via truck T." Driver follows list in order. No route optimization yet.

#### Layer 1 — Route optimization (efficient delivery)

Builds on Layer 0. Now that we know what to ship, optimize how to ship it.

| Component | What it does |
|---|---|
| **Distance matrix** | Pre-compute distances between all (hub, deficit_upazila) pairs using coordinates + road network (OSM). Store in DB or load at runtime. |
| **Vehicle routing** | Given N deficit upazilas, 1 truck (per district), optimize the delivery sequence: traveling salesman problem with capacity constraints (CVRP). Use OR-Tools or a simple nearest-neighbor heuristic. |
| **Load builder** | Given pick list and truck capacity, decide which products go on which truck. If total volume > capacity, split into multiple trips. Priority: most urgent deficit upazilas first. |
| **Schedule generator** | Produce a daily delivery schedule: Trip 1 leaves 06:00 → upazila A (07:30) → upazila B (08:45) → back to hub (10:00). Trip 2 leaves 10:30 → ... |

At this layer, routing is still **static** — computed once per day based on morning forecasts.

#### Layer 2 — Consolidation & packaging (multi-product efficiency)

Builds on Layer 1. Now optimize WHAT goes into each crate/container, not just where it goes.

| Component | What it does |
|---|---|
| **Product grouping** | Group products by storage requirement (ambient, refrigerated, fragile). Products in different groups can't share a crate. |
| **Crate packing** | Given N products to deliver to upazila U, find the minimum number of crates. 3D bin packing or simple: sum volumes ≤ crate capacity, split by group. |
| **Pallet building** | Combine multiple destination crates onto a pallet for a single truck route. Weight distribution matters — heavy crates at bottom. |
| **Packaging material tracking** | How many crates/pallets are at the hub? How many are in the field (waiting to be returned)? This feeds return logistics (Layer 4). |

At this layer, the hub produces: "Pallet P1: crates for upazilas A, B, C. Pallet P2: crates for upazilas D, E." Driver drops entire pallets. No per-crate handling at intermediate stops.

#### Layer 3 — Cross-district coordination (surplus flows across districts)

Builds on Layer 2. Now handle the case where District A has surplus and District B has deficit, but District A's own upazilas are fine.

| Component | What it does |
|---|---|
| **Inter-district matching** | After intra-district routing, if district A has leftover surplus and district B has unmet deficit, trigger an inter-district transfer. Hub A → Hub B, then Hub B distributes internally. |
| **Inter-district transport** | Longer hauls, possibly different vehicle type (larger truck, train). Cost model differs from intra-district (per-km rate may be lower for bulk). |
| **Hub-to-hub inventory sync** | Hub B knows what's coming from Hub A and can pre-allocate to deficit upazilas before the shipment arrives. Reduces hub dwell time. |

This requires a **network view** — not just per-district optimization but a global surplus/deficit map.

#### Layer 4 — Return logistics & circular flow

Builds on Layer 3. Crates don't disappear after delivery.

| Component | What it does |
|---|---|
| **Empty crate return** | Driver collects empty crates from deficit upazilas on the return trip. Crate pool management: X crates at hub, Y in field, Z lost/damaged. |
| **Reverse surplus** | If a deficit upazila received more than it needed (forecast error), the surplus can flow back to the hub on the next return trip. |
| **Packaging lifecycle** | Track crate age, damage, washing/repair cycle. Perishable product crates need cleaning between uses. |

#### Layer 5 — Hub inventory policy (strategic buffer)

Builds on Layer 4. The hub isn't just a cross-dock — it can hold strategic inventory.

| Component | What it does |
|---|---|
| **Buffer stock model** | Hub holds safety stock for each product. Level determined by: lead time from suppliers, demand variance at deficit upazilas, stockout cost. Uses v3 `F_P50` and `IW` as inputs. |
| **Replenishment triggers** | When hub stock drops below reorder point, trigger a purchase order to the supplier (not just a transfer from surplus upazilas). |
| **Slow-mover identification** | Products that sit in the hub > 30 days → flag for markdown or return to supplier. Prevents dead inventory. |

This turns the hub from a pass-through into a **mini-distribution center** with its own P&L.

#### Layer 6 — Dynamic reoptimization (intra-day)

Builds on Layer 5. Now respond to events during the day, not just a single morning plan.

| Component | What it does |
|---|---|
| **Intra-day trigger handler** | When a new agent signal arrives (surge detected) or weather alert fires, re-evaluate the current routing plan. Is truck A already past upazila B? Can truck C be redirected? |
| **Real-time ETA** | GPS tracking on trucks. If truck is running 30min late, notify receiving upazila. If running 2h late, the deficit upazila might need an emergency top-up from a closer source. |
| **Dynamic rerouting** | If a deficit upazila suddenly reports "stockout resolved" (extra shipment arrived), skip it on the current route. If a NEW deficit is reported, can any in-transit truck be reassigned? |

This is the **most complex layer** — requires real-time data, GPS, and a fast solver.

#### Layer 7 — Learning & optimization (feedback loop)

Builds on all layers. Learn from past routing decisions to improve future ones.

| Component | What it does |
|---|---|
| **Route effectiveness** | After each delivery, measure: was the right quantity delivered? On time? Any stockout at destination before arrival? Feed back into route priority scoring. |
| **Packaging efficiency** | Were crates overstuffed or underfilled? Adjust crate size assumptions. Any product damage from poor packing? Update fragility tags. |
| **Hub performance** | Hub dwell time (how long does inventory sit before being shipped out). Correlate with hub staffing, layout, or procedural issues. |
| **Demand forecast error** | After actuals arrive, compare to the forecast that drove the routing plan. If forecast error > 30%, the routing plan was based on bad data. Flag for manual review. |
| **Cost model calibration** | Track actual transport cost per km, per kg, per route. Feed back into routing optimizer's cost function. Initial cost estimates are guesses — real data makes them accurate. |

#### Layer 8 — Full autonomy (the vision)

All layers above running continuously, adapting in real time, learning from every trip.

- **Self-tuning**: Route optimizer automatically adjusts cost weights based on observed outcomes
- **Predictive positioning**: Before a deficit even appears (detected from agent signal surge), pre-position inventory at the district hub
- **Multi-modal**: Road + rail + waterway routing depending on cost/urgency
- **Supplier integration**: Hub replenishment orders go directly to suppliers based on v3 forecast + current inventory velocity
- **Carbon accounting**: Every route tagged with estimated CO₂. Optimizer can trade off cost vs emissions.

---

### What's NOT decided (open questions per layer)

| Layer | Open questions |
|---|---|
| 0 | Single hub per district, or do large districts (Dhaka, Chittagong) need multiple hubs? Who operates the hub — platform or third-party? |
| 1 | OR-Tools vs custom heuristic? How many vehicles per district? (1 truck per district won't scale on delivery day). |
| 2 | Standard crate sizes or per-product custom? Who owns the crates — platform or reseller? |
| 3 | Inter-district transfers: cost model? Who pays? Sender or receiver? |
| 4 | Crate deposit system? (Reseller pays deposit, gets refund on return — incentivizes return). |
| 5 | Who funds hub buffer stock? Platform working capital, or supplier consignment? |
| 6 | What latency is acceptable? 1-minute reoptimization? 5-minute? Depends on truck speed vs trigger urgency. |
| 7 | How long to collect enough routing data before learning is meaningful? 100 routes? 1000? |
| 8 | Carbon accounting: which methodology? Well-to-wheel or tank-to-wheel? |

---

*Last updated: 2026-06-11 — reflects v3 implementation. v2 legacy components documented in §12. Routing design is forward-planning, not implemented.*
