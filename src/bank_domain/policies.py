"""Strategy pattern: interchangeable interest policies for savings accounts."""

from abc import ABC, abstractmethod
from decimal import Decimal

from bank_domain.value_objects import Money


class InterestPolicy(ABC):
    """Abstract strategy: how much interest a balance earns for one period."""

    @abstractmethod
    def interest_for(self, balance: Money) -> Money:
        """Interest for one period (never negative)."""

    def __repr__(self) -> str:
        return f"{type(self).__name__}()"


class NoInterest(InterestPolicy):
    def interest_for(self, balance: Money) -> Money:
        return Money.zero(balance.currency)


class FixedRateInterest(InterestPolicy):
    """The same rate for any balance, e.g. 1% per month."""

    def __init__(self, rate: Decimal) -> None:
        if not Decimal(0) <= rate <= Decimal(1):
            raise ValueError("rate must be between 0 and 1")
        self.rate = rate

    def interest_for(self, balance: Money) -> Money:
        return balance * self.rate

    def __repr__(self) -> str:
        return f"FixedRateInterest(rate={self.rate})"


class TieredInterest(InterestPolicy):
    """A higher rate for balances above a threshold."""

    def __init__(self, threshold: Money, low_rate: Decimal, high_rate: Decimal) -> None:
        self.threshold = threshold
        self.low_rate = low_rate
        self.high_rate = high_rate

    def interest_for(self, balance: Money) -> Money:
        rate = self.high_rate if balance >= self.threshold else self.low_rate
        return balance * rate

    def __repr__(self) -> str:
        rates = f"{self.low_rate}/{self.high_rate}"
        return f"TieredInterest(threshold={self.threshold}, rates={rates})"
