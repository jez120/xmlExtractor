"""Logging utilities for the XML extractor project."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

_LOGGER_CACHE: dict[str, logging.Logger] = {}

LOG_DIR = Path(__file__).resolve().parents[1] / "logs"
LOG_FILE = LOG_DIR / "xml_extractor.log"


def configure_logging(level: int = logging.INFO) -> None:
    """Configure the global logging handlers.

    The configuration is idempotent; calling it multiple times will not
    duplicate handlers. Logs are written both to the console and to a
    rotating file under :data:`LOG_FILE`.
    """

    LOG_DIR.mkdir(parents=True, exist_ok=True)

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = RotatingFileHandler(LOG_FILE, maxBytes=2_000_000, backupCount=2)
    file_handler.setFormatter(formatter)
    file_handler.setLevel(level)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    console_handler.setLevel(level)

    root = logging.getLogger()
    if not root.handlers:
        root.setLevel(level)
        root.addHandler(file_handler)
        root.addHandler(console_handler)


def get_logger(name: Optional[str] = None) -> logging.Logger:
    """Return a project logger configured with :func:`configure_logging`."""

    if not _LOGGER_CACHE:
        configure_logging()

    if name is None:
        name = "xml_extractor"

    if name not in _LOGGER_CACHE:
        _LOGGER_CACHE[name] = logging.getLogger(name)
    return _LOGGER_CACHE[name]


__all__ = ["get_logger", "configure_logging", "LOG_FILE"]
