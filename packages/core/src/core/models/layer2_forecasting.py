from datetime import datetime

from sqlalchemy import Boolean, Column, Date, DateTime, Float, Integer, String, Text, LargeBinary
from sqlalchemy.dialects.postgresql import UUID, ARRAY, JSONB

from .layer1_raw import Base


class FeatureStore(Base):
    """v3: 94 typed columns (no f_agent_* — those are now post-model trust adjustment)."""
    __tablename__ = 'feature_store'
    upazila_id = Column(String, primary_key=True)
    product_id = Column(String, primary_key=True)
    period = Column(Date, primary_key=True)

    # Time series features (13 cols)
    f_ts_lag_1 = Column(Float)
    f_ts_lag_2 = Column(Float)
    f_ts_lag_4 = Column(Float)
    f_ts_lag_8 = Column(Float)
    f_ts_lag_12 = Column(Float)
    f_ts_lag_52 = Column(Float)
    f_ts_roll_mean_4 = Column(Float)
    f_ts_roll_mean_12 = Column(Float)
    f_ts_roll_std_4 = Column(Float)
    f_ts_roll_std_12 = Column(Float)
    f_ts_yoy_ratio = Column(Float)
    f_ts_trend_slope = Column(Float)
    f_ts_obs_count = Column(Integer)

    # Upazila features (7 cols)
    f_upz_demand_index = Column(Float)
    f_upz_urban_score = Column(Float)
    f_upz_log_population = Column(Float)
    f_upz_log_income = Column(Float)
    f_upz_connectivity = Column(Float)
    f_upz_seasonality_ratio = Column(Float)
    f_upz_cluster_id = Column(Integer)

    # Product features (4 cols)
    f_prd_log_price = Column(Float)
    f_prd_price_change_pct = Column(Float)
    f_prd_is_perishable = Column(Integer)
    f_prd_shelf_life_days = Column(Integer)

    # Graph features (4 cols)
    f_graph_mean_di_district_nbrs = Column(Float)
    f_graph_mean_demand_corr = Column(Float)
    f_graph_top_co_demand_corr = Column(Float)
    f_graph_co_demand_velocity = Column(Float)

    # Holiday event features (24 cols: 4 subtypes × 6 cols)
    f_holiday_eid_adha_effect = Column(Float)
    f_holiday_eid_adha_lead_lag = Column(Float)
    f_holiday_eid_adha_weeks_to_start = Column(Integer)
    f_holiday_eid_adha_weeks_since_end = Column(Integer)
    f_holiday_eid_adha_uncertainty = Column(Float)
    f_holiday_eid_adha_impact_poss = Column(Float)
    f_holiday_eid_fitr_effect = Column(Float)
    f_holiday_eid_fitr_lead_lag = Column(Float)
    f_holiday_eid_fitr_weeks_to_start = Column(Integer)
    f_holiday_eid_fitr_weeks_since_end = Column(Integer)
    f_holiday_eid_fitr_uncertainty = Column(Float)
    f_holiday_eid_fitr_impact_poss = Column(Float)
    f_holiday_ramadan_effect = Column(Float)
    f_holiday_ramadan_lead_lag = Column(Float)
    f_holiday_ramadan_weeks_to_start = Column(Integer)
    f_holiday_ramadan_weeks_since_end = Column(Integer)
    f_holiday_ramadan_uncertainty = Column(Float)
    f_holiday_ramadan_impact_poss = Column(Float)
    f_holiday_pahela_baishakh_effect = Column(Float)
    f_holiday_pahela_baishakh_lead_lag = Column(Float)
    f_holiday_pahela_baishakh_weeks_to_start = Column(Integer)
    f_holiday_pahela_baishakh_weeks_since_end = Column(Integer)
    f_holiday_pahela_baishakh_uncertainty = Column(Float)
    f_holiday_pahela_baishakh_impact_poss = Column(Float)

    # Weather event features (18 cols: 3 types × 6 cols)
    f_weather_cyclone_effect = Column(Float)
    f_weather_cyclone_lead_lag = Column(Float)
    f_weather_cyclone_weeks_to_start = Column(Integer)
    f_weather_cyclone_weeks_since_end = Column(Integer)
    f_weather_cyclone_uncertainty = Column(Float)
    f_weather_cyclone_impact_poss = Column(Float)
    f_weather_flood_effect = Column(Float)
    f_weather_flood_lead_lag = Column(Float)
    f_weather_flood_weeks_to_start = Column(Integer)
    f_weather_flood_weeks_since_end = Column(Integer)
    f_weather_flood_uncertainty = Column(Float)
    f_weather_flood_impact_poss = Column(Float)
    f_weather_heatwave_effect = Column(Float)
    f_weather_heatwave_lead_lag = Column(Float)
    f_weather_heatwave_weeks_to_start = Column(Integer)
    f_weather_heatwave_weeks_since_end = Column(Integer)
    f_weather_heatwave_uncertainty = Column(Float)
    f_weather_heatwave_impact_poss = Column(Float)

    # Supply disruption features (8 cols)
    f_supply_disruption_effect = Column(Float)
    f_supply_disruption_lead_lag = Column(Float)
    f_supply_disruption_weeks_to_start = Column(Integer)
    f_supply_disruption_weeks_since_end = Column(Integer)
    f_supply_disruption_uncertainty = Column(Float)
    f_supply_disruption_impact_poss = Column(Float)
    f_supply_disruption_scope = Column(String)
    f_supply_disruption_severity = Column(Float)

    # Economic event features (5 cols)
    f_economic_inflation_rate = Column(Float)
    f_economic_fuel_price_change = Column(Float)
    f_economic_currency_change = Column(Float)
    f_economic_weeks_to_start = Column(Integer)
    f_economic_uncertainty = Column(Float)

    # Social event features (4 cols)
    f_social_hartal_is_active = Column(Integer)
    f_social_hartal_weeks_since_end = Column(Integer)
    f_social_protest_effect = Column(Float)
    f_social_protest_weeks_to_start = Column(Integer)

    # Calendar features (5 cols)
    f_cal_week_of_year = Column(Integer)
    f_cal_month = Column(Integer)
    f_cal_quarter = Column(Integer)
    f_cal_is_monsoon = Column(Integer)
    f_cal_is_cyclone_season = Column(Integer)

    # RecSys affinity (1 col)
    f_affinity_score = Column(Float)

    computed_at = Column(DateTime(timezone=True), default=datetime.utcnow)


