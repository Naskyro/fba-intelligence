"""Structured logging configuration using structlog."""
from __future__ import annotations

import logging
import re
import sys

import structlog


# Pattern to redact API keys from log strings
_KEY_PATTERN = re.compile(r"(?i)(api[_-]?key|access[_-]?key|token)=([A-Za-z0-9_\-]{8,})")
_URL_KEY_PATTERN = re.compile(r"(https?://[^?]*\?[^&]*key=)([A-Za-z0-9_\-]{8,})")


def _redact_credentials(logger: object, method: str, event_dict: dict) -> dict:  # noqa: ANN001
    """Processor: redact API keys and credentials from log events."""
    for field in ("url", "request_url", "event", "message", "error"):
        val = event_dict.get(field)
        if isinstance(val, str):
            val = _KEY_PATTERN.sub(r"\1=***REDACTED***", val)
            val = _URL_KEY_PATTERN.sub(r"\1***REDACTED***", val)
            event_dict[field] = val
    return event_dict


def configure_logging(level: str = "INFO") -> None:
    """Configure structlog for the application."""
    log_level = getattr(logging, level.upper(), logging.INFO)

    shared_processors: list = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        _redact_credentials,
    ]

    structlog.configure(
        processors=shared_processors + [
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    formatter = structlog.stdlib.ProcessorFormatter(
        processor=structlog.dev.ConsoleRenderer(colors=sys.stderr.isatty()),
        foreign_pre_chain=shared_processors,
    )

    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.addHandler(handler)
    root_logger.setLevel(log_level)

    # Silence noisy libraries
    for noisy in ("urllib3", "httpx", "httpcore", "sqlalchemy.engine"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
