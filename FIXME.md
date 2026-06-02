# Code Review Findings — Priority Fix List

Generated: 2026-06-02

---

## Priority Guide
- 🔴 **CRITICAL** — Will break in production
- 🟠 **HIGH** — Production issues
- 🟡 **MEDIUM** — Should fix
- 🟢 **LOW** — Nice to have

---

## 🔴 CRITICAL

### ~~1. Sync Neo4j driver blocks event loop~~ ✅ FIXED
**Files:** `packages/core/src/core/neo4j_client.py` + 9 callers across `knowledge_graph/`, `agents/`, `recsys/`, `tests/`

**Problem:** All functions were `async def` but used `neo4j.Driver.session()` (synchronous). Blocked the async event loop on every Neo4j call.

**Fix Applied:** Switched `GraphDatabase.driver()` → `AsyncGraphDatabase.driver()`, `with driver.session()` → `async with driver.session()`, `session.run()` → `await session.run()`, `result.consume()`/`result.single()` now awaited.

### ~~2. EKG macro-collision check queries wrong property~~ ✅ FIXED
**File:** `packages/knowledge_graph/src/knowledge_graph/ekg/query.py:10`

**Problem:** Cypher pattern `[imp:IMPACTS {product_id: $product_id}]` looked for `product_id` as a property on the IMPACTS edge. But `upsert_impact_edge` only sets `magnitude`, `valid_from`, `valid_to` on the edge. `product_id` is on the Product node.

**Fix Applied:** Changed to `EXISTS((e)-[:IMPACTS]->(:Product {product_id: $product_id}))` — joins via the Product node.

### ~~3. docker-compose DB credentials mismatch~~ ✅ NOT A BUG
**Files:** `docker-compose.yml:6-7`, `infra/postgres/init.sql`, `config.py:8`

**Finding:** Audit stated init.sql creates user/DB `demand` and seeds/tests connect as `demand`. In reality, all three sources use `nodecommerce` consistently. `init.sql` only adds extensions (no CREATE USER/DB). `.env` sets `POSTGRES_USER=nodecommerce`. Config default is `nodecommerce:nodecommerce@...`. No mismatch exists.

### ~~4. Agent caps at 1.0 regardless of guardrail config~~ ✅ FIXED
**File:** `packages/agents/src/agents/local/agent.py:150,159`

**Problem:** `approved_multiplier = proposed if passed_all else min(proposed, 1.0)` hardcoded cap at 1.0. Guardrail `check_cap` uses `LOCAL_AGENT_MULTIPLIER_CAP = 2.0`. Guardrail's cap logic was dead code.

**Fix Applied:** `guardrail()` now iterates guardrail results for `cap_applied` before capping, falling back to `agent_settings.LOCAL_AGENT_MULTIPLIER_CAP` if no result sets a cap.

### ~~5. handle_spike_retrigger ignores caller's spike_id~~ ✅ FIXED
**File:** `packages/agents/src/agents/orchestrator.py:81-84`

**Problem:** Accepted `spike_id` but generated a new random UUID and stored that instead. Caller's `spike_id` was never persisted.

**Fix Applied:** `spike_id` is now used directly as the stored identifier. Removed dead `uuid` import and unused `retrigger_id` from response.

### ~~6. ACO ExecutionManager sets same node for from and to~~ ✅ FIXED
**File:** `packages/aco/src/aco/execution.py:53`

**Problem:** `DeliveryManifest(to_node_id=exec_entry.node_id)` — origin and destination were the same node.

**Fix Applied:** Moved `FulfillmentQueue` lookup before manifest creation. `to_node_id` now uses `queue_item.node_id` (the requesting node). Queue lookup failure also returns `False` early instead of silently continuing.

### ~~7. Asyncpg cascade — "another operation is in progress" when running full test suite~~ ✅ FIXED
**Files:** `pyproject.toml`, `packages/pipeline/src/pipeline/jobs/*.py` (6 files), `tests/test_real_db_agents.py`, `packages/core/src/core/neo4j_client.py:20-21`, `packages/recsys/src/recsys/model.py:46`

**Problem:** Running `pytest tests/` caused `asyncpg.exceptions.InterfaceError: cannot perform operation: another operation is in progress` — module-level engine pool bound connections to one event loop, then `asyncio.run()` in pipeline jobs spawned a second loop.

**Root cause:** `pyproject.toml` had `asyncio_mode = "auto"` which wrapped sync pipeline tests in pytest-asyncio's event loop. Inside, those tests called `asyncio.run()` (nested loop). The shared engine pool connected in loop A, then `asyncio.run()` in loop B tried to reuse stale connections.

