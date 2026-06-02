"""Smoke tests for pipeline job entrypoints."""

import pytest
from pipeline.jobs.daily_features import main as daily_features
from pipeline.jobs.daily_inference import main as daily_inference
from pipeline.jobs.on_spike_retrigger import main as spike_retrigger
from pipeline.jobs.weekly_local_train import main as weekly_local
from pipeline.jobs.weekly_macro_train import main as weekly_macro
from pipeline.jobs.weekly_recsys import main as weekly_recsys


def test_daily_features_runs():
    """Just verify the entrypoint can be imported and called without error."""
    daily_features()


@pytest.mark.skip(reason="LightFM access violation on Windows (no OpenMP)")
def test_weekly_recsys_runs():
    weekly_recsys()


@pytest.mark.skip(reason="LightGBM joblib MemoryError on this platform")
def test_daily_inference_runs():
    daily_inference()


@pytest.mark.skip(reason="XGBoost/lightgbm may also segfault on this platform")
def test_weekly_macro_runs():
    weekly_macro()


@pytest.mark.skip(reason="XGBoost/lightgbm may also segfault on this platform")
def test_weekly_local_runs():
    weekly_local()


def test_spike_retrigger_runs():
    spike_retrigger()
