
import lightgbm as lgb
import pandas as pd


class LocalForecaster:
    def __init__(self, node_id: str):
        """Node-level forecaster (one per upazila)."""
        self.node_id = node_id
        # LightGBM is lightweight enough to have ~495 models in memory or disk easily
        self.model = lgb.LGBMRegressor(
            n_estimators=50,
            learning_rate=0.05,
            max_depth=5,
            random_state=42,
            n_jobs=1 # Single threaded here because joblib runs models in parallel
        )
        self.is_trained = False
        
    def prepare_data(
        self, df: pd.DataFrame, target_col: str = 'qty_target'
    ) -> tuple[pd.DataFrame, pd.Series]:
        """
        Features expected:
        - lag_7d_mean, lag_14d_mean, lag_28d_mean
        - is_ramadan, days_to_eid_fitr, etc.
        - affinity_score (from recsys)
        """
        features = df.drop(
            columns=['node_id', 'product_id', 'district_id', 'date', target_col],
            errors='ignore',
        )
        # Keep only numeric + bool columns — LightGBM rejects object/string types
        features = features.select_dtypes(include=['number', 'bool'])
        target = df[target_col] if target_col in df.columns else None
        return features, target

    def train(self, df: pd.DataFrame):
        X, y = self.prepare_data(df)
        if len(X) < 10:
            # Not enough data to train a meaningful model, skip
            return False
            
        self.model.fit(X, y)
        self.is_trained = True
        return True
        
    def predict(self, df: pd.DataFrame) -> pd.Series:
        if not self.is_trained:
            return pd.Series([float("nan")] * len(df))

        X, _ = self.prepare_data(df)
        return self.model.predict(X)