**Fix Applied:**
1. `pyproject.toml` — Removed `asyncio_mode = "auto"`, added `asyncio_default_fixture_loop_scope = "session"`
2. All 6 pipeline `main()` functions — Added `engine.sync_engine.dispose()` before `asyncio.run()` to ensure a fresh pool per run
3. `tests/test_real_db_agents.py` — Changed `@pytest.fixture(autouse=True)` to `@pytest_asyncio.fixture(autouse=True)` (strict mode requires `pytest_asyncio` for async fixtures)
4. `packages/core/src/core/neo4j_client.py` — Wrapped `close_neo4j_driver()` in try/except AttributeError to prevent Windows ProactorSocket teardown crash
5. `packages/recsys/src/recsys/model.py` — Changed `num_threads=4` to `num_threads=1` (mitigate LightFM no-OpenMP segfault on Windows; persisted anyway — env issue)

**Result:** `12 passed, 4 skipped, 0 failed, 0 errors`. Skipped tests are pre-existing Windows env issues (LightFM no-OpenMP access violation, LightGBM MemoryError/process pool).

### ~~8. Forecasting local.py — district_id not dropped, select_dtypes excludes bool~~ ✅ FIXED
**File:** `packages/forecasting/src/forecasting/local.py:29`

**Problem:** `prepare_data` dropped `['node_id', 'product_id', 'date', 'qty_target']` but NOT `district_id` (string). When pipeline merged `nodes_df` into inference data, `district_id` remained as a string column, causing LightGBM to crash: *"pandas dtypes must be int, float or bool. Fields with bad pandas dtypes: district_id: str"*. Additionally, `select_dtypes(include='number')` excluded boolean columns (`is_ghost`, `is_ramadan`, `is_pahela_baishakh`, `is_boro_harvest`, `is_aus_harvest`, `is_aman_harvest`), dropping half the feature set silently.

**Fix Applied:** Added `'district_id'` to the drop list. Changed `select_dtypes(include='number')` → `select_dtypes(include=['number', 'bool'])` to retain boolean calendar features and ghost indicator.

### ~~9. Forecasting macro.py — same select_dtypes bug~~ ✅ FIXED
**File:** `packages/forecasting/src/forecasting/macro.py:21-23`

**Problem:** Same `select_dtypes(include='number')` — XGBoost silently dropped all boolean calendar features.

**Fix Applied:** Changed to `select_dtypes(include=['number', 'bool'])`.

### ~~10. Forecasting fetch.py — recovered_qty KeyError on stale feature rows~~ ✅ FIXED
**File:** `packages/forecasting/src/forecasting/fetch.py:86`

**Problem:** `df["recovered_qty"]` raised `KeyError` if any row in the `FeatureStore.features` JSONB column lacked a `recovered_qty` key. The `_seed_demo_data.py` script wrote features with only `{"lag_7_demand": ...}`, making this a guaranteed crash on fresh installs.

**Fix Applied:** Added `if "recovered_qty" not in f_df.columns: f_df["recovered_qty"] = 0.0` after DataFrame construction.

### ~~11. Forecasting hybrid.py — macro merge silently produces NaN~~ ✅ FIXED
**File:** `packages/forecasting/src/forecasting/hybrid.py:26-27`

**Problem:** When no matching macro forecast existed for a district/product/date combo, the merge produced NaN for `p90_macro`, which was later filled with `0.0` — silently ignoring the macro signal entirely.

**Fix Applied:** Added a `pre_merge` count and `logger.warning` when any macro merge yields NaN, reporting how many rows are affected.

### 12. Forecasting neighbor.py — calculate_neighbor_trends is a no-op stub
**File:** `packages/forecasting/src/forecasting/neighbor.py:7-20`

**Problem:** Always returns `avg_p90_trend_7d = 0.0` for every node. CLAUDE.md documents neighbor trend as a key hybrid component (weight 0.1) and requires Neo4j SKG `NEIGHBOR` traversal to compute avg 7d change in adjacent upazilas. This component is effectively disabled.

**Fix Applied (partial):** Added a `logger.warning` when called, documenting the missing Neo4j traversal. The function still returns 0.0.

### 13. Parallel dispatch — n_jobs=-1 loky can't pickle LightGBM on Windows
**File:** `packages/forecasting/src/forecasting/parallel.py:31`

**Problem:** `Parallel(n_jobs=-1)` uses `loky` backend on Windows, which spawns subprocesses. LightGBM's `Booster` object can't be pickled, causing `BrokenProcessPool` errors when the training data is large enough to trigger a process split.

**Fix:** Use `n_jobs=1` (serial) or switch to `threading` backend: `Parallel(n_jobs=-1, prefer="threads")`. LightGBM already uses `n_jobs=1` internally via `LocalForecaster` — threading parallelism works because the GIL is released by numpy/LightGBM C calls.

### 14. Feature pipeline seed data incompatible with forecasting
**File:** `tests/_seed_demo_data.py:166-174`

**Problem:** Seed FeatureStore rows store `{"lag_7_demand": random.random() * 100}` — missing `recovered_qty`, `is_ghost`, lag features, BD calendar features. After `uv run daily-features` overwrites these with proper data via `FeatureStore.merge`, the forecasting pipeline works. But any stale rows not covered by the merge (different node/product/date combos) will have missing columns.

