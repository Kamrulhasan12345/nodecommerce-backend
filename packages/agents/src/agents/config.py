"""Agent-specific configuration defaults."""

from pydantic import Field
from pydantic_settings import BaseSettings


class AgentSettings(BaseSettings):
    # Local Agent
    LOCAL_AGENT_MAX_ITERATIONS: int = Field(default=10, description="Max ReAct loop iterations")
    LOCAL_AGENT_SPAM_THRESHOLD: float = Field(default=0.7, description="Spam classifier threshold")
    LOCAL_AGENT_MAX_REQUESTED_QTY: float = Field(default=100000.0, description="Max allowed requested_qty")

    # Central Agent
    CENTRAL_AGENT_MAX_ITERATIONS: int = Field(default=15, description="Max ReAct loop iterations")
    CENTRAL_AGENT_STM_TTL: int = Field(default=14400, description="Redis STM TTL in seconds (4h)")
    CENTRAL_AGENT_CONFIDENCE_LOW: float = Field(default=0.4, description="Low confidence threshold")
    CENTRAL_AGENT_CONFIDENCE_MED: float = Field(default=0.7, description="Medium confidence threshold")


    # Spike detection
    SPIKE_Z_SCORE_THRESHOLD: float = Field(default=3.0, description="Z-score threshold for spike detection")

    # Guardrails
    OUTLIER_Z_SCORE_THRESHOLD: float = Field(default=2.0, description="Z-score for outlier check on past signals")

    model_config = {"env_prefix": "AGENT_"}


agent_settings = AgentSettings()
