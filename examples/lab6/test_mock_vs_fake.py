"""Experiment 4 of lab 6: the same behaviour tested with a Mock and with a fake."""

from datetime import UTC, datetime
from unittest.mock import Mock, create_autospec

from bank_domain.models import Account, Customer
from bank_domain.notifiers import FixedClock, InMemoryNotifier
from bank_domain.repositories import InMemoryRepository, Repository
from bank_domain.services import BankService
from bank_domain.value_objects import Money

CLOCK = FixedClock(datetime(2026, 12, 1, tzinfo=UTC))


def test_open_account_with_mock_repository() -> None:
    accounts = create_autospec(Repository, instance=True)
    customers = create_autospec(Repository, instance=True)
    customers.get.return_value = Customer(1, "Olena Kovalenko")
    bank = BankService(accounts, customers, Mock(), CLOCK)

    bank.open_account("current", "UA00000001", 1, Money.of("100"))

    customers.get.assert_called_once_with(1)
    accounts.add.assert_called_once()
    (account,), _ = accounts.add.call_args
    assert account.balance == Money.of("100")


def test_open_account_with_fake_repository() -> None:
    accounts: InMemoryRepository[str, Account] = InMemoryRepository()
    customers: InMemoryRepository[int, Customer] = InMemoryRepository()
    customers.add(Customer(1, "Olena Kovalenko"))
    bank = BankService(accounts, customers, InMemoryNotifier(), CLOCK)

    bank.open_account("current", "UA00000001", 1, Money.of("100"))

    assert bank.balance("UA00000001") == Money.of("100")
    assert "UA00000001" in accounts