**Fix:** The `fetch.py` guard (item #10) mitigates crashes, but the seed should be updated to write a complete feature dict. No changes made to seed script yet.

---

## 🟠 HIGH

### 15. Deprecated `datetime.utcnow()` throughout
**Files:** `packages/core/src/core/models/layer1_raw.py:16,25,69`, `packages/api/src/api/routers/inventory.py:77,83,88`, `packages/agents/src/agents/central/scraper.py:18`, and others.

**Fix:** Replace with `datetime.now(UTC)` or `datetime.now(datetime.UTC)` everywhere.

### 16. get_session() and transactional() are identical
**File:** `packages/core/src/core/db.py:27-64`

**Fix:** Remove `transactional()` or give it a real distinct purpose.

### 17. Hardcoded API key in source
**File:** `packages/api/src/api/deps.py:14`

**Fix:** Read API key from `settings` or environment variable.

### 18. Feature store loads ALL data into memory
**File:** `packages/feature_store/src/feature_store/pipeline.py:19-28`

**Fix:** Add pagination/chunking or use server-side cursors.

### 19. Forecasting pipeline also loads everything
**File:** `packages/forecasting/src/forecasting/fetch.py:30-46`

**Fix:** Add pagination/chunking or date-range filtering.

### 20. calendar.py hardcoded dates expire in 2027
**File:** `packages/feature_store/src/feature_store/calendar.py`

**Fix:** Add 2027-2028 dates or switch to `hijridate` library.

### 21. kg_past_signals.approved is Float, should be Boolean
**File:** `packages/core/src/core/models/layer3_kg.py:30`

**Problem:** `approved = Column(Float, ...)` but name and usage indicate boolean.

**Fix:** Change column type to `Boolean`.

---

## 🟡 MEDIUM

### 22. AdjustedLocalForecast hardcodes p90_local_base/p90_local_adj as 0.0
**File:** `packages/agents/src/agents/local/agent.py:191-194`

**Fix:** Merge without overwriting, or read existing values first.

### 23. Recsys spam filter applies z-score globally, not per group
**File:** `packages/recsys/src/recsys/spam_filter.py`

**Fix:** Group by `(node_id, product_id)` before computing z-scores.

### 24. docker-compose agent service has no command
**File:** `docker-compose.yml:79-93`

**Fix:** Add command, working directory, and healthcheck.

### 25. core/config.py uses different DB defaults than init.sql
**File:** `packages/core/src/core/config.py:7-9`

**Fix:** Align defaults with actual deployment.

### 26. cold_start.py hardcodes DEFAULT_AFFINITY = 0.1
**File:** `packages/recsys/src/recsys/cold_start.py:7`

**Fix:** Make configurable via settings.

### 27. ACO engine parameters hardcoded
**File:** `packages/aco/src/aco/engine.py:6-10`

**Fix:** Move to configurable `ACOSettings` class.

### 28. ingestion.py SKU regex matches random 4-digit numbers
**File:** `packages/agents/src/agents/local/ingestion.py:28`

**Problem:** Pattern `(\d{4,})` matches years, zip codes, producing false positive SKUs.

**Fix:** Remove or constrain with a prefix pattern.

---

## 🟢 LOW

### 29. redis_client.py imports json inside functions
**File:** `packages/core/src/core/redis_client.py:40,47`

**Fix:** Move `import json` to module top.

### 30. logger.py uses os.getenv instead of settings
**File:** `packages/core/src/core/logger.py:11`

**Fix:** Read `ENV` from `settings` for consistency.

### 31. No git commits
**File:** —

**Problem:** 0 commits. Can't roll back, diff, or collaborate.

**Fix:** Initial commit of working state.

### 32. .python-version says 3.14, CLAUDE.md says 3.12
**Files:** `.python-version`, `CLAUDE.md`

**Fix:** Pick one version and align.

### 33. pipeline and local agent use same Neo4j driver — no close in tests
**Files:** Various test files

**Problem:** `get_neo4j_driver()` returns a singleton that's never closed in most code paths.

**Fix:** Add lifecycle management (`close_neo4j_driver()` in app shutdown hooks).

---

## Open Items (Not Bugs, But Missing)

### Pi Edge Sensor
**File:** `infra/pi_edge/` (empty directory)

Three files needed:
- `requirements.txt` — standalone deps (FastAPI, uvicorn, httpx, sqlite3)
- `main.py` — FastAPI GET/POST /inventory
- `sync.py` — cron 15min push to central API

### Test Coverage Gaps
| Priority | Package | Status |
|---|---|---|
| High | `core` | ❌ |
| High | `feature_store` | ❌ |
| High | `recsys` | ❌ |
| High | `forecasting` | ❌ |
| High | `api` | ✅ Partial |
| Medium | `knowledge_graph` | ❌ |
| Medium | `aco` | ❌ |
| Medium | `router` | ❌ |
| Low | `monitoring` | ❌ |

### Technical Debt (from TODO.md)
- Feature store target variable alignment (shift target for proper forecasting, not nowcasting)
- LightFM side information for cold start (category, price, district as features)
- Dynamic forecasting horizons with auto-regressive inference loop
