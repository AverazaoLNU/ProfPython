"""Entry point and validation helpers of the database layer."""

from decimal import Decimal
from pathlib import Path

import pytest

from bank_db import main as db_main
from bank_db.exceptions import InvalidDataError
from bank_db.services import check_number, parse_amount

pytestmark = pytest.mark.integration


def test_demo_runs_on_a_fresh_database(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "demo.db"
    path.write_text("old content")  # the demo starts from scratch

    assert db_main.main(["--db", str(path), "demo"]) == 0

    output = capsys.readouterr().out
    assert (
        "accounts columns: id, number, client_id, balance_cents, created_at, "
        "account_type" in output
    )
    assert "transfer 5000.00 UA00000002 -> UA00000003: committed" in output
    assert "InsufficientFundsError" in output
    assert "-> 3 rows (SQL injection!)" in output


def test_migrate_command(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "sub" / "bank.db"

    assert db_main.main(["--db", str(path), "migrate"]) == 0
    assert path.exists()
    assert "migrated to head" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("0.01", "0.01"), (" 250.5 ", "250.50"), ("1000000.00", "1000000.00")],
)
def test_parse_amount_valid(raw: str, expected: str) -> None:
    assert parse_amount(raw) == Decimal(expected)


def test_parse_amount_keeps_cause() -> None:
    with pytest.raises(InvalidDataError) as info:
        parse_amount("ten")
    assert type(info.value.__cause__).__name__ == "InvalidOperation"


@pytest.mark.parametrize("raw", ["UA1", "ua0000000a", "", "UK00000001"])
def test_check_number_rejects(raw: str) -> None:
    with pytest.raises(InvalidDataError, match="UA \\+ 8 digits"):
        check_number(raw)


def test_check_number_normalizes() -> None:
    assert check_number(" ua00000001 ") == "UA00000001"
