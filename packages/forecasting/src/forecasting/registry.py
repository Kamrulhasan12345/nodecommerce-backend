"""MLflow experiment tracking for forecasting runs."""
import structlog
from core.config import settings
from mlflow import log_artifact, log_metric, log_params, start_run

logger = structlog.get_logger()


def log_training_run(
    model_type: str,
    params: dict,
    metrics: dict,
    artifact_path: str | None = None,
):
    with start_run(run_name=f"{model_type}-{settings.MLFLOW_EXPERIMENT_NAME}"):
        log_params(params)
        for key, value in metrics.items():
            log_metric(key, value)
        if artifact_path:
            log_artifact(artifact_path)
    logger.info("mlflow_run_logged", model_type=model_type)
