"""Validation, filtering and search stages."""

from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from decimal import Decimal, InvalidOperation
from itertools import islice
from typing import TypeVar

from bank_manager.config import MAX_OPERATION_AMOUNT, MIN_BALANCE
from bank_manager.models import is_valid_account_number
from stream_processor.models import OPERATIONS, OperationRecord

T = TypeVar("T")
CENT = Decimal("0.01")


class InvalidRecordError(ValueError):
    """A row that cannot be turned into an OperationRecord."""


def _money(text: str, field: str) -> Decimal:
    try:
        value = Decimal(text.strip())
    except (InvalidOperation, AttributeError) as error:
        raise InvalidRecordError(f"{field} is not a number") from error
    if not value.is_finite() or value != value.quantize(CENT):
        raise InvalidRecordError(f"{field} must have at most two decimal places")
    return value


def to_record(row: dict[str, str]) -> OperationRecord:
    """Validate one CSV row (same rules as in laboratory work 1)."""
    number = (row.get("account_number") or "").strip().upper()
    if not is_valid_account_number(number):
        raise InvalidRecordError("invalid account number")
    client = " ".join((row.get("client") or "").split())
    if not client:
        raise InvalidRecordError("empty client")
    balance = _money(row.get("balance") or "", "balance")
    if balance < MIN_BALANCE:
        raise InvalidRecordError("negative balance")
    operation = (row.get("operation") or "").strip().lower()
    if operation not in OPERATIONS:
        raise InvalidRecordError("unknown operation")
    amount = _money(row.get("amount") or "", "amount")
    if not Decimal(0) < amount <= MAX_OPERATION_AMOUNT:
        raise InvalidRecordError("amount out of range")
    return OperationRecord(number, client, balance, operation, amount)


def validate_rows(
    rows: Iterable[dict[str, str]], invalid: Counter[str] | None = None
) -> Iterator[OperationRecord]:
    """Streaming validation: bad rows are skipped and counted by reason."""
    for row in rows:
        try:
            yield to_record(row)
        except InvalidRecordError as error:
            if invalid is not None:
                invalid[str(error)] += 1


def filter_records(records: Iterable[T], predicate: Callable[[T], bool]) -> Iterator[T]:
    """Universal lazy filter (same as the built-in filter, written with yield)."""
    for record in records:
        if predicate(record):
            yield record


def filter_by_client(
    records: Iterable[OperationRecord], client: str
) -> Iterator[OperationRecord]:
    """Operations of accounts whose client name contains `client`."""
    needle = client.strip().lower()
    return filter_records(records, lambda record: needle in record.client.lower())


def filter_by_min_balance(
    records: Iterable[OperationRecord], threshold: Decimal
) -> Iterator[OperationRecord]:
    """Operations of accounts whose opening balance is at least `threshold`."""
    return (record for record in records if record.balance >= threshold)


def find_first(records: Iterable[T], predicate: Callable[[T], bool]) -> T | None:
    """Lazy search with early termination: stops at the first match."""
    return next(filter_records(records, predicate), None)


def find_account(
    records: Iterable[OperationRecord], account_number: str
) -> OperationRecord | None:
    """First operation of the account with the given number."""
    wanted = account_number.strip().upper()
    return find_first(records, lambda record: record.account_number == wanted)


def unique_accounts(records: Iterable[OperationRecord]) -> Iterator[OperationRecord]:
    """Yield only the first operation of every account (state: set of numbers)."""
    seen: set[str] = set()
    for record in records:
        if record.account_number not in seen:
            seen.add(record.account_number)
            yield record


def first_accounts(
    records: Iterable[OperationRecord],
    predicate: Callable[[OperationRecord], bool],
    limit: int,
) -> list[OperationRecord]:
    """First N different accounts matching a condition; islice stops the stream."""
    return list(islice(filter_records(unique_accounts(records), predicate), limit))