class RecsysScore(Base):
    __tablename__ = 'recsys_scores'
    node_id = Column(String, primary_key=True)
    product_id = Column(String, primary_key=True)
    score_date = Column(Date, primary_key=True)
    affinity_score = Column(Float, nullable=False)


class DemandForecast(Base):
    """v3: quantile forecasts with SHAP decomposition, no blend columns."""
    __tablename__ = 'demand_forecasts'
    upazila_id = Column(String, primary_key=True)
    product_id = Column(String, primary_key=True)
    period = Column(Date, primary_key=True)
    horizon_days = Column(Integer, primary_key=True)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)

    # Quantile forecasts
    F_P50 = Column(Float, nullable=False)
    F_P75 = Column(Float, nullable=False)
    F_P90 = Column(Float, nullable=False)
    IW = Column(Float)

    # SHAP decomposition (grouped by prefix)
    delta_baseline = Column(Float)
    delta_ts = Column(Float)
    delta_upazila = Column(Float)
    delta_holiday = Column(Float)
    delta_event = Column(Float)
    delta_affinity = Column(Float)
    delta_calendar = Column(Float)

    # Agent context (for monitoring)
    agent_adjustment = Column(Float)
    agent_participation = Column(Float)
    agent_surge_ratio = Column(Float)
    agent_days_of_cover = Column(Float)

    # Cold-start flag
    obs_count = Column(Integer)
    is_cold_start = Column(Boolean, default=False)

    # Active events during this period
    active_events = Column(JSONB)

    model_version = Column(String)
    generated_at = Column(DateTime(timezone=True), default=datetime.utcnow)

    reconciled = Column(Boolean, default=False)


