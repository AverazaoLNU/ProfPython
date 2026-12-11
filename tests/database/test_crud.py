"""Create, Read, Update, Delete of clients and accounts."""

from collections.abc import Callable
from pathlib import Path

import pytest

from bank_db import dbapi
from bank_db.exceptions import DuplicateError, InvalidDataError, NotFoundError
from bank_db.services import BankDbService
from tests.database.conftest import Seed

pytestmark = pytest.mark.integration


def test_create_and_read_client(service: BankDbService) -> None:
    created = service.create_client("  Iryna   Bondar ", "iryna@example.com")

    loaded = service.get_client(created.id)

    assert created.id is not None
    assert (loaded.name, loaded.email) == ("Iryna Bondar", "iryna@example.com")
    assert loaded.created_at is not None  # server default of the column


def test_create_and_read_account(service: BankDbService, seeded: Seed) -> None:
    account = service.get_account("ua00000002")  # number is normalized

    assert account.client_id == seeded.olena
    assert account.account_type == "savings"
    assert str(account.balance) == "500.00"


def test_new_account_is_current_by_default(
    service: BankDbService, seeded: Seed
) -> None:
    assert service.get_account("UA00000001").account_type == "current"


def test_update_client(service: BankDbService, seeded: Seed) -> None:
    service.update_client(
        seeded.taras, name="Taras  Melnyk-Bondar", email="t@example.com"
    )

    client = service.get_client(seeded.taras)
    assert (client.name, client.email) == ("Taras Melnyk-Bondar", "t@example.com")


def test_update_account_type_and_check_constraint(
    service: BankDbService, seeded: Seed
) -> None:
    service.change_account_type("UA00000001", "savings")
    assert service.get_account("UA00000001").account_type == "savings"

    with pytest.raises(InvalidDataError, match="constraint"):
        service.change_account_type("UA00000001", "gold")
    assert service.get_account("UA00000001").account_type == "savings"


def test_delete_client_cascades_to_accounts_and_history(
    service: BankDbService, seeded: Seed, db_path: Path
) -> None:
    service.deposit("UA00000001", "10")
    before = dbapi.table_counts(db_path)

    service.delete_client(seeded.olena)

    assert service.find_account("UA00000001") is None
    assert service.find_account("UA00000002") is None
    after = dbapi.table_counts(db_path)
    assert after["clients"] == before["clients"] - 1
    assert after["accounts"] == before["accounts"] - 2
    assert after["transactions"] == 0  # 2 opening deposits + 1 deposit were Olena's


def test_close_account_requires_zero_balance(
    service: BankDbService, seeded: Seed
) -> None:
    with pytest.raises(InvalidDataError, match="still holds 1000.00"):
        service.close_account("UA00000001")

    service.close_account("UA00000003")
    assert service.find_account("UA00000003") is None


def test_duplicate_account_number(service: BankDbService, seeded: Seed) -> None:
    with pytest.raises(DuplicateError) as info:
        service.open_account(seeded.taras, "UA00000001")

    assert type(info.value.__cause__).__name__ == "IntegrityError"


def test_duplicate_email(service: BankDbService, seeded: Seed) -> None:
    with pytest.raises(DuplicateError, match="clients.email"):
        service.create_client("Someone", "olena@example.com")


@pytest.mark.parametrize(
    ("action", "error"),
    [
        (lambda s: s.get_client(999), NotFoundError),
        (lambda s: s.get_account("UA00000099"), NotFoundError),
        (lambda s: s.open_account(999, "UA00000099"), NotFoundError),
        (lambda s: s.delete_client(999), NotFoundError),
        (lambda s: s.create_client("   "), InvalidDataError),
        (lambda s: s.open_account(1, "UA123"), InvalidDataError),
        (
            lambda s: s.open_account(1, "UA00000099", account_type="gold"),
            InvalidDataError,
        ),
    ],
    ids=[
        "client",
        "account",
        "account-owner",
        "delete",
        "empty-name",
        "number",
        "type",
    ],
)
def test_missing_or_invalid_data(
    service: BankDbService,
    seeded: Seed,
    action: Callable[[BankDbService], object],
    error: type[Exception],
) -> None:
    with pytest.raises(error):
        action(service)
