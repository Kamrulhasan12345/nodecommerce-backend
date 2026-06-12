import io
import pickle
from datetime import UTC, date, datetime

import structlog
from sqlalchemy import delete, select

try:
    import mlflow
except ImportError:
    mlflow = None

from core.config import settings
from core.db import get_session
from core.models.layer1_raw import Product
from core.models.layer2_forecasting import LgbModel, PipelineCheckpoint

from forecasting.fetch import fetch_nodes, fetch_training_data
from forecasting.model import GlobalLightGBM

logger = structlog.get_logger()

_JOB = "weekly_train"
_HORIZON = 7


async def weekly_train(
    horizon: int = _HORIZON,
    force: bool = False,
) -> str | None:
    today = date.today()

    async with get_session() as session:
        cp = await session.get(PipelineCheckpoint, (_JOB, today, horizon))
        if cp and cp.status == "completed" and not force:
            logger.info("train.checkpoint_skip", date=today)
            return None

        await session.merge(PipelineCheckpoint(
            job_name=_JOB,
            checkpoint_date=today,
            horizon=horizon,
            status="running",
            started_at=datetime.now(UTC),
        ))

    training_data = await fetch_training_data(horizon=horizon)
    if training_data.train.empty:
        logger.warning("train.no_training_data")
        return None

    df = training_data.train
    nodes_df = await fetch_nodes()
    df = df.merge(nodes_df, on="node_id", how="left")
    df["district_id"] = df["district_id"].fillna("UNKNOWN")

    model = GlobalLightGBM()
    model.train(df, target_col="qty_target")

    model_blob = pickle.dumps(model)
    blob_buf = io.BytesIO(model_blob)

    run_id = None
    if mlflow is not None:
        mlflow.set_tracking_uri(settings.MLFLOW_TRACKING_URI)
        with mlflow.start_run(run_name=f"global_lgbm_{today.isoformat()}") as run:
            mlflow.log_params(model.params)
            mlflow.log_metric("cv_mae_mean", model.cv_mae_mean)
            mlflow.log_metric("cv_mae_std", model.cv_mae_std)
            mlflow.log_metric("best_iteration", model.best_iteration)
            mlflow.log_metric("n_features", model.n_features)
            mlflow.log_text(str(model.feature_names), "feature_names.json")
            mlflow.log_text(str(model.categorical_features), "categorical_features.json")
            run_id = run.info.run_id

    async with get_session() as session:
        existing = await session.execute(
            select(LgbModel).order_by(LgbModel.model_id.desc())
        )
        rows = existing.scalars().all()
        if len(rows) >= settings.LGB_MODEL_VERSIONS:
            keep_ids = [r.model_id for r in rows[:settings.LGB_MODEL_VERSIONS - 1]]
            delete_ids = [r.model_id for r in rows if r.model_id not in keep_ids]
            for mid in delete_ids:
                await session.execute(delete(LgbModel).where(LgbModel.model_id == mid))

        session.add(LgbModel(
            trained_date=today,
            horizon=horizon,
            model_blob=blob_buf.getvalue(),
            feature_names=model.feature_names,
            categorical_features=model.categorical_features,
            cv_mae_mean=model.cv_mae_mean,
            cv_mae_std=model.cv_mae_std,
            best_iteration=model.best_iteration,
            n_features=model.n_features,
            mlflow_run_id=run_id,
        ))

        await session.merge(PipelineCheckpoint(
            job_name=_JOB,
            checkpoint_date=today,
            horizon=horizon,
            status="completed",
            started_at=datetime.now(UTC),
            completed_at=datetime.now(UTC),
        ))

    import numpy as np

    qty_col = "f_ts_lag_1" if "f_ts_lag_1" in df.columns else "qty_target"
    grouped = df.groupby("product_id")[qty_col]
    async with get_session() as session:
        for pid, grp in grouped:
            vals = grp.dropna().values
            cv = float(np.std(vals) / max(float(np.mean(vals)), 1.0)) if len(vals) >= 5 else 0.3
            existing = await session.get(Product, pid)
            if existing:
                existing.cv_error = cv
                existing.safety_factor = 1.0  # default: q* = P75 (newsvendor 3:1 cost ratio)
                await session.merge(existing)

    logger.info("train.complete", cv_mae_mean=model.cv_mae_mean, run_id=run_id)
    return run_id