class LgbModel(Base):
    __tablename__ = "lgb_model"
    model_id = Column(Integer, primary_key=True, autoincrement=True)
    trained_date = Column(Date, nullable=False)
    horizon = Column(Integer, nullable=False)
    model_blob = Column(LargeBinary, nullable=False)
    feature_names = Column(ARRAY(Text), nullable=False)
    categorical_features = Column(ARRAY(Text), default=list)
    cv_mae_mean = Column(Float)
    cv_mae_std = Column(Float)
    best_iteration = Column(Integer)
    n_features = Column(Integer)
    mlflow_run_id = Column(Text)


class GraphRagCache(Base):
    """v3: renamed columns, stores per-upazila graph context."""
    __tablename__ = "graphrag_cache"
    upazila_id = Column(String, primary_key=True)
    product_id = Column(String, primary_key=True)
    materialized_date = Column(Date, primary_key=True)
    materialized_at = Column(DateTime(timezone=True), nullable=False)
    affinity_score = Column(Float, nullable=True)
    neighbor_di_mean = Column(Float)
    neighbor_demand_corr_mean = Column(Float)
    top_co_demand_corr = Column(Float)
    event_history = Column(JSONB)


class AgentSignal(Base):
    """v3: typed features instead of multiplier — reseller signals for LightGBM."""
    __tablename__ = "agent_signals"
    signal_id = Column(UUID, primary_key=True)
    reseller_id = Column(String, nullable=False)
    upazila_id = Column(String, nullable=False)
    product_id = Column(String, nullable=False)
    requested_qty = Column(Float, nullable=False)
    surplus_qty = Column(Float, default=0)
    current_stock = Column(Float)
    sales_rate = Column(Float)
    confidence = Column(String)
    period = Column(Date, nullable=False)
    is_outlier = Column(Boolean, default=False)
    outlier_reason = Column(String)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)
    logged_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


class PipelineCheckpoint(Base):
    __tablename__ = "pipeline_checkpoints"
    job_name = Column(String, primary_key=True)
    checkpoint_date = Column(Date, primary_key=True)
    horizon = Column(Integer, primary_key=True, default=7)
    status = Column(String, nullable=False, default="pending")
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    error_message = Column(Text, nullable=True)
    metadata_json = Column(JSONB)


class MonitoringImputationStats(Base):
    __tablename__ = "monitoring_imputation_stats"
    run_date = Column(Date, primary_key=True)
    product_id = Column(String, primary_key=True)
    imputation_ratio = Column(Float, nullable=False)
    mu_estimate = Column(Float)
    sigma_estimate = Column(Float)
    n_obs = Column(Integer)


class DeadLetterQueue(Base):
    __tablename__ = "dead_letter_queue"
    id = Column(Integer, primary_key=True, autoincrement=True)
    source = Column(String, nullable=False)
    node_id = Column(String, nullable=True)
    product_id = Column(String, nullable=True)
    payload = Column(JSONB, nullable=True)
    error = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)
    resolved_at = Column(DateTime(timezone=True))


class ResellerTrust(Base):
    """Per-reseller trust score and volume weight for post-model adjustment."""
    __tablename__ = "reseller_trust"
    reseller_id = Column(String, primary_key=True)
    upazila_id = Column(String, nullable=False)
    product_id = Column(String, nullable=False)
    trust_score = Column(Float, nullable=False, default=0.5)
    weight = Column(Float, nullable=False, default=0.05)
    signal_count = Column(Integer, default=0)
    last_accuracy = Column(Float)
    last_requested_qty = Column(Float)
    last_period = Column(Date)
    last_updated = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)
