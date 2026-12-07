"""Domain entities: Customer, Transaction, Account and its subclasses."""

from abc import ABC, abstractmethod
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from functools import total_ordering
from typing import overload

from bank_domain.exceptions import (
    InsufficientFundsError,
    InvalidValueError,
    WithdrawalLimitError,
)
from bank_domain.policies import InterestPolicy, NoInterest
from bank_domain.value_objects import AccountNumber, Money


@dataclass(slots=True)
class Customer:
    """A bank client. Mutable entity identified by `id`."""

    id: int
    name: str
    email: str = ""

    def __post_init__(self) -> None:
        self.name = " ".join(self.name.split())
        if self.id <= 0 or not self.name:
            raise InvalidValueError("Customer needs a positive id and a name.")

    @property
    def key(self) -> int:
        return self.id


class TransactionKind(StrEnum):
    DEPOSIT = "deposit"
    WITHDRAWAL = "withdrawal"
    FEE = "fee"
    INTEREST = "interest"


@dataclass(frozen=True, slots=True)
class Transaction:
    """Immutable record of one change of an account balance."""

    account: AccountNumber
    kind: TransactionKind
    amount: Money
    balance_after: Money
    at: datetime

    def __str__(self) -> str:
        outgoing = self.kind in (TransactionKind.WITHDRAWAL, TransactionKind.FEE)
        sign = "-" if outgoing else "+"
        return (
            f"{self.at:%Y-%m-%d %H:%M} {self.kind:<10} {sign}{self.amount}"
            f"  -> {self.balance_after}"
        )


@dataclass
class TransactionLog:
    """Custom collection of transactions (composition inside Account).

    default_factory=list gives every log its own list; a mutable default
    `= []` would be shared by all instances.
    """

    _items: list[Transaction] = field(default_factory=list)

    def append(self, transaction: Transaction) -> None:
        self._items.append(transaction)

    def __len__(self) -> int:
        return len(self._items)

    def __iter__(self) -> Iterator[Transaction]:
        return iter(self._items)

    @overload
    def __getitem__(self, index: int) -> Transaction: ...

    @overload
    def __getitem__(self, index: slice) -> list[Transaction]: ...

    def __getitem__(self, index: int | slice) -> Transaction | list[Transaction]:
        return self._items[index]

    def __contains__(self, kind: object) -> bool:
        """`TransactionKind.FEE in log` - is there at least one fee?"""
        return any(transaction.kind == kind for transaction in self._items)

    def of_kind(self, kind: TransactionKind) -> list[Transaction]:
        return [transaction for transaction in self._items if transaction.kind == kind]


