"""Direct use of Python DB-API (sqlite3) - the level below SQLAlchemy."""

import sqlite3
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from bank_db.models import from_cents

FIND_BY_NUMBER = """
    SELECT a.number, c.name, a.balance_cents, a.account_type
    FROM accounts AS a
    JOIN clients AS c ON c.id = a.client_id
    WHERE a.number = ?
"""


@dataclass(frozen=True, slots=True)
class AccountRow:
    number: str
    client: str
    balance: Decimal
    account_type: str


def connect(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def find_account(path: Path, number: str) -> AccountRow | None:
    """Parameterized query: the value travels separately from the SQL text,
    so input like "' OR '1'='1" is just a (non-existent) account number."""
    with connect(path) as connection:  # the with block commits or rolls back
        cursor = connection.cursor()
        cursor.execute(FIND_BY_NUMBER, (number,))
        row = cursor.fetchone()
        cursor.close()
    connection.close()
    if row is None:
        return None
    return AccountRow(row[0], row[1], from_cents(row[2]), row[3])


def find_account_unsafe(path: Path, number: str) -> list[tuple[object, ...]]:
    """ANTI-EXAMPLE for the report: SQL built with an f-string (SQL injection)."""
    query = (
        "SELECT a.number, c.name, a.balance_cents FROM accounts AS a "
        f"JOIN clients AS c ON c.id = a.client_id WHERE a.number = '{number}'"
    )
    connection = connect(path)
    try:
        return connection.execute(query).fetchall()
    finally:
        connection.close()


def table_counts(path: Path) -> dict[str, int]:
    connection = connect(path)
    try:
        return {
            table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("clients", "accounts", "transactions")
        }
    finally:
        connection.close()
