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

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", case_sensitive=True, extra="ignore"
    )


settings = Settings()
