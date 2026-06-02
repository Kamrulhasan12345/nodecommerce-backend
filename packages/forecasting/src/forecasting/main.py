"""Backward-compat shim — re-exports from new submodules."""
from forecasting.fetch import fetch_nodes, fetch_training_data
from forecasting.parallel import run_local_forecasts, train_and_predict_local
from forecasting.pipeline import main, run_forecasting_pipeline

__all__ = [
    "fetch_nodes",
    "fetch_training_data",
    "train_and_predict_local",
    "run_local_forecasts",
    "run_forecasting_pipeline",
    "main",
]
