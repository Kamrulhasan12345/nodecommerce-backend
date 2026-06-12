#!/usr/bin/env python3
"""Full pipeline integration test with real database.

Runs each pipeline stage and verifies outputs.
Does NOT re-seed data — run `make seed-data-small` first.

Usage:
    uv run python scripts/test_full_pipeline.py
"""

import asyncio
import sys
import time

from sqlalchemy import text

from core.db import get_session
from core.models.layer1_raw import Transaction, Node, Product
from core.models.layer2_forecasting import (
    DemandForecast,
    FeatureStore,
    RecsysScore,
    LgbModel,
    GraphRagCache,
)
from core.models.layer5_central import CentralFinding

from pipeline.jobs import daily_features, daily_inference, monitor
from pipeline.jobs.daily_central_agent import main as daily_central_agent
from pipeline.jobs.daily_event_features import main as daily_event_features
from pipeline.jobs.hourly_graphrag import main as hourly_graphrag
from pipeline.jobs.weekly_recsys import main as weekly_recsys
from pipeline.jobs.weekly_train import main as weekly_train


PASS = 0
FAIL = 0


def ok(msg: str) -> None:
    global PASS
    PASS += 1
    print(f"  \033[32m\u2713 {msg}\033[0m")


def fail(msg: str) -> None:
    global FAIL
    FAIL += 1
    print(f"  \033[31m\u2717 {msg}\033[0m")


async def check_table(model, min_rows: int = 1) -> int:
    async with get_session() as session:
        cnt = await session.scalar(text(f"SELECT COUNT(*) FROM {model.__tablename__}"))
        label = model.__tablename__
        if cnt >= min_rows:
            ok(f"{label} has {cnt} rows (\u2265{min_rows})")
        else:
            fail(f"{label} has {cnt} rows (expected \u2265{min_rows})")
        return cnt or 0


def run_stage_sync(label: str, fn) -> None:
    """Run a pipeline job synchronously (in its own thread so asyncio.run works)."""
    print(f"\n\u2500\u2500 {label}")
    t0 = time.time()
    try:
        fn()
        ok(f"completed in {time.time() - t0:.1f}s")
    except Exception as e:
        fail(f"{e.__class__.__name__}: {e}")


async def run_stage(label: str, fn) -> None:
    await asyncio.to_thread(run_stage_sync, label, fn)


async def verify_column_not_null(table: str, column: str) -> None:
    async with get_session() as session:
        row = await session.execute(
            text(f'SELECT "{column}" FROM {table} WHERE "{column}" IS NOT NULL LIMIT 1')
        )
        if row.scalar() is not None:
            ok(f"{table}.{column} is non-null")
        else:
            fail(f"{table}.{column} is all NULL")


async def main() -> None:
    global PASS, FAIL

    # ── Verify seed data exists ─────────────────────────
    print("\n\x1b[1mVerifying seed data...\x1b[0m")
    n_nodes = await check_table(Node, 100)
    await check_table(Product, 10)
    n_txns = await check_table(Transaction, 1000)
    await check_table(RecsysScore, 100)
    if n_nodes < 100 or n_txns < 1000:
        fail("Seed data insufficient \u2014 run `make seed-data-small` first")
        sys.exit(1)

    # ── Stage 2: feature engineering ─────────────────────
    await run_stage("daily-features", daily_features.main)
    await check_table(FeatureStore, 100)
    await verify_column_not_null("feature_store", "f_ts_lag_1")

    # ── Stage 3: central agent ───────────────────────────
    await run_stage("daily-central-agent", daily_central_agent)
    await check_table(CentralFinding, 1)

    # ── Stage 4: event features ──────────────────────────
    await run_stage("daily-event-features", daily_event_features)
    await verify_column_not_null("feature_store", "f_holiday_eid_adha_effect")

    # ── Stage 5: GraphRAG ────────────────────────────────
    await run_stage("hourly-graphrag", hourly_graphrag)
    await check_table(GraphRagCache, 1)

    # ── Stage 6: RecSys ──────────────────────────────────
    await run_stage("weekly-recsys", weekly_recsys)
    await check_table(RecsysScore, 1000)

    # ── Stage 7: train ───────────────────────────────────
    await run_stage("weekly-train", weekly_train)
    await check_table(LgbModel, 1)

    # ── Stage 8: infer ───────────────────────────────────
    await run_stage("daily-infer", daily_inference.main)
    await check_table(DemandForecast, 100)

    # ── Stage 9: verify forecasts ────────────────────────
    async with get_session() as session:
        bad = await session.scalar(
            text(
                'SELECT COUNT(*) FROM demand_forecasts WHERE NOT ("F_P50" <= "F_P75" AND "F_P75" <= "F_P90")'
            )
        )
        if bad == 0:
            ok("quantile monotonicity: F_P50 \u2264 F_P75 \u2264 F_P90")
        else:
            fail(f"{bad} rows violate F_P50 \u2264 F_P75 \u2264 F_P90")

    # ── Stage 10: monitor ────────────────────────────────
    await run_stage("monitor", monitor.main)

    print(f"\n{'=' * 50}")
    if FAIL == 0:
        print(f"  \033[32mALL {PASS} CHECKS PASSED\033[0m")
    else:
        print(f"  \033[31m{FAIL} / {PASS + FAIL} CHECKS FAILED\033[0m")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    asyncio.run(main())
