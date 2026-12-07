"""Aggregation stage (sink): one-pass statistics over the operation stream."""

from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from decimal import Decimal
from itertools import accumulate, groupby, pairwise, takewhile

from stream_processor.models import AppliedOperation


@dataclass
class StreamTotals:
    """Result of a single pass over the applied operations."""

    operations: int = 0
    accepted: int = 0
    rejected: int = 0
    deposited: Decimal = Decimal("0.00")
    withdrawn: Decimal = Decimal("0.00")
    by_operation: Counter[str] = field(default_factory=Counter)
    accounts: int = 0
    total_funds: Decimal = Decimal("0.00")


def total_funds(balances: dict[str, Decimal]) -> Decimal:
    """Total money on all accounts: generator expression over the final balances."""
    return sum((balance for balance in balances.values()), Decimal("0.00"))


def aggregate(
    operations: Iterable[AppliedOperation], balances: dict[str, Decimal]
) -> StreamTotals:
    """Consume the stream once; memory does not depend on the number of operations.

    `balances` must be the dict filled by apply_operations for the same stream.
    """
    totals = StreamTotals()
    for op in operations:
        totals.operations += 1
        totals.by_operation[op.operation] += 1
        if not op.accepted:
            totals.rejected += 1
            continue
        totals.accepted += 1
        if op.operation == "deposit":
            totals.deposited += op.amount
        else:
            totals.withdrawn += op.amount
    totals.accounts = len(balances)
    totals.total_funds = total_funds(balances)
    return totals


def running_net_change(operations: Iterable[AppliedOperation]) -> Iterator[Decimal]:
    """itertools.accumulate: net change of all balances after each operation."""
    return accumulate((op.delta for op in operations), initial=Decimal("0.00"))


def repeated_operations(operations: Iterable[AppliedOperation]) -> Iterator[str]:
    """itertools.pairwise: accounts operated on twice in a row."""
    for previous, current in pairwise(operations):
        if previous.account_number == current.account_number:
            yield current.account_number


def until_first_rejection(
    operations: Iterable[AppliedOperation],
) -> Iterator[AppliedOperation]:
    """itertools.takewhile: accepted operations before the first rejected one."""
    return takewhile(lambda op: op.accepted, operations)


def group_operations(
    batch: list[AppliedOperation], key: Callable[[AppliedOperation], str]
) -> dict[str, list[AppliedOperation]]:
    """itertools.groupby groups only neighbours, so the batch is sorted first."""
    ordered = sorted(batch, key=key)
    return {name: list(group) for name, group in groupby(ordered, key=key)}
