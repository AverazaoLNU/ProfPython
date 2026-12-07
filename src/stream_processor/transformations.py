"""Transformation stages: normalization and streaming application of operations."""

from collections.abc import Iterable, Iterator
from decimal import Decimal

from bank_manager.config import MIN_BALANCE
from stream_processor.models import AppliedOperation, OperationRecord


def normalize_clients(records: Iterable[OperationRecord]) -> Iterator[OperationRecord]:
    """Title-case client names: 'olena  KOVALENKO' -> 'Olena Kovalenko'."""
    for record in records:
        yield record._replace(client=record.client.title())


def apply_operations(
    records: Iterable[OperationRecord],
    balances: dict[str, Decimal] | None = None,
) -> Iterator[AppliedOperation]:
    """Apply deposits and withdrawals one by one.

    Only the current balance of every account is kept (a dict with one entry
    per account), not the stream of operations. The first time an account
    appears its opening balance is taken from the record. A withdrawal that
    would make the balance negative is rejected and the balance is unchanged.
    Pass your own `balances` dict to read the final balances after the stream.
    """
    state = {} if balances is None else balances
    for record in records:
        before = state.setdefault(record.account_number, record.balance)
        if record.operation == "deposit":
            after = before + record.amount
        else:
            after = before - record.amount
        accepted = after >= MIN_BALANCE
        if accepted:
            state[record.account_number] = after
        yield AppliedOperation(
            account_number=record.account_number,
            client=record.client,
            operation=record.operation,
            amount=record.amount,
            balance_before=before,
            balance_after=after if accepted else before,
            accepted=accepted,
        )
