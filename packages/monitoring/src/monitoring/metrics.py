from prometheus_client import Counter, Gauge, Histogram

pipeline_job_duration = Histogram(
    "pipeline_job_duration_seconds",
    "Duration of pipeline jobs",
    ["job_name"],
    buckets=[1, 5, 10, 30, 60, 120, 300, 600, 1800, 3600],
)

pipeline_job_success = Counter(
    "pipeline_job_success_total",
    "Count of successful pipeline job runs",
    ["job_name"],
)

pipeline_job_failure = Counter(
    "pipeline_job_failure_total",
    "Count of failed pipeline job runs",
    ["job_name"],
)

pipeline_job_last_success = Gauge(
    "pipeline_job_last_success_timestamp",
    "Timestamp of last successful pipeline job run",
    ["job_name"],
)

forecast_count = Gauge(
    "forecast_count",
    "Number of demand forecasts by horizon and product",
    ["horizon", "product_id"],
)

forecast_coverage_pct = Gauge(
    "forecast_coverage_pct",
    "Percentage of node-product pairs with forecasts",
    ["district_id"],
)

forecast_mape = Gauge(
    "forecast_mape",
    "Mean Absolute Percentage Error per district",
    ["district_id"],
)

forecast_wape = Gauge(
    "forecast_wape",
    "Weighted Absolute Percentage Error per district",
    ["district_id"],
)

agent_run_duration = Histogram(
    "agent_run_duration_seconds",
    "Duration of agent runs",
    ["agent_type", "trigger_type"],
    buckets=[1, 5, 10, 30, 60, 120, 300],
)

agent_run_total = Counter(
    "agent_run_total",
    "Count of agent runs by agent type",
    ["agent_type", "result"],
)

agent_tokens_used = Counter(
    "agent_tokens_used_total",
    "LLM tokens consumed by agents",
    ["agent_type"],
)

aco_run_duration = Histogram(
    "aco_run_duration_seconds",
    "Duration of ACO matchmaking runs",
    ["run_type"],
    buckets=[0.1, 0.5, 1, 2, 5, 10, 30, 60],
)

aco_run_total = Counter(
    "aco_run_total",
    "Count of ACO runs by run type and result",
    ["run_type", "result"],
)

aco_offers_made = Counter(
    "aco_offers_made_total",
    "Total offers made by ACO",
    ["status"],
)

aco_acceptance_rate = Gauge(
    "aco_acceptance_rate",
    "Running acceptance rate for ACO offers",
)

aco_queue_depth = Gauge(
    "aco_queue_depth",
    "Current depth of the fulfillment queue by priority",
    ["priority"],
)

aco_stuck_items = Gauge(
    "aco_stuck_items",
    "Count of items stuck in fulfillment queue beyond SLA",
)

hitl_queue_depth = Gauge(
    "hitl_queue_depth",
    "Current number of open HITL escalations",
)

recsys_affinity_scores = Gauge(
    "recsys_affinity_scores_count",
    "Number of recsys affinity scores written",
)

recsys_model_version = Gauge(
    "recsys_model_version",
    "Current recsys model version as epoch count",
)

feature_store_row_count = Gauge(
    "feature_store_row_count",
    "Number of rows in the feature store",
)

cache_hit_ratio = Gauge(
    "cache_hit_ratio",
    "Cache hit ratio for Redis lookups",
)

db_connection_pool_size = Gauge(
    "db_connection_pool_size",
    "Current size of DB connection pool",
)

inventory_stock_level = Gauge(
    "inventory_stock_level",
    "Current stock level by node and product",
    ["node_id", "product_id"],
)

inventory_reservation_count = Gauge(
    "inventory_reservation_count",
    "Number of active inventory reservations",
)
