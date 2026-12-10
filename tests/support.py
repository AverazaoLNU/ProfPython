"""Type aliases and constants shared by tests (fixtures live in conftest.py)."""

from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from bank_domain.models import Account

FIXED_MOMENT = datetime(2026, 12, 1, 9, 30, tzinfo=UTC)
CSV_HEADER = "account_number,client,balance,operation,amount"

AccountFactory = Callable[..., Account]
FileFactory = Callable[..., Path]
