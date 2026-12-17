"""Logging for the MinaR backend: console + rotating file, one format everywhere.

Settings (environment):
    LOG_LEVEL   INFO by default (DEBUG, WARNING, ERROR also work)
    LOG_DIR     folder for minar.log; default backend/logs. Empty string = console only.
"""
from __future__ import annotations

import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"
DEFAULT_LOG_DIR = Path(__file__).resolve().parent / "logs"

_configured = False


def setup_logging() -> logging.Logger:
    """Configure the root logger once. Safe to call more than once (uvicorn reload, tests)."""
    global _configured
    root = logging.getLogger()
    if _configured:
        return logging.getLogger("minar")

    level = getattr(logging, os.environ.get("LOG_LEVEL", "INFO").upper(), logging.INFO)
    root.setLevel(level)
    formatter = logging.Formatter(LOG_FORMAT)

    console = logging.StreamHandler()
    console.setFormatter(formatter)
    root.addHandler(console)

    log_dir = os.environ.get("LOG_DIR", str(DEFAULT_LOG_DIR))
    if log_dir:
        try:
            Path(log_dir).mkdir(parents=True, exist_ok=True)
            file_handler = RotatingFileHandler(
                Path(log_dir) / "minar.log", maxBytes=2_000_000, backupCount=5, encoding="utf-8"
            )
            file_handler.setFormatter(formatter)
            root.addHandler(file_handler)
        except OSError as exc:  # read-only disk etc.: keep console logging
            root.warning("file logging disabled: %s", exc)

    # uvicorn prints its own access line; ours (minar.http) has latency and request id, so silence the duplicate.
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    _configured = True
    return logging.getLogger("minar")
