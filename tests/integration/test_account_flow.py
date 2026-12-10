"""Account operation flow: CSV import (lab 5) -> bank domain (lab 4) -> async
withdrawal through a fake gateway -> balances."""

import asyncio
import logging
from datetime import UTC, datetime
from pathlib import Path

import pytest

from bank_domain.gateway import AsyncWithdrawalService, GatewayError
from bank_domain.notifiers import FixedClock, InMemoryNotifier
from bank_domain.repositories import InMemoryRepository
from bank_domain.services import BankService
from bank_domain.value_objects import Money
from reliable_importer.ledger import apply_to_bank
from reliable_importer.services import ImportStatistics, import_records
from tests.support import FileFactory

pytestmark = pytest.mark.integration


class FakeGateway:
    """Fake (not a Mock): a small working implementation with its own state."""

    def __init__(self, daily_limit: Money) -> None:
        self.daily_limit = daily_limit
        self.authorised: dict[str, Money] = {}
        self._counter = 0

    async def authorize(self, account_number: str, amount: Money) -> str:
        await asyncio.sleep(0)  # a real network call would suspend here
        spent = self.authorised.get(account_number, Money.zero())
        if spent + amount > self.daily_limit:
            raise GatewayError("daily limit exceeded")
        self.authorised[account_number] = spent + amount
        self._counter += 1
        return f"AUTH-{self._counter:04d}"


@pytest.fixture
def real_bank() -> tuple[BankService, InMemoryNotifier]:
    notifier = InMemoryNotifier()
    bank = BankService(
        InMemoryRepository(),
        InMemoryRepository(),
        notifier,
        FixedClock(datetime(2026, 12, 1, tzinfo=UTC)),
    )
    return bank, notifier


@pytest.fixture
def imported_bank(
    write_csv: FileFactory, real_bank: tuple[BankService, InMemoryNotifier]
) -> BankService:
    path: Path = write_csv(
        "UA00000001,Olena Kovalenko,12500.00,deposit,1500.00",
        "UA00000002,Taras Melnyk,850.50,withdraw,300.00",
        # valid as a row, but too much for the account after the previous one
        "UA00000002,Taras Melnyk,850.50,withdraw,600.00",
        "UA0000003,Iryna Bondar,100.00,deposit,10.00",  # invalid row
        "UA00000004,Taras Melnyk,2000.00,deposit,0.50",
    )
    bank, _ = real_bank
    records = import_records(path, skip_invalid=True, statistics=ImportStatistics())
    report = apply_to_bank(records, bank)
    assert (report.opened, report.applied, report.rejected) == (3, 3, ["UA00000002"])
    return bank


def test_imported_operations_change_balances(imported_bank: BankService) -> None:
    assert imported_bank.balance("UA00000001") == Money.of("14000.00")
    assert imported_bank.balance("UA00000002") == Money.of("550.50")
    assert imported_bank.balance("UA00000004") == Money.of("2000.50")
    assert imported_bank.total_funds() == Money.of("16551.00")


def test_same_client_gets_one_customer_with_two_accounts(
    imported_bank: BankService,
) -> None:
    taras = imported_bank.get_account("UA00000002").owner

    assert {a.number.value for a in imported_bank.accounts_of(taras.id)} == {
        "UA00000002",
        "UA00000004",
    }


def test_async_withdrawals_with_fake_gateway(
    imported_bank: BankService, real_bank: tuple[BankService, InMemoryNotifier]
) -> None:
    _, notifier = real_bank
    gateway = FakeGateway(daily_limit=Money.of("1000"))
    service = AsyncWithdrawalService(imported_bank, gateway)

    results = asyncio.run(
        service.withdraw_many(
            [
                ("UA00000001", Money.of("700")),
                ("UA00000001", Money.of("400")),  # over the daily limit
                ("UA00000004", Money.of("2000.50")),  # over the limit as well
            ]
        )
    )

    assert [type(r).__name__ for r in results] == [
        "WithdrawalReceipt",
        "PaymentDeclinedError",
        "PaymentDeclinedError",
    ]
    assert imported_bank.balance("UA00000001") == Money.of("13300.00")
    assert gateway.authorised == {"UA00000001": Money.of("700")}
    assert ("Olena Kovalenko", "-700.00 UAH from UA00000001") in notifier.sent


def test_rejected_domain_operation_is_logged_without_account_number(
    write_csv: FileFactory,
    real_bank: tuple[BankService, InMemoryNotifier],
    caplog: pytest.LogCaptureFixture,
) -> None:
    path = write_csv("UA00000009,Roman Oliinyk,100.00,withdraw,100.00")
    bank, _ = real_bank
    bank_records = list(
        import_records(path, skip_invalid=True, statistics=ImportStatistics())
    )
    # the row itself is valid; spend the money first so that the domain refuses it
    apply_to_bank(bank_records, bank)

    with caplog.at_level(logging.WARNING):
        report = apply_to_bank(bank_records, bank)

    assert report.rejected == ["UA00000009"]
    assert "UA****0009" in caplog.text
    assert "UA00000009" not in caplog.text
