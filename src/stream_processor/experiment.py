"""Eager vs lazy experiment: elapsed time, peak memory, time to first result."""

import csv
import tracemalloc
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from time import perf_counter
from typing import NamedTuple, TypeVar

from stream_processor.analytics import StreamTotals, aggregate
from stream_processor.filters import InvalidRecordError, find_first, to_record
from stream_processor.generate import generate_operations_file
from stream_processor.models import AppliedOperation, OperationRecord
from stream_processor.pipeline import build_pipeline
from stream_processor.transformations import apply_operations, normalize_clients

R = TypeVar("R")
SIZES: tuple[int, ...] = (10_000, 100_000, 500_000)
EARLY_TERMINATION_SIZE = 1_000_000


# ---------- the same processing, two ways ----------


def eager_applied(path: Path, balances: dict[str, Decimal]) -> list[AppliedOperation]:
    """Eager version: every stage builds a full list before the next one starts."""
    lines = path.read_text(encoding="utf-8").splitlines()  # whole file in memory
    rows = list(csv.DictReader(lines))
    records: list[OperationRecord] = []
    for row in rows:
        try:
            records.append(to_record(row))
        except InvalidRecordError:
            continue
    normalized = list(normalize_clients(records))
    return list(apply_operations(normalized, balances))


def process_eager(path: Path) -> StreamTotals:
    balances: dict[str, Decimal] = {}
    return aggregate(eager_applied(path, balances), balances)


def process_lazy(path: Path) -> StreamTotals:
    """Lazy version: records flow through the generator pipeline one by one."""
    balances: dict[str, Decimal] = {}
    return aggregate(build_pipeline(path, balances=balances), balances)


def first_eager(path: Path) -> AppliedOperation:
    return eager_applied(path, {})[0]


def first_lazy(path: Path) -> AppliedOperation:
    return next(build_pipeline(path))


# ---------- measurements ----------


def measure_time(func: Callable[[Path], R], path: Path) -> tuple[R, float]:
    start = perf_counter()
    result = func(path)
    return result, perf_counter() - start


def measure_peak_memory(func: Callable[[Path], R], path: Path) -> tuple[R, int]:
    """Peak traced memory in bytes; the function must consume the whole pipeline."""
    tracemalloc.start()
    try:
        result = func(path)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return result, peak


class ExperimentRow(NamedTuple):
    records: int
    eager_time: float
    lazy_time: float
    eager_peak: int
    lazy_peak: int
    eager_first: float
    lazy_first: float
    same_result: bool


def run_size(path: Path, records: int) -> ExperimentRow:
    eager_result, eager_time = measure_time(process_eager, path)
    lazy_result, lazy_time = measure_time(process_lazy, path)
    _, eager_peak = measure_peak_memory(process_eager, path)
    _, lazy_peak = measure_peak_memory(process_lazy, path)
    _, eager_first = measure_time(first_eager, path)
    _, lazy_first = measure_time(first_lazy, path)
    return ExperimentRow(
        records,
        eager_time,
        lazy_time,
        eager_peak,
        lazy_peak,
        eager_first,
        lazy_first,
        eager_result == lazy_result,
    )


def run_experiment(
    data_dir: Path, sizes: tuple[int, ...] = SIZES
) -> list[ExperimentRow]:
    rows = []
    for size in sizes:
        path = data_dir / f"operations_{size}.csv"
        if not path.exists():
            generate_operations_file(path, size)
        rows.append(run_size(path, size))
    return rows


class EarlyTermination(NamedTuple):
    records: int
    found_at: int
    eager_time: float
    lazy_time: float


def early_termination(
    data_dir: Path, size: int = EARLY_TERMINATION_SIZE
) -> EarlyTermination:
    """Find the first withdrawal of at least 19 990.00 UAH: lazy stops early."""
    path = data_dir / f"operations_{size}.csv"
    if not path.exists():
        generate_operations_file(path, size)

    def is_target(op: AppliedOperation) -> bool:
        return op.operation == "withdraw" and op.amount >= Decimal(19990)

    def eager(p: Path) -> AppliedOperation | None:
        matches = [op for op in eager_applied(p, {}) if is_target(op)]
        return matches[0] if matches else None

    def lazy(p: Path) -> AppliedOperation | None:
        return find_first(build_pipeline(p), is_target)

    eager_found, eager_time = measure_time(eager, path)
    lazy_found, lazy_time = measure_time(lazy, path)
    assert eager_found == lazy_found
    position = 0
    for position, op in enumerate(build_pipeline(path), start=1):
        if op == lazy_found:
            break
    return EarlyTermination(size, position, eager_time, lazy_time)


# ---------- formatting ----------


def format_experiment(rows: list[ExperimentRow]) -> str:
    header = (
        f"{'Records':>9} | {'eager, s':>8} | {'lazy, s':>8} | {'eager peak, MB':>14} | "
        f"{'lazy peak, MB':>13} | {'eager 1st, ms':>13} | {'lazy 1st, ms':>12} | same"
    )
    lines = [header, "-" * len(header)]
    for r in rows:
        lines.append(
            f"{r.records:>9,} | {r.eager_time:>8.2f} | {r.lazy_time:>8.2f} | "
            f"{r.eager_peak / 2**20:>14.2f} | {r.lazy_peak / 2**20:>13.3f} | "
            f"{r.eager_first * 1e3:>13.1f} | {r.lazy_first * 1e3:>12.3f} | "
            f"{'yes' if r.same_result else 'NO'}"
        )
    return "\n".join(lines)


def format_early_termination(result: EarlyTermination) -> str:
    return (
        f"Early termination on {result.records:,} records: target found at "
        f"operation #{result.found_at:,}\n"
        f"  eager (build full list, then take [0]): {result.eager_time:.3f} s\n"
        f"  lazy  (find_first, stops at the match): {result.lazy_time:.4f} s"
    )
