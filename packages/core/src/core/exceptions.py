"""Custom exception classes for the demand forecasting system."""


class DemandForecastError(Exception):
    """Base exception for all demand-forecast-system errors."""

    def __init__(self, message: str, code: str = "INTERNAL_ERROR") -> None:
        self.message = message
        self.code = code
        super().__init__(self.message)

    def to_dict(self) -> dict[str, str]:
        return {"detail": self.message, "code": self.code}


class NotFoundError(DemandForecastError):
    """Raised when a requested entity is not found."""

    def __init__(self, entity_type: str, entity_id: str) -> None:
        super().__init__(
            message=f"{entity_type} '{entity_id}' not found",
            code="NOT_FOUND",
        )


class ValidationError(DemandForecastError):
    """Raised on invalid input data."""

    def __init__(self, message: str) -> None:
        super().__init__(message=message, code="VALIDATION_ERROR")


class DBError(DemandForecastError):
    """Raised on database operation failures."""

    def __init__(self, message: str = "Database operation failed") -> None:
        super().__init__(message=message, code="DB_ERROR")


class RedisError(DemandForecastError):
    """Raised on Redis operation failures."""

    def __init__(self, message: str = "Cache operation failed") -> None:
        super().__init__(message=message, code="CACHE_ERROR")


class Neo4jError(DemandForecastError):
    """Raised on Neo4j operation failures."""

    def __init__(self, message: str = "Graph operation failed") -> None:
        super().__init__(message=message, code="GRAPH_ERROR")


class AuthError(DemandForecastError):
    """Raised on authentication/authorisation failures."""

    def __init__(self, message: str = "Authentication failed") -> None:
        super().__init__(message=message, code="AUTH_ERROR")


class ConfigurationError(DemandForecastError):
    """Raised on missing or invalid configuration."""

    def __init__(self, message: str) -> None:
        super().__init__(message=message, code="CONFIG_ERROR")


class GuardrailError(DemandForecastError):
    """Raised when a guardrail check fails."""

    def __init__(self, message: str, check_type: str, cap_applied: float | None = None) -> None:
        self.check_type = check_type
        self.cap_applied = cap_applied
        super().__init__(message=message, code="GUARDRAIL_FAILURE")


class ACOError(DemandForecastError):
    """Raised during ACO matchmaking failures."""

    def __init__(self, message: str = "ACO matchmaking failed") -> None:
        super().__init__(message=message, code="ACO_ERROR")


class AgentError(DemandForecastError):
    """Raised during agent execution failures."""

    def __init__(self, message: str = "Agent execution failed") -> None:
        super().__init__(message=message, code="AGENT_ERROR")


class PipelineError(DemandForecastError):
    """Raised during pipeline job failures."""

    def __init__(self, job_name: str, message: str = "") -> None:
        msg = f"Pipeline job '{job_name}' failed" + (f": {message}" if message else "")
        super().__init__(message=msg, code="PIPELINE_ERROR")
