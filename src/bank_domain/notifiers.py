"""Concrete notifiers and clocks. None of them inherits from the Protocols."""

from dataclasses import dataclass, field
from datetime import UTC, datetime

from bank_domain.models import Customer


class ConsoleNotifier:
    """Prints notifications to the console."""

    def notify(self, customer: Customer, message: str) -> None:
        print(f"  [notify {customer.name}] {message}")


@dataclass
class InMemoryNotifier:
    """Collects notifications in a list; used in tests instead of email/SMS."""

    sent: list[tuple[str, str]] = field(default_factory=list)

    def notify(self, customer: Customer, message: str) -> None:
        self.sent.append((customer.name, message))

    def __len__(self) -> int:
        return len(self.sent)


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


@dataclass
class FixedClock:
    """Always returns the same moment, so results are reproducible."""

    moment: datetime

    def now(self) -> datetime:
        return self.moment
