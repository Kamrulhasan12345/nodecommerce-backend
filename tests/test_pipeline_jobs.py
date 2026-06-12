"""Smoke tests for pipeline job entrypoints (import-only, skipped unless real DB)."""

import pytest
from pipeline.jobs.daily_features import main as daily_features
from pipeline.jobs.daily_inference import main as daily_inference
from pipeline.jobs.weekly_recsys import main as weekly_recsys


def test_daily_cold_start_imports():
    from pipeline.jobs.daily_cold_start import main as cold_start
    assert callable(cold_start)


@pytest.mark.skip(reason="Requires real Postgres connection")
def test_daily_features_runs():
    daily_features()


@pytest.mark.skip(reason="LightFM access violation on Windows (no OpenMP)")
def test_weekly_recsys_runs():
    weekly_recsys()


@pytest.mark.skip(reason="LightGBM joblib MemoryError on this platform")
def test_daily_inference_runs():
    daily_inference()
