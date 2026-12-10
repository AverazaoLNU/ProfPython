"""Conversion of raw rows into validated BankRecord objects."""

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import cast

from bank_manager.config import MAX_OPERATION_AMOUNT, MIN_BALANCE
from bank_manager.models import is_valid_account_number
from reliable_importer.config import ProcessingConfig
from reliable_importer.exceptions import RecordValidationError
from reliable_importer.models import BankRecord, Operation

MAX_CLIENT_LENGTH = 100
# Any money value is checked against this before quantize(): Decimal("1e400")
# would otherwise make quantize() fail (the bug fixed in laboratory work 1).
MAX_MONEY_VALUE = Decimal("1e15")
CENT = Decimal("0.01")


@dataclass(frozen=True, slots=True)
class ValidationPolicy:
    """Business rules that come from the configuration."""

    allowed_operations: frozenset[Operation] = frozenset(Operation)
    max_amount: Decimal = MAX_OPERATION_AMOUNT
    min_balance: Decimal = MIN_BALANCE
    currency: str = "UAH"

    @classmethod
    def from_config(cls, processing: ProcessingConfig) -> "ValidationPolicy":
        return cls(
            allowed_operations=processing.allowed_operations,
            max_amount=processing.max_amount,
            min_balance=processing.min_balance,
            currency=processing.currency,
        )


def _text(row: Mapping[str, object], field: str) -> str:
    value = row.get(field)
    return "" if value is None else str(value).strip()


def parse_money(value: str, *, field: str, line_number: int) -> Decimal:
    """Parse an amount with at most two decimal places (exception chaining)."""
    if not value:
        raise RecordValidationError(
            "value is empty", line_number=line_number, field=field
        )
    try:
        amount = Decimal(value)
    except InvalidOperation as error:
        raise RecordValidationError(
            f"'{value}' is not a number", line_number=line_number, field=field
        ) from error
    if not amount.is_finite():
        raise RecordValidationError(
            f"'{value}' is not a finite number", line_number=line_number, field=field
        )
    exponent = amount.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -2:
        raise RecordValidationError(
            "more than two decimal places", line_number=line_number, field=field
        )
    if abs(amount) >= MAX_MONEY_VALUE:
        raise RecordValidationError(
            "value is too large", line_number=line_number, field=field
        )
    return amount.quantize(CENT)


def parse_record(
    row: Mapping[str, object],
    *,
    line_number: int,
    policy: ValidationPolicy | None = None,
) -> BankRecord:
    """Validate one row; raise RecordValidationError at the first broken rule."""
    policy = policy or ValidationPolicy()

    # csv.DictReader stores values of surplus columns under the key None
    if cast(Mapping[object, object], row).get(None) is not None:
        raise RecordValidationError("row has extra values", line_number=line_number)

    account_number = _text(row, "account_number").upper()
    if not is_valid_account_number(account_number):
        raise RecordValidationError(
            "account number must be UA + 8 digits",
            line_number=line_number,
            field="account_number",
        )

    client = " ".join(_text(row, "client").split())
    if not client:
        raise RecordValidationError(
            "client is empty", line_number=line_number, field="client"
        )
    if len(client) > MAX_CLIENT_LENGTH or not any(ch.isalpha() for ch in client):
        raise RecordValidationError(
            "client name is not valid", line_number=line_number, field="client"
        )

    balance = parse_money(
        _text(row, "balance"), field="balance", line_number=line_number
    )
    if balance < policy.min_balance:
        raise RecordValidationError(
            f"balance must be >= {policy.min_balance}",
            line_number=line_number,
            field="balance",
        )

    raw_operation = _text(row, "operation").lower()
    try:
        operation = Operation(raw_operation)
    except ValueError as error:
        raise RecordValidationError(
            f"unknown operation '{raw_operation}'",
            line_number=line_number,
            field="operation",
        ) from error
    if operation not in policy.allowed_operations:
        raise RecordValidationError(
            f"operation '{operation}' is not allowed by configuration",
            line_number=line_number,
            field="operation",
        )

    amount = parse_money(_text(row, "amount"), field="amount", line_number=line_number)
    if amount <= 0:
        raise RecordValidationError(
            "amount must be > 0", line_number=line_number, field="amount"
        )
    if amount > policy.max_amount:
        raise RecordValidationError(
            f"amount exceeds limit {policy.max_amount}",
            line_number=line_number,
            field="amount",
        )

    record = BankRecord(
        account_number, client, balance, operation, amount, policy.currency
    )
    if record.new_balance < policy.min_balance:
        raise RecordValidationError(
            "withdrawal would make the balance negative",
            line_number=line_number,
            field="amount",
        )
    return record
