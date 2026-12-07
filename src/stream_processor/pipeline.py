"""Building the lazy pipeline: source -> parse -> validate -> filter -> transform."""

from collections import Counter
from collections.abc import Iterable, Iterator
from decimal import Decimal
from pathlib import Path
from typing import TypeVar

from stream_processor.filters import (
    filter_by_client,
    filter_by_min_balance,
    validate_rows,
)
from stream_processor.models import AppliedOperation, OperationRecord
from stream_processor.parsers import parse_csv_rows
from stream_processor.readers import clean_lines, iter_csv_files, read_many
from stream_processor.transformations import apply_operations, normalize_clients

T = TypeVar("T")


def log_stage(name: str, items: Iterable[T], counters: Counter[str]) -> Iterator[T]:
    """Pass items through unchanged and count how many left the stage."""
    for item in items:
        counters[name] += 1
        yield item


def build_records(
    source: Path,
    invalid: Counter[str] | None = None,
    stages: Counter[str] | None = None,
) -> Iterator[OperationRecord]:
    """Source + parsing + validation + normalization.

    `source` may be one CSV file or a directory with CSV files in sub-folders.
    """
    counters: Counter[str] = Counter() if stages is None else stages
    lines = log_stage("read", read_many(iter_csv_files(source)), counters)
    rows = log_stage("parsed", parse_csv_rows(clean_lines(lines)), counters)
    valid = log_stage("valid", validate_rows(rows, invalid), counters)
    return normalize_clients(valid)


def build_pipeline(
    source: Path,
    *,
    client: str | None = None,
    min_balance: Decimal | None = None,
    balances: dict[str, Decimal] | None = None,
    invalid: Counter[str] | None = None,
    stages: Counter[str] | None = None,
) -> Iterator[AppliedOperation]:
    """Full lazy pipeline. Nothing is read until the result is iterated."""
    counters: Counter[str] = Counter() if stages is None else stages
    records: Iterator[OperationRecord] = build_records(source, invalid, counters)
    if client:
        records = filter_by_client(records, client)
    if min_balance is not None:
        records = filter_by_min_balance(records, min_balance)
    records = log_stage("filtered", records, counters)
    return log_stage("applied", apply_operations(records, balances), counters)
