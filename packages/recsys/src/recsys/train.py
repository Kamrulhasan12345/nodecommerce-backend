"""Training wrapper for the LightFM affinity model."""
import pandas as pd
import structlog

from recsys.matrix import build_interaction_matrix
from recsys.model import AffinityModel

logger = structlog.get_logger()


async def train_model(df: pd.DataFrame, **kwargs) -> tuple[AffinityModel, pd.DataFrame]:
    logger.info("Building interaction matrix...")
    matrix = build_interaction_matrix(df)
    logger.info(
        "Training LightFM WARP model",
        users=matrix.shape[0],
        items=matrix.shape[1],
    )
    model = AffinityModel(
        no_components=kwargs.get("no_components", 30),
        learning_rate=kwargs.get("learning_rate", 0.05),
        loss=kwargs.get("loss", "warp"),
    )
    model.fit(matrix, epochs=kwargs.get("epochs", 15))
    return model, matrix
