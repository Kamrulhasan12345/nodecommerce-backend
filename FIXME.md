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

---

## 🟠 HIGH

### 7. Deprecated `datetime.utcnow()` throughout
**Files:** `packages/core/src/core/models/layer1_raw.py:16,25,69`, `packages/api/src/api/routers/inventory.py:77,83,88`, `packages/agents/src/agents/central/scraper.py:18`, and others.

**Fix:** Replace with `datetime.now(UTC)` or `datetime.now(datetime.UTC)` everywhere.

### 8. get_session() and transactional() are identical
**File:** `packages/core/src/core/db.py:27-64`

**Problem:** Two functions with identical implementation. `transactional()` was supposed to provide atomic composition but is dead code.

**Fix:** Remove `transactional()` or give it a real distinct purpose.

### 9. Hardcoded API key in source
**File:** `packages/api/src/api/deps.py:14`

**Problem:** `valid_keys = ["nodecommerce-dev-token"]` hardcoded. No way to change without editing source.

**Fix:** Read API key from `settings` or environment variable.

### 10. Feature store loads ALL data into memory
**File:** `packages/feature_store/src/feature_store/pipeline.py:19-28`

**Problem:** `fetch_transactions()` loads every row in the `transactions` table. OOM risk at scale.

**Fix:** Add pagination/chunking or use server-side cursors.

### 11. Forecasting pipeline also loads everything
**File:** `packages/forecasting/src/forecasting/fetch.py:30-46`

**Problem:** Loads ALL feature store and recsys scores into memory. Same OOM risk.

**Fix:** Add pagination/chunking or date-range filtering.

### 12. calendar.py hardcoded dates expire in 2027
**File:** `packages/feature_store/src/feature_store/calendar.py`

**Problem:** Ramadan/Eid dates hardcoded only through 2026. After that, all features return 0/30.

**Fix:** Add 2027-2028 dates or switch to `hijridate` library.

### 13. kg_past_signals.approved is Float, should be Boolean
**File:** `packages/core/src/core/models/layer3_kg.py:30`

**Problem:** `approved = Column(Float, ...)` but name and usage indicate boolean.

**Fix:** Change column type to `Boolean`.

---

## 🟡 MEDIUM

### 14. AdjustedLocalForecast hardcodes p90_local_base/p90_local_adj as 0.0
**File:** `packages/agents/src/agents/local/agent.py:191-194`

**Problem:** Writeback overwrites these columns with 0.0 every run, destroying existing values.

**Fix:** Merge without overwriting, or read existing values first.

### 15. Recsys spam filter applies z-score globally, not per group
**File:** `packages/recsys/src/recsys/spam_filter.py`

**Problem:** Filters across entire dataset, so high-volume products get legitimate transactions removed.

**Fix:** Group by `(node_id, product_id)` before computing z-scores.

### 16. docker-compose agent service has no command
**File:** `docker-compose.yml:79-93`

**Problem:** The `agent` service starts and immediately exits — no command, ports, or working directory.

**Fix:** Add command, working directory, and healthcheck.

### 17. core/config.py uses different DB defaults than init.sql
**File:** `packages/core/src/core/config.py:7-9`

**Problem:** Default URL uses `nodecommerce:nodecommerce@localhost:5432/nodecommerce` but seed and tests use `demand`.

**Fix:** Align defaults with actual deployment.

### 18. cold_start.py hardcodes DEFAULT_AFFINITY = 0.1
**File:** `packages/recsys/src/recsys/cold_start.py:7`

**Problem:** Magic number with no configuration or rationale.

**Fix:** Make configurable via settings.

### 19. ACO engine parameters hardcoded
**File:** `packages/aco/src/aco/engine.py:6-10`

**Problem:** `EVAPORATION_RATE`, `NUM_ANTS`, `NUM_ITERATIONS`, `ALPHA`, `BETA` are module-level constants.

**Fix:** Move to configurable `ACOSettings` class.

### 20. ingestion.py SKU regex matches random 4-digit numbers
**File:** `packages/agents/src/agents/local/ingestion.py:28`

**Problem:** Pattern `(\d{4,})` matches years, zip codes, producing false positive SKUs.

**Fix:** Remove or constrain with a prefix pattern.

---

## 🟢 LOW

### 21. redis_client.py imports json inside functions
**File:** `packages/core/src/core/redis_client.py:40,47`

**Fix:** Move `import json` to module top.

### 22. logger.py uses os.getenv instead of settings
**File:** `packages/core/src/core/logger.py:11`

**Fix:** Read `ENV` from `settings` for consistency.

### 23. No git commits
**File:** —

**Problem:** 0 commits. Can't roll back, diff, or collaborate.

**Fix:** Initial commit of working state.

### 24. .python-version says 3.14, CLAUDE.md says 3.12
**Files:** `.python-version`, `CLAUDE.md`

**Fix:** Pick one version and align.

### 25. pipeline and local agent use same Neo4j driver — no close in tests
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
