"""Manual dependency injection container: the only place that knows concrete classes."""

from dataclasses import dataclass, field

from bank_domain.models import Account, Customer
from bank_domain.notifiers import ConsoleNotifier, SystemClock
from bank_domain.protocols import Clock, Notifier
from bank_domain.repositories import InMemoryRepository, Repository
from bank_domain.services import BankService


@dataclass
class Container:
    """Holds the configured dependencies; defaults can be overridden in tests."""

    notifier: Notifier = field(default_factory=ConsoleNotifier)
    clock: Clock = field(default_factory=SystemClock)
    accounts: Repository[str, Account] = field(
        default_factory=InMemoryRepository[str, Account]
    )
    customers: Repository[int, Customer] = field(
        default_factory=InMemoryRepository[int, Customer]
    )

    def bank_service(self) -> BankService:
        return BankService(self.accounts, self.customers, self.notifier, self.clock)
