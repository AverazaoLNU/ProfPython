"""Domain records produced by the importer and helpers for safe logging."""

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

INPUT_FIELDS: tuple[str, ...] = (
    "account_number",
    "client",
    "balance",
    "operation",
    "amount",
)


class Operation(StrEnum):
    DEPOSIT = "deposit"
    WITHDRAW = "withdraw"


@dataclass(frozen=True, slots=True)
class BankRecord:
    """One validated row: an account and an operation applied to it."""

    account_number: str
    client: str
    balance: Decimal
    operation: Operation
    amount: Decimal
    currency: str = "UAH"

    @property
    def new_balance(self) -> Decimal:
        if self.operation is Operation.DEPOSIT:
            return self.balance + self.amount
        return self.balance - self.amount

    def to_dict(self) -> dict[str, object]:
        """Serializable form; Decimal values are kept and handled by the encoder."""
        return {
            "account_number": self.account_number,
            "client": self.client,
            "balance": self.balance,
            "operation": self.operation.value,
            "amount": self.amount,
            "new_balance": self.new_balance,
            "currency": self.currency,
        }


def mask_account(number: str) -> str:
    """UA00001234 -> UA****1234. Account numbers never reach the log in full."""
    if len(number) <= 6:
        return "*" * len(number)
    return number[:2] + "*" * (len(number) - 6) + number[-4:]


def mask_client(name: str) -> str:
    """'Ivan Petrenko' -> 'I. P.' (initials only)."""
    parts = [part for part in name.split() if part]
    return " ".join(f"{part[0]}." for part in parts) if parts else "?"
