"""Structural interfaces (Protocol): what the domain needs from the outside world.

Several small protocols instead of one big interface (Interface Segregation):
a class that only sends messages does not have to know about time or storage.
"""

from collections.abc import Hashable
from datetime import datetime
from typing import Protocol, TypeVar, runtime_checkable

from bank_domain.models import Customer


@runtime_checkable
class Notifier(Protocol):
    """Anything with a `notify` method can be used; no inheritance needed."""

    def notify(self, customer: Customer, message: str) -> None: ...


class Clock(Protocol):
    """Source of the current time (replaced by a fixed clock in tests)."""

    def now(self) -> datetime: ...


K_co = TypeVar("K_co", bound=Hashable, covariant=True)


class Identifiable(Protocol[K_co]):
    """An entity with a hashable key; the bound of the repository TypeVar."""

    @property
    def key(self) -> K_co: ...
