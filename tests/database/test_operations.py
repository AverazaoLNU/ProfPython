"""Operations of laboratory work 1 on the database."""

from decimal import Decimal

import pytest
from sqlalchemy.orm import Session, sessionmaker

from bank_db.exceptions import InsufficientFundsError, InvalidDataError
from bank_db.repositories import AccountRepository, ClientRepository
from bank_db.services import BankDbService
from tests.database.conftest import Seed

pytestmark = pytest.mark.integration


def test_deposit_and_withdraw_change_balance_and_history(
    service: BankDbService, seeded: Seed
) -> None:
    assert service.deposit("UA00000001", "250.50") == Decimal("1250.50")
    assert service.withdraw("UA00000001", "50.50") == Decimal("1200.00")

    history = service.history("UA00000001")
    assert [(t.kind, str(t.amount), str(t.balance_after)) for t in history] == [
        ("withdraw", "50.50", "1200.00"),
        ("deposit", "250.50", "1250.50"),
        ("deposit", "1000.00", "1000.00"),  # opening balance
    ]
    assert len(service.history("UA00000001", limit=1)) == 1


def test_withdraw_whole_balance_is_allowed(
    service: BankDbService, seeded: Seed
) -> None:
    assert service.withdraw("UA00000002", "500.00") == Decimal("0.00")


def test_negative_balance_is_prohibited(service: BankDbService, seeded: Seed) -> None:
    with pytest.raises(InsufficientFundsError, match="requested 1000.01"):
        service.withdraw("UA00000001", "1000.01")

    assert service.balance("UA00000001") == Decimal("1000.00")
    assert len(service.history("UA00000001")) == 1  # no history row was added


@pytest.mark.parametrize(
    "amount",
    ["0", "-1", "abc", "0.001", "1000000.01", "NaN"],
    ids=["zero", "negative", "text", "3-decimals", "over-limit", "nan"],
)
def test_invalid_amount(service: BankDbService, seeded: Seed, amount: str) -> None:
    with pytest.raises(InvalidDataError):
        service.deposit("UA00000001", amount)


def test_balance_and_find_account(service: BankDbService, seeded: Seed) -> None:
    assert service.balance("UA00000002") == Decimal("500.00")
    assert service.find_account("UA00000009") is None


def test_total_funds(service: BankDbService, seeded: Seed) -> None:
    assert service.total_funds() == Decimal("1500.00")

    service.deposit("UA00000003", "0.01")

    assert service.total_funds() == Decimal("1500.01")


def test_total_funds_of_empty_database(service: BankDbService) -> None:
    assert service.total_funds() == Decimal("0.00")


def test_statistics_group_by_type(service: BankDbService, seeded: Seed) -> None:
    rows = {row.account_type: row for row in service.statistics()}

    assert rows["current"].accounts == 2
    assert rows["current"].total == Decimal("1000.00")
    assert rows["current"].average == Decimal("500.00")
    assert (rows["current"].minimum, rows["current"].maximum) == (
        Decimal("0.00"),
        Decimal("1000.00"),
    )
    assert rows["savings"].accounts == 1


def test_join_clients_with_totals(
    session_factory: sessionmaker[Session], seeded: Seed
) -> None:
    with session_factory() as session:
        rows = AccountRepository(session).clients_with_totals()

    assert rows == [
        ("Olena Kovalenko", 2, Decimal("1500.00")),
        ("Taras Melnyk", 1, Decimal("0.00")),
    ]


def test_pagination_sorting_and_filters(
    session_factory: sessionmaker[Session], seeded: Seed
) -> None:
    with session_factory() as session:
        accounts = AccountRepository(session)
        first = accounts.page(1, 2, order_by="balance_cents", descending=True)
        second = accounts.page(2, 2, order_by="balance_cents", descending=True)
        current_rich = accounts.filter(min_balance=Decimal(100), account_type="current")
        olena = accounts.filter(client_name="OLENA")
        found = ClientRepository(session).search("mel")

        assert [a.number for a in first.items] == ["UA00000001", "UA00000002"]
        assert [a.number for a in second.items] == ["UA00000003"]
        assert (first.total, first.pages) == (3, 2)
        assert [a.number for a in current_rich] == ["UA00000001"]
        assert [a.number for a in olena] == ["UA00000001", "UA00000002"]
        assert [c.name for c in found] == ["Taras Melnyk"]
        with pytest.raises(ValueError, match="cannot sort"):
            accounts.list(order_by="balance_cents; DROP TABLE accounts")
