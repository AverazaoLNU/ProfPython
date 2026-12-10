"""Immutable value objects: Money and AccountNumber."""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from functools import total_ordering
from typing import Self

from bank_domain.exceptions import CurrencyMismatchError, InvalidValueError
from bank_manager.models import is_valid_account_number

CENT = Decimal("0.01")
DEFAULT_CURRENCY = "UAH"


@total_ordering
@dataclass(frozen=True, slots=True)
class Money:
    """Amount of money in one currency.

    frozen=True: a Money object never changes; every operation returns a new
    object, so it can be shared between accounts and transactions safely and
    used as a dict key. total_ordering builds <=, >, >= from __eq__ and __lt__.
    """

    amount: Decimal
    currency: str = DEFAULT_CURRENCY

    def __post_init__(self) -> None:
        # frozen dataclass: fields are set through object.__setattr__
        try:
            amount = Decimal(self.amount)
        except (InvalidOperation, TypeError, ValueError) as error:
            raise InvalidValueError(f"Invalid amount {self.amount!r}.") from error
        if not amount.is_finite():  # NaN or Infinity (found by lab 6 tests)
            raise InvalidValueError(f"Amount must be a finite number, got {amount}.")
        object.__setattr__(self, "amount", amount.quantize(CENT))
        object.__setattr__(self, "currency", self.currency.upper())
        if len(self.currency) != 3 or not self.currency.isalpha():
            raise InvalidValueError(f"Invalid currency code {self.currency!r}.")

    @classmethod
    def of(cls, amount: str | int | Decimal, currency: str = DEFAULT_CURRENCY) -> Self:
        try:
            value = Decimal(amount)
        except InvalidOperation as error:
            raise InvalidValueError(f"Invalid amount {amount!r}.") from error
        return cls(value, currency)

    @classmethod
    def zero(cls, currency: str = DEFAULT_CURRENCY) -> Self:
        return cls(Decimal(0), currency)

    def _check(self, other: "Money") -> None:
        if self.currency != other.currency:
            raise CurrencyMismatchError(f"{self.currency} vs {other.currency}")

    def __add__(self, other: "Money") -> "Money":
        self._check(other)
        return Money(self.amount + other.amount, self.currency)

    def __sub__(self, other: "Money") -> "Money":
        self._check(other)
        return Money(self.amount - other.amount, self.currency)

    def __mul__(self, factor: Decimal | int) -> "Money":
        return Money(self.amount * Decimal(factor), self.currency)

    def __lt__(self, other: "Money") -> bool:
        self._check(other)
        return self.amount < other.amount

    def __bool__(self) -> bool:
        return self.amount != 0

    @property
    def is_negative(self) -> bool:
        return self.amount < 0

    def __str__(self) -> str:
        return f"{self.amount:,.2f}".replace(",", " ") + f" {self.currency}"


@dataclass(frozen=True, slots=True)
class AccountNumber:
    """Account number in the format of laboratory work 1: UA + 8 digits."""

    value: str

    def __post_init__(self) -> None:
        normalized = self.value.strip().upper()
        if not is_valid_account_number(normalized):
            raise InvalidValueError(f"Invalid account number {self.value!r}.")
        object.__setattr__(self, "value", normalized)

    def __str__(self) -> str:
        return self.value
