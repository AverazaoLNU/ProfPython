"""Records passed between pipeline stages."""

from decimal import Decimal
from typing import Literal, NamedTuple

Operation = Literal["deposit", "withdraw"]
OPERATIONS: tuple[Operation, ...] = ("deposit", "withdraw")
CSV_FIELDS: tuple[str, ...] = (
    "account_number",
    "client",
    "balance",
    "operation",
    "amount",
)


class OperationRecord(NamedTuple):
    """A validated input row: one operation on an account.

    `balance` is the opening balance of the account as stored in the file.
    """

    account_number: str
    client: str
    balance: Decimal
    operation: Operation
    amount: Decimal


class AppliedOperation(NamedTuple):
    """Result of applying one operation to the current balance of an account."""

    account_number: str
    client: str
    operation: Operation
    amount: Decimal
    balance_before: Decimal
    balance_after: Decimal
    accepted: bool

    @property
    def delta(self) -> Decimal:
        """Change of the balance caused by this operation (0 if rejected)."""
        return self.balance_after - self.balance_before


class BatchSummary(NamedTuple):
    """Aggregated result of one batch of applied operations."""

    number: int
    size: int
    deposited: Decimal
    withdrawn: Decimal
    rejected: int
