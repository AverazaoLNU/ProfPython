"""Batch processing of the operation stream."""

from collections.abc import Callable, Iterable, Iterator
from decimal import Decimal
from itertools import count, islice
from typing import TypeVar

from stream_processor.models import AppliedOperation, BatchSummary

T = TypeVar("T")


def batched(items: Iterable[T], size: int) -> Iterator[list[T]]:
    """Fixed-size batches; only one batch is held in memory at a time."""
    if size < 1:
        raise ValueError("batch size must be positive")
    iterator = iter(items)
    while batch := list(islice(iterator, size)):
        yield batch


def batched_by_weight(
    items: Iterable[T], limit: Decimal, weight: Callable[[T], Decimal]
) -> Iterator[list[T]]:
    """Dynamic batching: close a batch when the total weight reaches `limit`."""
    batch: list[T] = []
    total = Decimal(0)
    for item in items:
        batch.append(item)
        total += weight(item)
        if total >= limit:
            yield batch
            batch, total = [], Decimal(0)
    if batch:
        yield batch


def summarize_batch(number: int, batch: list[AppliedOperation]) -> BatchSummary:
    deposited = sum(
        (op.amount for op in batch if op.accepted and op.operation == "deposit"),
        Decimal("0.00"),
    )
    withdrawn = sum(
        (op.amount for op in batch if op.accepted and op.operation == "withdraw"),
        Decimal("0.00"),
    )
    rejected = sum(1 for op in batch if not op.accepted)
    return BatchSummary(number, len(batch), deposited, withdrawn, rejected)


def batch_summaries(
    operations: Iterable[AppliedOperation], size: int
) -> Iterator[BatchSummary]:
    """Batch processing: one summary per batch; count() numbers the batches."""
    for number, batch in zip(count(1), batched(operations, size)):
        yield summarize_batch(number, batch)
