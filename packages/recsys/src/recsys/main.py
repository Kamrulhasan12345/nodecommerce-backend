"""Backward-compat shim — re-exports from new submodules."""
from recsys.dataset import fetch_feature_data
from recsys.pipeline import main, run_recsys_pipeline
from recsys.predict import generate_predictions
from recsys.train import train_model
from recsys.writer import save_scores_neo4j, save_scores_postgres

__all__ = [
    "fetch_feature_data",
    "save_scores_postgres",
    "save_scores_neo4j",
    "run_recsys_pipeline",
    "main",
    "train_model",
    "generate_predictions",
]
