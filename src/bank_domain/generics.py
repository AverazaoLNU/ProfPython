"""Generic helpers: a generic Result class and a constrained TypeVar."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Generic, TypeVar

T = TypeVar("T")
# constrained TypeVar: exactly int or Decimal, and the result has the same type
Numeric = TypeVar("Numeric", int, Decimal)


@dataclass(frozen=True, slots=True)
class Result(Generic[T]):
    """Either a value or an error message, without raising exceptions."""

    value: T | None = None
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None

    def unwrap(self) -> T:
        if self.error is not None or self.value is None:
            raise ValueError(self.error or "empty result")
        return self.value


def percent_of(value: Numeric, percent: Numeric) -> Numeric:
    """percent_of(200, 5) -> 10 (int); for Decimal arguments the result is Decimal."""
    return value * percent // 100 if isinstance(value, int) else value * percent / 100
