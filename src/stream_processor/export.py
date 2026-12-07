"""Sink: streaming export of applied operations to a new CSV file."""

import csv
from collections.abc import Iterable
from pathlib import Path

from stream_processor.models import AppliedOperation

EXPORT_FIELDS: tuple[str, ...] = AppliedOperation._fields


def export_operations(operations: Iterable[AppliedOperation], path: Path) -> int:
    """Write rows as they arrive; returns the number of written rows."""
    path.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(EXPORT_FIELDS)
        for operation in operations:
            writer.writerow(operation)
            written += 1
    return written
