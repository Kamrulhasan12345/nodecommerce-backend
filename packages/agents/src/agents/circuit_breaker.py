from datetime import UTC, datetime, timedelta
from enum import Enum
from threading import Lock

import structlog

logger = structlog.get_logger(__name__)


class CircuitState(Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class GroqCircuitBreaker:
    def __init__(
        self,
        failure_threshold: int = 5,
        recovery_timeout_seconds: int = 30,
        half_open_max_retries: int = 2,
    ):
        self._failure_threshold = failure_threshold
        self._recovery_timeout = timedelta(seconds=recovery_timeout_seconds)
        self._half_open_max_retries = half_open_max_retries
        self._state = CircuitState.CLOSED
        self._failure_count = 0
        self._last_failure_time: datetime | None = None
        self._half_open_attempts = 0
        self._lock = Lock()

    @property
    def state(self) -> CircuitState:
        with self._lock:
            if self._state == CircuitState.OPEN and self._last_failure_time:
                if datetime.now(UTC) - self._last_failure_time >= self._recovery_timeout:
                    self._state = CircuitState.HALF_OPEN
                    self._half_open_attempts = 0
                    logger.info("circuit.transition", to="half_open")
            return self._state

    def record_success(self) -> None:
        with self._lock:
            if self._state == CircuitState.HALF_OPEN:
                self._half_open_attempts += 1
                if self._half_open_attempts >= self._half_open_max_retries:
                    self._state = CircuitState.CLOSED
                    self._failure_count = 0
                    self._last_failure_time = None
                    self._half_open_attempts = 0
                    logger.info("circuit.transition", to="closed")

    def record_failure(self) -> None:
        with self._lock:
            self._failure_count += 1
            self._last_failure_time = datetime.now(UTC)
            if self._state == CircuitState.HALF_OPEN:
                self._state = CircuitState.OPEN
                self._half_open_attempts = 0
                logger.info("circuit.transition", to="open")
            elif self._failure_count >= self._failure_threshold:
                self._state = CircuitState.OPEN
                logger.info("circuit.transition", to="open", failures=self._failure_count)

    def is_request_allowed(self) -> bool:
        return self.state in (CircuitState.CLOSED, CircuitState.HALF_OPEN)

    def call_or_raise(self, fn, fallback=None):
        if not self.is_request_allowed():
            logger.warning("circuit.open.rejecting")
            if fallback is not None:
                return fallback
            raise RuntimeError("Circuit breaker is OPEN")
        try:
            result = fn()
            self.record_success()
            return result
        except Exception as e:
            self.record_failure()
            raise


groq_circuit_breaker = GroqCircuitBreaker()
