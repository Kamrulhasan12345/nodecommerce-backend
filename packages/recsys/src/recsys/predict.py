"""Prediction wrapper for the LightFM affinity model."""
import pandas as pd
import structlog

from recsys.model import AffinityModel

logger = structlog.get_logger()


async def generate_predictions(model: AffinityModel) -> pd.DataFrame:
    logger.info("Generating affinity scores...")
    predictions = model.predict_all()
    logger.info("Predictions complete", count=len(predictions))
    return predictions
