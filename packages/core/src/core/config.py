from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Database
    DATABASE_URL: str = Field(
        default="postgresql+asyncpg://nodecommerce:nodecommerce@localhost:5432/nodecommerce",
        description="Async PostgreSQL connection string",
    )

    # Redis
    REDIS_URL: str = Field(
        default="redis://localhost:6379/0", description="Redis connection string"
    )

    # Neo4j
    NEO4J_URI: str = Field(
        default="bolt://localhost:7687", description="Neo4j bolt connection string"
    )
    NEO4J_PASSWORD: str = Field(default="password", description="Neo4j password")
    NEO4J_USER: str = Field(default="neo4j", description="Neo4j user")

    # AI/LLM — Groq free-tier
    GROQ_API_KEY: str = Field(default="", description="Groq API key for free-tier models")
    GROQ_MODEL: str = Field(default="llama-3.1-8b-instant", description="Groq model to use")

    # MLflow
    MLFLOW_TRACKING_URI: str = Field(
        default="sqlite:///mlflow.db", description="MLflow tracking URI"
    )

    # API configuration
    API_HOST: str = "0.0.0.0"
    API_PORT: int = 8000
    API_WORKERS: int = 4

    # ─── v1 GraphRAG Materialization ───────────────────────
    GRAPHRAG_CACHE_TTL_HOURS: int = Field(default=2, description="Hours before Redis cache entry expires")
    GRAPHRAG_CACHE_RETENTION_DAYS: int = Field(default=2, description="Days to keep graphrag_cache in Postgres")
    GRAPHRAG_NEO4J_BATCH_SIZE: int = Field(default=50_000, description="Rows per Cypher batch for materialization")

    # ─── v1 LightGBM Model ────────────────────────────────
    LGB_N_ESTIMATORS: int = Field(default=300, description="Number of LightGBM boosting rounds")
    LGB_LEARNING_RATE: float = Field(default=0.05, description="LightGBM learning rate")
    LGB_MAX_DEPTH: int = Field(default=7, description="LightGBM max tree depth")
    LGB_NUM_LEAVES: int = Field(default=63, description="LightGBM max leaves per tree")
    LGB_MODEL_VERSIONS: int = Field(default=3, description="Number of model versions to keep for fallback")

    # ─── v1 Monitoring ────────────────────────────────────
    PSI_ALERT_THRESHOLD: float = Field(default=0.2, description="Population Stability Index alert threshold")
    IMPUTATION_RATIO_ALERT: float = Field(default=0.3, description="Max acceptable imputation ratio per category")
    FEATURE_STALE_DAYS: int = Field(default=2, description="Max age of feature_store before alerting")
    TRAINING_STALE_DAYS: int = Field(default=10, description="Max age of lgb_model before alerting")

    # ─── v1 API Explain Endpoint ──────────────────────────
    EXPLAIN_RATE_LIMIT: int = Field(default=10, description="Max ?explain=true requests per minute per IP")

    # ─── v3 Feature Group Flags ───────────────────────────
    FEATURE_GROUP_TS: bool = Field(default=True, description="Compute time-series features (lags, rolls)")
    FEATURE_GROUP_CALENDAR: bool = Field(default=True, description="Compute calendar features")
    FEATURE_GROUP_HOLIDAY: bool = Field(default=True, description="Compute holiday event features")
    FEATURE_GROUP_GRAPH: bool = Field(default=True, description="Compute graph features from Neo4j")
    FEATURE_GROUP_AGENT: bool = Field(default=True, description="Compute agent stats for monitoring (signals drive post-model trust-weighted adj, not LightGBM)")
    FEATURE_GROUP_WEATHER: bool = Field(default=True, description="Compute weather event features")
    FEATURE_GROUP_SUPPLY: bool = Field(default=True, description="Compute supply disruption features")

    # ─── v3 Cold-start ───────────────────────────────────
    COLD_START_K: int = Field(default=5, description="Number of nearest neighbors for cold-start imputation")
    COLD_START_MIN_UPZILAS: int = Field(default=3, description="Min known upazilas before cold-start queries work")
    COLD_START_FORCE_SKLEARN: bool = Field(default=False, description="Force sklearn backend even if FAISS is available")
    COLD_START_INDEX_PATH: str = Field(default="/tmp/cold_start_index.pkl", description="Path to persist pickled ColdStartIndex")

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", case_sensitive=True, extra="ignore"
    )


settings = Settings()
