"""Alembic migrations: upgrade and downgrade on a separate database."""

import sqlite3
from pathlib import Path

import pytest

from bank_db.migrations import downgrade, upgrade

pytestmark = pytest.mark.integration


def columns(path: Path, table: str) -> list[str]:
    with sqlite3.connect(path) as connection:
        rows = connection.execute(f"PRAGMA table_info({table})").fetchall()
    connection.close()
    return [row[1] for row in rows]


def tables(path: Path) -> set[str]:
    with sqlite3.connect(path) as connection:
        rows = connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    connection.close()
    return {row[0] for row in rows}


def test_upgrade_creates_all_tables(tmp_path: Path) -> None:
    path = tmp_path / "m.db"

    upgrade(f"sqlite:///{path.as_posix()}")

    assert {"clients", "accounts", "transactions", "alembic_version"} <= tables(path)
    assert "account_type" in columns(path, "accounts")
    with sqlite3.connect(path) as connection:
        ddl = connection.execute(
            "SELECT sql FROM sqlite_master WHERE name = 'accounts'"
        ).fetchone()[0]
    connection.close()
    # constraint names of the migration = names of the ORM model
    for name in (
        "ck_accounts_non_negative_balance",
        "ck_accounts_account_type",
        "uq_accounts_number",
        "fk_accounts_client_id_clients",
    ):
        assert f"CONSTRAINT {name} " in ddl


def test_migration_0002_keeps_data_both_ways(tmp_path: Path) -> None:
    path = tmp_path / "m.db"
    url = f"sqlite:///{path.as_posix()}"
    upgrade(url, "0001")
    with sqlite3.connect(path) as connection:
        connection.execute("INSERT INTO clients (id, name) VALUES (1, 'Olena')")
        connection.execute(
            "INSERT INTO accounts (number, client_id, balance_cents) "
            "VALUES ('UA00000001', 1, 500)"
        )
        connection.execute(
            "INSERT INTO transactions "
            "(account_id, kind, amount_cents, balance_after_cents) "
            "VALUES (1, 'deposit', 500, 500)"
        )
    connection.close()
    assert "account_type" not in columns(path, "accounts")

    upgrade(url)  # 0001 -> 0002

    with sqlite3.connect(path) as connection:
        row = connection.execute(
            "SELECT account_type, balance_cents FROM accounts"
        ).fetchone()
        history = connection.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    connection.close()
    assert row == ("current", 500)  # existing account got the default type
    assert history == 1  # rebuilding the table did not cascade-delete history

    downgrade(url, "0001")

    assert "account_type" not in columns(path, "accounts")
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT balance_cents FROM accounts").fetchone() == (
            500,
        )
    connection.close()


def test_downgrade_to_base_removes_tables(tmp_path: Path) -> None:
    path = tmp_path / "m.db"
    url = f"sqlite:///{path.as_posix()}"
    upgrade(url)

    downgrade(url, "base")

    assert tables(path) == {"alembic_version"}