@total_ordering
class Account(ABC):
    """Abstract bank account.

    Encapsulation: the balance lives in `_balance` and can be changed only by
    deposit/withdraw, which keep the invariant "balance is never negative".
    Subclasses define the withdrawal rules (template method `withdraw`).
    """

    kind: str = "account"  # class attribute, shared by all instances of a class

    def __init__(self, number: AccountNumber, owner: Customer, opening: Money) -> None:
        if opening.is_negative:
            raise InvalidValueError("Opening balance must not be negative.")
        self._number = number
        self._owner = owner  # composition: an account has an owner
        self._balance = opening
        self._log = TransactionLog()  # composition: an account has a log

    # ----- read-only properties -----
    @property
    def number(self) -> AccountNumber:
        return self._number

    @property
    def key(self) -> str:
        return self._number.value

    @property
    def owner(self) -> Customer:
        return self._owner

    @property
    def balance(self) -> Money:
        """Read-only: there is no setter, so `account.balance = ...` fails."""
        return self._balance

    @property
    def transactions(self) -> TransactionLog:
        return self._log

    # ----- behaviour -----
    def deposit(self, amount: Money, at: datetime) -> Transaction:
        self._require_positive(amount)
        return self._record(TransactionKind.DEPOSIT, amount, self._balance + amount, at)

    def withdraw(self, amount: Money, at: datetime) -> list[Transaction]:
        """Template method: common checks here, specific rules in subclasses."""
        self._require_positive(amount)
        self._check_withdrawal(amount)
        fee = self.withdrawal_fee(amount)
        total = amount + fee
        if total > self._balance:
            raise InsufficientFundsError(
                f"{self.number}: balance {self._balance}, requested {total}."
            )
        records = [
            self._record(TransactionKind.WITHDRAWAL, amount, self._balance - amount, at)
        ]
        if fee:
            records.append(
                self._record(TransactionKind.FEE, fee, self._balance - fee, at)
            )
        return records

    def can_withdraw(self, amount: Money) -> bool:
        try:
            self._check_withdrawal(amount)
        except (InsufficientFundsError, WithdrawalLimitError):
            return False
        return amount + self.withdrawal_fee(amount) <= self._balance

    @abstractmethod
    def withdrawal_fee(self, amount: Money) -> Money:
        """Fee charged for a withdrawal of `amount`."""

    @abstractmethod
    def _check_withdrawal(self, amount: Money) -> None:
        """Raise a DomainError if this kind of account forbids the withdrawal."""

    # ----- helpers -----
    def _record(
        self, kind: TransactionKind, amount: Money, new_balance: Money, at: datetime
    ) -> Transaction:
        if new_balance.is_negative:  # last line of defence of the invariant
            raise InsufficientFundsError(f"{self.number}: balance would be negative.")
        self._balance = new_balance
        transaction = Transaction(self._number, kind, amount, new_balance, at)
        self._log.append(transaction)
        return transaction

    @staticmethod
    def _require_positive(amount: Money) -> None:
        if amount.amount <= 0:
            raise InvalidValueError("Amount must be greater than zero.")

    # ----- dunder methods -----
    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}(number={self._number.value!r}, "
            f"owner={self._owner.name!r}, balance={self._balance.amount})"
        )

    def __str__(self) -> str:
        return f"{self._number}  {self.kind:<8} {self._owner.name:<20} {self._balance}"

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Account) and self._number == other._number

    def __hash__(self) -> int:
        return hash(self._number)

    def __lt__(self, other: "Account") -> bool:
        """Accounts are ordered by balance: sorted(accounts), max(accounts)."""
        return self._balance < other._balance

    def __len__(self) -> int:
        return len(self._log)

    def __iter__(self) -> Iterator[Transaction]:
        return iter(self._log)


class CurrentAccount(Account):
    """Current account: unlimited withdrawals, a fixed fee for each one."""

    kind = "current"

    def __init__(
        self,
        number: AccountNumber,
        owner: Customer,
        opening: Money,
        fee: Money | None = None,
    ) -> None:
        super().__init__(number, owner, opening)
        self._fee = fee if fee is not None else Money.zero(opening.currency)

    def withdrawal_fee(self, amount: Money) -> Money:
        return self._fee

    def _check_withdrawal(self, amount: Money) -> None:
        return None  # no extra limits


class SavingsAccount(Account):
    """Savings account: interest strategy and a limited number of withdrawals."""

    kind = "savings"

    def __init__(
        self,
        number: AccountNumber,
        owner: Customer,
        opening: Money,
        policy: InterestPolicy | None = None,
        max_withdrawals: int = 3,
    ) -> None:
        super().__init__(number, owner, opening)
        self._policy = policy or NoInterest()  # composition + strategy
        self.max_withdrawals = max_withdrawals
        self._withdrawals_in_period = 0

    @property
    def policy(self) -> InterestPolicy:
        return self._policy

    def withdrawal_fee(self, amount: Money) -> Money:
        return Money.zero(amount.currency)

    def _check_withdrawal(self, amount: Money) -> None:
        if self._withdrawals_in_period >= self.max_withdrawals:
            raise WithdrawalLimitError(
                f"{self.number}: only {self.max_withdrawals} withdrawals per period."
            )

    def withdraw(self, amount: Money, at: datetime) -> list[Transaction]:
        records = super().withdraw(amount, at)
        self._withdrawals_in_period += 1
        return records

    def add_interest(self, at: datetime) -> Transaction | None:
        interest = self._policy.interest_for(self.balance)
        if not interest:
            return None
        return self._record(
            TransactionKind.INTEREST, interest, self.balance + interest, at
        )

    def start_new_period(self) -> None:
        self._withdrawals_in_period = 0
