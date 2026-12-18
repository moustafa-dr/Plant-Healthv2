"""Centralized logging configuration (stdlib logging only)."""

import logging
import sys

_CONFIGURED = False


def setup_logging(level: str = "INFO") -> logging.Logger:
    """Configure the root ``app`` logger once. Safe to call repeatedly."""
    global _CONFIGURED
    logger = logging.getLogger("app")
    if _CONFIGURED:
        return logger

    numeric = getattr(logging, level.upper(), logging.INFO)
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    )
    logger.handlers.clear()
    logger.addHandler(handler)
    logger.setLevel(numeric)
    logger.propagate = False
    _CONFIGURED = True
    return logger
