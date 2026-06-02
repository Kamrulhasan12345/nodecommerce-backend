"""Structured logging configuration using structlog.

JSON format in production, pretty-print in development.
"""

import logging
import os

import structlog

DEV_ENV = os.getenv("ENV", "development") in ("development", "dev", "local")


def setup_logging() -> None:
    """Configure structlog once at application startup."""

    shared_processors: list[structlog.types.Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.UnicodeDecoder(),
    ]

    if DEV_ENV:
        shared_processors.append(structlog.dev.ConsoleRenderer())
    else:
        shared_processors.append(structlog.processors.JSONRenderer())

    structlog.configure(
        processors=[
            structlog.stdlib.filter_by_level,
            *shared_processors,
        ],
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    # Redirect standard library logging to structlog
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO if not DEV_ENV else logging.DEBUG)

    # Disable uvicorn access logs in JSON mode
    if not DEV_ENV:
        for name in ("uvicorn.access", "uvicorn.error", "httpx"):
            logging.getLogger(name).setLevel(logging.WARNING)


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    return structlog.get_logger(name or __name__)
