"""Context managers and small helpers shared by readers and exporters."""

import gzip
import io
import logging
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from time import perf_counter
from typing import IO, TypeVar

from reliable_importer.exceptions import ApplicationError

logger = logging.getLogger(__name__)

T = TypeVar("T")


@contextmanager
def logged_operation(operation: str) -> Iterator[None]:
    """Log start, duration and failure (with traceback) of a block."""
    logger.info("%s started", operation)
    start = perf_counter()
    try:
        yield
    except ApplicationError as error:
        # expected failure: a short message, the caller decides what to do
        logger.error(
            "%s failed after %.3f s: %s", operation, perf_counter() - start, error
        )
        raise
    except Exception:
        # programming error: keep the full traceback in the log
        logger.exception("%s failed after %.3f s", operation, perf_counter() - start)
        raise
    else:
        logger.info("%s finished in %.3f s", operation, perf_counter() - start)


def retry(
    action: Callable[[], T],
    *,
    attempts: int = 3,
    delay: float = 0.2,
    retry_on: tuple[type[OSError], ...] = (PermissionError,),
) -> T:
    """Repeat an action that failed with a transient file access error.

    On Windows a file opened by another program (Excel, antivirus) raises
    PermissionError for a short time; a missing file is not retried.
    """
    for attempt in range(1, attempts + 1):
        try:
            return action()
        except retry_on as error:
            if attempt == attempts:
                raise
            logger.warning(
                "Attempt %d/%d failed: %s; retrying in %.1f s",
                attempt,
                attempts,
                error.__class__.__name__,
                delay,
            )
            time.sleep(delay)
    raise AssertionError("unreachable")  # pragma: no cover


def is_gzip(path: Path) -> bool:
    return path.suffix.lower() == ".gz"


def data_suffix(path: Path) -> str:
    """Format suffix without compression: data.jsonl.gz -> .jsonl."""
    suffixes = [suffix.lower() for suffix in path.suffixes]
    if suffixes and suffixes[-1] == ".gz":
        suffixes = suffixes[:-1]
    return suffixes[-1] if suffixes else ""


def open_text(
    path: Path,
    mode: str = "r",
    *,
    newline: str | None = None,
    compress: bool | None = None,
) -> IO[str]:
    """Open a text file, transparently (de)compressing *.gz files.

    compress overrides the check of the extension (a temporary file of
    result.json.gz is named result.json.gz.tmp but must be compressed too).
    """
    # reading with utf-8-sig also accepts files that Excel saved with a BOM
    # (found by lab 6 tests); writing stays plain utf-8
    encoding = "utf-8-sig" if mode == "r" else "utf-8"
    if is_gzip(path) if compress is None else compress:
        # the caller closes the returned wrapper (it is used in a with block)
        binary = gzip.GzipFile(path, mode + "b")
        return io.TextIOWrapper(binary, encoding=encoding, newline=newline)
    return path.open(mode, encoding=encoding, newline=newline)
