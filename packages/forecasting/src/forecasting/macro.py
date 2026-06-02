
import pandas as pd
import xgboost as xgb


class MacroForecaster:
    def __init__(self):
        """District-level macro forecaster using XGBoost."""
        self.model = xgb.XGBRegressor(
            objective='reg:squarederror',
            n_estimators=100,
            learning_rate=0.1,
            max_depth=6,
            random_state=42,
            n_jobs=-1
        )
        
    def prepare_data(
        self, df: pd.DataFrame, target_col: str = 'qty_target'
    ) -> tuple[pd.DataFrame, pd.Series]:
        features = df.drop(
            columns=['district_id', 'product_id', 'date', target_col], errors='ignore'
        )
        features = features.select_dtypes(include=['number', 'bool'])
        target = df[target_col] if target_col in df.columns else None
        return features, target

    def train(self, df: pd.DataFrame):
        X, y = self.prepare_data(df)
        self.model.fit(X, y)
        
    def predict(self, df: pd.DataFrame) -> pd.Series:
        X, _ = self.prepare_data(df)
        return self.model.predict(X)
