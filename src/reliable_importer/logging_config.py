"""Logging setup: rotating file + console, with masking of bank details."""

import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
CONSOLE_FORMAT = "%(levelname)-8s | %(message)s"

ACCOUNT_PATTERN = re.compile(r"\bUA(\d{4})(\d{4})\b")


class SensitiveDataFilter(logging.Filter):
    """Last line of defence: masks any account number that reaches a log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        masked = ACCOUNT_PATTERN.sub(r"UA****\2", message)
        if masked != message:
            record.msg = masked
            record.args = None
        return True


def configure_logging(
    level: str,
    path: Path,
    *,
    max_bytes: int = 1_048_576,
    backup_count: int = 3,
    console: bool = True,
) -> None:
    """Configure the root logger. The log directory is created when missing."""
    path.parent.mkdir(parents=True, exist_ok=True)
    numeric_level = getattr(logging, level.upper(), logging.INFO)

    file_handler = RotatingFileHandler(
        path, maxBytes=max_bytes, backupCount=backup_count, encoding="utf-8"
    )
    file_handler.setFormatter(logging.Formatter(LOG_FORMAT))
    handlers: list[logging.Handler] = [file_handler]
    if console:
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(logging.Formatter(CONSOLE_FORMAT))
        handlers.append(console_handler)
    for handler in handlers:
        handler.addFilter(SensitiveDataFilter())

    logging.basicConfig(level=numeric_level, handlers=handlers, force=True)
