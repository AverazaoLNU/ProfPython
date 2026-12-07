"""Structured input data: bank accounts with client, number, balance and type."""

import random
from decimal import Decimal
from typing import TypedDict


class AccountRecord(TypedDict):
    """One bank account as a dict record."""

    number: str
    client: str
    balance: Decimal
    type: str


# tuple: a fixed, immutable set of allowed account types (order matters for reports).
ACCOUNT_TYPES: tuple[str, ...] = ("current", "savings", "deposit", "business")

# tuple of tuples: immutable source rows (number, client, balance, type).
# The same clients and numbers as in laboratory work 1 (bank_manager).
RAW_ACCOUNTS: tuple[tuple[str, str, str, str], ...] = (
    ("UA00000001", "Olena Kovalenko", "12500.00", "current"),
    ("UA00000002", "Taras Melnyk", "850.50", "current"),
    ("UA00000003", "Iryna Bondar", "43200.00", "deposit"),
    ("UA00000004", "Andrii Shevchenko", "0.00", "savings"),
    ("UA00000005", "Oksana Melnyk", "7300.75", "savings"),
    ("UA00000006", "Petro Ivanenko", "2500.00", "current"),
    ("UA00000007", "Olena Kovalenko", "30000.00", "deposit"),
    ("UA00000008", "TOV Kvitka", "158400.00", "business"),
    ("UA00000009", "Iryna Bondar", "4100.20", "savings"),
    ("UA00000010", "FOP Hnatyuk", "21750.40", "business"),
)


def create_record(
    number: str, client: str, balance: str, account_type: str
) -> AccountRecord:
    """Build one account record; balance is stored as Decimal, not float."""
    return {
        "number": number,
        "client": client,
        "balance": Decimal(balance),
        "type": account_type,
    }


def load_accounts() -> list[AccountRecord]:
    """list comprehension: convert immutable source rows to a list of dicts."""
    return [create_record(*row) for row in RAW_ACCOUNTS]


def generate_accounts(count: int, seed: int = 42) -> list[AccountRecord]:
    """Generate a large reproducible data set for the benchmark."""
    rng = random.Random(seed)
    return [
        create_record(
            f"UA{i:08d}",
            f"Client {i}",
            f"{rng.randint(0, 10_000_000) / 100:.2f}",
            rng.choice(ACCOUNT_TYPES),
        )
        for i in range(1, count + 1)
    ]
