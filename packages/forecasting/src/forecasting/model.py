import lightgbm as lgb
import numpy as np
import pandas as pd
import structlog
from sklearn.model_selection import TimeSeriesSplit

logger = structlog.get_logger()

DEFAULT_PARAMS = {
    "objective": "regression_l1",
    "boosting_type": "gbdt",
    "metric": "mae",
    "num_leaves": 31,
    "max_depth": 7,
    "learning_rate": 0.04,
    "feature_fraction": 0.8,
    "subsample": 0.8,
    "colsample_bytree": 0.7,
    "min_child_samples": 20,
    "reg_alpha": 0.1,
    "reg_lambda": 0.4,
    "seed": 42,
    "verbosity": -1,
}


class GlobalLightGBM:
    def __init__(self, params: dict | None = None):
        self.params = params or dict(DEFAULT_PARAMS)
        self.booster: lgb.Booster | None = None
        self.feature_names: list[str] = []
        self.categorical_features: list[str] = []
        self.best_iteration: int = 0
        self.cv_mae_mean: float = 0.0
        self.cv_mae_std: float = 0.0
        self.n_features: int = 0

    def prepare_data(
        self,
        df: pd.DataFrame,
        target_col: str = "recovered_qty",
        drop_cols: list[str] | None = None,
    ) -> tuple[pd.DataFrame, pd.Series | None]:
        drop = drop_cols or [
            "node_id", "product_id", "date",
            "recovered_qty", "qty", "qty_target",
        ]
        available = [c for c in df.columns if c not in drop]
        feature_df = df[available].copy()

        self.categorical_features = []
        for c in feature_df.columns:
            dt = str(feature_df[c].dtype)
            if dt == "object" or dt == "category" or dt.startswith("string") or dt == "str":
                codes, _ = pd.factorize(feature_df[c])
                feature_df[c] = codes
                self.categorical_features.append(c)

        feature_df = feature_df.fillna(0)
        self.feature_names = list(feature_df.columns)
        target = df[target_col] if target_col in df.columns else None
        return feature_df, target

    def train(
        self,
        df: pd.DataFrame,
        target_col: str = "recovered_qty",
        n_splits: int = 3,
        early_stopping_rounds: int = 10,
    ) -> "GlobalLightGBM":
        X, y = self.prepare_data(df, target_col)
        if y is None:
            raise ValueError("target_col not found in DataFrame")
        if len(X) < 100:
            raise ValueError(f"Training data too small: {len(X)} rows")

        cat_idxs = [i for i, c in enumerate(self.feature_names) if c in self.categorical_features]

        if n_splits < 2 or len(X) < n_splits * 5:
            dtrain = lgb.Dataset(X, y, categorical_feature=cat_idxs)
            self.booster = lgb.train(
                self.params, dtrain,
                num_boost_round=self.params.get("n_estimators", 300),
            )
            self.best_iteration = self.booster.current_iteration()
            self.cv_mae_mean = 0.0
            self.cv_mae_std = 0.0
        else:
            tscv = TimeSeriesSplit(n_splits=n_splits)
            cv_scores = []
            for train_idx, val_idx in tscv.split(X):
                X_tr, X_val = X.iloc[train_idx], X.iloc[val_idx]
                y_tr, y_val = y.iloc[train_idx], y.iloc[val_idx]
                dtrain = lgb.Dataset(X_tr, y_tr, categorical_feature=cat_idxs)
                dval = lgb.Dataset(X_val, y_val, categorical_feature=cat_idxs)
                model = lgb.train(
                    self.params, dtrain,
                    num_boost_round=self.params.get("n_estimators", 300),
                    valid_sets=[dval],
                    callbacks=[lgb.early_stopping(early_stopping_rounds),
                               lgb.log_evaluation(0)],
                )
                best = model.best_iteration
                preds = model.predict(X_val, num_iteration=best)
                cv_scores.append(float(np.abs(preds - y_val).mean()))
            self.cv_mae_mean = float(np.mean(cv_scores))
            self.cv_mae_std = float(np.std(cv_scores))
            dtrain = lgb.Dataset(X, y, categorical_feature=cat_idxs)
            self.booster = lgb.train(
                self.params, dtrain,
                num_boost_round=self.params.get("n_estimators", 300),
            )
            self.best_iteration = self.booster.current_iteration()

        self.n_features = len(self.feature_names)
        logger.info("model.trained", cv_mae_mean=self.cv_mae_mean, n_features=self.n_features)
        return self

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        if self.booster is None:
            raise RuntimeError("Model not trained")
        X, _ = self.prepare_data(df)
        for col in self.feature_names:
            if col not in X.columns:
                X[col] = 0
        X = X[self.feature_names]
        for c in self.categorical_features:
            if c in X.columns:
                codes, _ = pd.factorize(X[c])
                X[c] = codes
        return np.clip(self.booster.predict(X, num_iteration=self.best_iteration), 0, None)
