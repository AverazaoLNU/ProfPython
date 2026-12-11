"""transfer_money(): commit of the whole operation or rollback of all of it."""

from decimal import Decimal
from pathlib import Path

import pytest

from bank_db import dbapi
from bank_db.exceptions import InsufficientFundsError, InvalidDataError, NotFoundError
from bank_db.models import TransactionKind
from bank_db.services import BankDbService
from tests.database.conftest import Seed

pytestmark = pytest.mark.integration


def balances(service: BankDbService) -> list[Decimal]:
    return [service.balance(n) for n in ("UA00000001", "UA00000002", "UA00000003")]


def test_successful_transfer(service: BankDbService, seeded: Seed) -> None:
    service.transfer_money("UA00000001", "UA00000003", "400.00")

    assert balances(service) == [
        Decimal("600.00"),
        Decimal("500.00"),
        Decimal("400.00"),
    ]
    out = service.history("UA00000001", limit=1)[0]
    into = service.history("UA00000003", limit=1)[0]
    assert (out.kind, out.counterparty, out.balance_after) == (
        "transfer_out",
        "UA00000003",
        Decimal("600.00"),
    )
    assert (into.kind, into.counterparty, into.amount) == (
        "transfer_in",
        "UA00000001",
        Decimal("400.00"),
    )
    assert service.total_funds() == Decimal("1500.00")


def test_failure_in_the_middle_rolls_everything_back(
    service: BankDbService, seeded: Seed, db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Failure injection after the debit and the first history row."""
    rows_before = dbapi.table_counts(db_path)
    original = BankDbService._record

    def failing_record(  # type: ignore[no-untyped-def]
        uow, account, kind, amount, counterparty=None
    ):
        if kind is TransactionKind.TRANSFER_IN:
            raise RuntimeError("disk I/O error while crediting")
        return original(uow, account, kind, amount, counterparty)

    monkeypatch.setattr(BankDbService, "_record", staticmethod(failing_record))

    with pytest.raises(RuntimeError, match="crediting"):
        service.transfer_money("UA00000001", "UA00000003", "400.00")

    assert balances(service) == [Decimal("1000.00"), Decimal("500.00"), Decimal("0.00")]
    assert dbapi.table_counts(db_path) == rows_before  # no transfer_out row either


def test_transfer_more_than_balance_changes_nothing(
    service: BankDbService, seeded: Seed, db_path: Path
) -> None:
    rows_before = dbapi.table_counts(db_path)

    with pytest.raises(InsufficientFundsError):
        service.transfer_money("UA00000002", "UA00000001", "500.01")

    assert balances(service) == [Decimal("1000.00"), Decimal("500.00"), Decimal("0.00")]
    assert dbapi.table_counts(db_path) == rows_before


@pytest.mark.parametrize(
    ("source", "target", "error"),
    [
        ("UA00000001", "UA00000099", NotFoundError),
        ("UA00000099", "UA00000001", NotFoundError),
        ("UA00000001", "ua00000001", InvalidDataError),
    ],
    ids=["missing-target", "missing-source", "same-account"],
)
def test_invalid_transfer(
    service: BankDbService,
    seeded: Seed,
    source: str,
    target: str,
    error: type[Exception],
) -> None:
    with pytest.raises(error):
        service.transfer_money(source, target, "1.00")

    assert balances(service) == [Decimal("1000.00"), Decimal("500.00"), Decimal("0.00")]
