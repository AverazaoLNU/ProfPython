"""Aggregation and statistics over accounts, summary export and pipeline."""

import json
from collections import namedtuple
from collections.abc import Callable, Iterable
from decimal import Decimal
from pathlib import Path

from data_processor.data import ACCOUNT_TYPES, AccountRecord
from data_processor.decorators import measure_time, record_operation
from data_processor.processors import count_by_type, get_unique_clients

CENT = Decimal("0.01")

# namedtuple: an immutable record with named fields for the statistics.
BalanceStats = namedtuple(
    "BalanceStats", ["count", "total", "average", "minimum", "maximum"]
)

Step = Callable[[list[AccountRecord]], list[AccountRecord]]


def calculate_total(accounts: Iterable[AccountRecord]) -> Decimal:
    """Generator expression: sum of balances without an intermediate list."""
    return sum((account["balance"] for account in accounts), Decimal("0.00"))


@measure_time
def calculate_average(accounts: list[AccountRecord]) -> Decimal:
    """Average balance; 0.00 for an empty list."""
    if not accounts:
        return Decimal("0.00")
    return (calculate_total(accounts) / len(accounts)).quantize(CENT)


def find_richest(accounts: Iterable[AccountRecord]) -> AccountRecord | None:
    """Account with the largest balance; lambda selects the comparison key."""
    return max(accounts, key=lambda account: account["balance"], default=None)


def totals_by_type(accounts: list[AccountRecord]) -> dict[str, Decimal]:
    """dict comprehension: total funds for each type in ACCOUNT_TYPES order."""
    return {
        account_type: calculate_total(a for a in accounts if a["type"] == account_type)
        for account_type in ACCOUNT_TYPES
    }


def balance_statistics(accounts: list[AccountRecord]) -> BalanceStats:
    """Count, total, average, min and max balance as a namedtuple."""
    if not accounts:
        zero = Decimal("0.00")
        return BalanceStats(0, zero, zero, zero, zero)
    balances = [account["balance"] for account in accounts]
    total = sum(balances, Decimal("0.00"))
    return BalanceStats(
        count=len(balances),
        total=total,
        average=(total / len(balances)).quantize(CENT),
        minimum=min(balances),
        maximum=max(balances),
    )


@record_operation("Build summary")
def build_summary(accounts: list[AccountRecord], **extra: object) -> dict[str, object]:
    """**kwargs: any extra fields (author, variant, ...) are added to the summary."""
    stats = balance_statistics(accounts)
    richest = find_richest(accounts)
    summary: dict[str, object] = {
        "accounts": stats.count,
        "clients": len(get_unique_clients(accounts)),
        "total_balance": str(stats.total),
        "average_balance": str(stats.average),
        "richest_account": richest["number"] if richest else None,
        "accounts_by_type": dict(count_by_type(accounts)),
        "funds_by_type": {k: str(v) for k, v in totals_by_type(accounts).items()},
    }
    summary.update(extra)
    return summary


def export_summary(summary: dict[str, object], path: Path) -> Path:
    """Save the summary to a JSON file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def run_pipeline(accounts: list[AccountRecord], *steps: Step) -> list[AccountRecord]:
    """Pipeline processing: apply the steps (*args) one after another."""
    result = accounts
    for step in steps:
        result = step(result)
    return result
