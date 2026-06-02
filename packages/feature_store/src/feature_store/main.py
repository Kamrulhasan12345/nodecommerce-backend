"""Backward-compat shim — re-exports from new pipeline module."""
from feature_store.pipeline import fetch_transactions, main, run_feature_pipeline
from feature_store.writer import save_features

__all__ = ["fetch_transactions", "save_features", "run_feature_pipeline", "main"]
