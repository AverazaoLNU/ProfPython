"""Database constraints (UNIQUE, CHECK, FOREIGN KEY) and the DB-API level."""

from pathlib import Path

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from bank_db import dbapi
from bank_db.models import Account, Transaction
from bank_db.services import BankDbService
from tests.database.conftest import Seed

pytestmark = pytest.mark.integration


def test_check_constraint_stops_negative_balance_even_without_service(
    session_factory: sessionmaker[Session], seeded: Seed
) -> None:
    """Last line of defence: the database itself refuses a negative balance."""
    with session_factory() as session:
        account = session.scalar(select(Account).where(Account.number == "UA00000003"))
        assert account is not None
        account.balance_cents = -1

        with pytest.raises(IntegrityError, match="ck_accounts_non_negative_balance"):
            session.commit()
        session.rollback()

    with session_factory() as session:
        stored = session.scalar(
            select(Account.balance_cents).where(Account.number == "UA00000003")
        )
    assert stored == 0


def test_check_constraint_on_transaction_amount(
    session_factory: sessionmaker[Session], seeded: Seed
) -> None:
    with session_factory() as session:
        session.add(
            Transaction(
                account_id=1, kind="deposit", amount_cents=0, balance_after_cents=0
            )
        )
        with pytest.raises(IntegrityError, match="ck_transactions_positive_amount"):
            session.flush()


def test_foreign_key_is_enforced(
    session_factory: sessionmaker[Session], seeded: Seed
) -> None:
    with session_factory() as session:
        foreign_keys = session.execute(text("PRAGMA foreign_keys")).scalar()
        session.add(Account(number="UA00000077", client_id=999, balance_cents=0))
        with pytest.raises(IntegrityError, match="FOREIGN KEY"):
            session.flush()

    assert foreign_keys == 1


def test_unique_account_number_in_database(
    session_factory: sessionmaker[Session], seeded: Seed
) -> None:
    with session_factory() as session:
        session.add(
            Account(number="UA00000001", client_id=seeded.taras, balance_cents=0)
        )
        with pytest.raises(IntegrityError, match="UNIQUE"):
            session.flush()


def test_dbapi_parameterized_search(
    service: BankDbService, seeded: Seed, db_path: Path
) -> None:
    found = dbapi.find_account(db_path, "UA00000002")

    assert found is not None
    assert (found.number, found.client, str(found.balance), found.account_type) == (
        "UA00000002",
        "Olena Kovalenko",
        "500.00",
        "savings",
    )
    assert dbapi.find_account(db_path, "UA00000099") is None


def test_parameterized_query_resists_sql_injection(seeded: Seed, db_path: Path) -> None:
    attack = "' OR '1'='1"

    assert dbapi.find_account(db_path, attack) is None
    assert len(dbapi.find_account_unsafe(db_path, attack)) == 3  # every account leaked
