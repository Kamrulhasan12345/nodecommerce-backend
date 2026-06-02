from sqlalchemy import JSON, Boolean, Column, Date, DateTime, Float, Integer, String

from .layer1_raw import Base


class FeatureStore(Base):
    __tablename__ = 'feature_store'
    node_id = Column(String, primary_key=True)
    product_id = Column(String, primary_key=True)
    date = Column(Date, primary_key=True)
    features = Column(JSON, nullable=False)

class RecsysScore(Base):
    __tablename__ = 'recsys_scores'
    node_id = Column(String, primary_key=True)
    product_id = Column(String, primary_key=True)
    score_date = Column(Date, primary_key=True)
    affinity_score = Column(Float, nullable=False)

class MacroForecast(Base):
    __tablename__ = 'macro_forecasts'
    district_id = Column(String, primary_key=True)
    product_id = Column(String, primary_key=True)
    forecast_date = Column(Date, primary_key=True)
    p90_macro = Column(Float, nullable=False)

class LocalModel(Base):
    __tablename__ = 'local_models'
    node_id = Column(String, primary_key=True)
    product_id = Column(String, primary_key=True)
    model_artifacts = Column(JSON, nullable=False)
    last_trained = Column(DateTime, nullable=False)
    mae_local = Column(Float, nullable=False)

class LocalForecast(Base):
    __tablename__ = 'local_forecasts'
    node_id = Column(String, primary_key=True)
    product_id = Column(String, primary_key=True)
    forecast_date = Column(Date, primary_key=True)
    p90_local = Column(Float, nullable=False)
    confidence = Column(Float, nullable=False)

class NeighborTrend(Base):
    __tablename__ = 'neighbor_trends'
    node_id = Column(String, primary_key=True)
    district_id = Column(String, primary_key=True)
    avg_p90_trend_7d = Column(Float, nullable=False)

class HybridWeight(Base):
    __tablename__ = 'hybrid_weights'
    node_id = Column(String, primary_key=True)
    product_id = Column(String, primary_key=True)
    w_local = Column(Float, nullable=False)
    w_neighbor = Column(Float, nullable=False)
    w_macro = Column(Float, nullable=False)

class DemandForecast(Base):
    __tablename__ = 'demand_forecasts'
    forecast_id = Column(String, primary_key=True)
    node_id = Column(String, nullable=False)
    product_id = Column(String, nullable=False)
    horizon_days = Column(Integer, nullable=False)
    forecast_date = Column(Date, nullable=False)
    p90_final = Column(Float, nullable=False)
    reconciled = Column(Boolean, nullable=False, default=False)

class AdjustedLocalForecast(Base):
    __tablename__ = 'adjusted_local_forecasts'
    node_id = Column(String, primary_key=True)
    product_id = Column(String, primary_key=True)
    p90_local_base = Column(Float, nullable=False)
    residual_signal = Column(Float, nullable=False)
    p90_local_adj = Column(Float, nullable=False)
    macro_collision_checked = Column(Boolean, nullable=False, default=False)
