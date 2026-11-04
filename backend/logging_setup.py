"""Logging for the backend's own modules (every logger under ``backend``).

Only the ``backend`` logger is configured, not the root logger, so third-party
libraries keep their defaults: httpx, for one, would otherwise log every
request URL to the model provider at INFO. uvicorn configures its own loggers.
"""

import logging
import os
from logging.handlers import RotatingFileHandler

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def configure_logging() -> None:
    """Send backend records at LOG_LEVEL (default INFO) to stderr and, when
    LOG_FILE is set, to that file (rotated at 5 MB, five old files kept)."""
    logger = logging.getLogger("backend")
    if logger.handlers:  # already configured in this process
        return
    level = os.getenv("LOG_LEVEL", "INFO").strip().upper()
    if level not in logging.getLevelNamesMapping():
        level = "INFO"
    formatter = logging.Formatter(LOG_FORMAT)
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    log_file = os.getenv("LOG_FILE", "").strip()
    if log_file:
        handlers.append(
            RotatingFileHandler(log_file, maxBytes=5_000_000, backupCount=5, encoding="utf-8")
        )
    for handler in handlers:
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    logger.setLevel(level)
