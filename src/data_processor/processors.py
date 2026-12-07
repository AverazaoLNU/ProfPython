"""Processing: search, index, grouping, filtering and sorting of accounts."""

from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from decimal import Decimal
from typing import Literal

from data_processor.data import AccountRecord
from data_processor.decorators import record_operation

Predicate = Callable[[AccountRecord], bool]
SortField = Literal["balance", "number", "client", "type"]

# Balance tiers for nested grouping: (upper bound exclusive, tier name).
BALANCE_TIERS: tuple[tuple[Decimal, str], ...] = (
    (Decimal(1000), "low"),
    (Decimal(20000), "medium"),
)
TOP_TIER = "high"


# ---------- unique values (set) ----------


def get_unique_types(accounts: Iterable[AccountRecord]) -> set[str]:
    """set comprehension: account types without duplicates."""
    return {account["type"] for account in accounts}


def get_unique_clients(accounts: Iterable[AccountRecord]) -> set[str]:
    """set comprehension: clients without duplicates.

    A client may own several accounts, so there are fewer clients than accounts.
    """
    return {account["client"] for account in accounts}


# ---------- search ----------


def find_account_linear(
    accounts: list[AccountRecord], number: str
) -> AccountRecord | None:
    """Search in a list: checks accounts one by one, O(n)."""
    for account in accounts:
        if account["number"] == number:
            return account
    return None


@record_operation("Build index by account number")
def create_account_index(accounts: Iterable[AccountRecord]) -> dict[str, AccountRecord]:
    """dict comprehension: dict-index by account number. Building is O(n)."""
    return {account["number"]: account for account in accounts}


def find_account(index: dict[str, AccountRecord], number: str) -> AccountRecord | None:
    """Search in the dict-index: O(1) on average."""
    return index.get(number.strip().upper())


def find_accounts(
    index: dict[str, AccountRecord], *numbers: str
) -> list[AccountRecord]:
    """*args: find several accounts at once, unknown numbers are skipped."""
    return [account for number in numbers if (account := find_account(index, number))]


# ---------- grouping and counting (collections) ----------


@record_operation("Group by type")
def group_by_type(accounts: Iterable[AccountRecord]) -> dict[str, list[AccountRecord]]:
    """defaultdict(list): no need to check whether the key already exists."""
    groups: defaultdict[str, list[AccountRecord]] = defaultdict(list)
    for account in accounts:
        groups[account["type"]].append(account)
    return dict(groups)


def balance_tier(balance: Decimal) -> str:
    """Name of the balance tier for nested grouping."""
    for upper_bound, name in BALANCE_TIERS:
        if balance < upper_bound:
            return name
    return TOP_TIER


def group_nested(accounts: Iterable[AccountRecord]) -> dict[str, dict[str, list[str]]]:
    """Nested grouping: type -> balance tier -> account numbers."""
    groups: defaultdict[str, defaultdict[str, list[str]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for account in accounts:
        groups[account["type"]][balance_tier(account["balance"])].append(
            account["number"]
        )
    return {account_type: dict(tiers) for account_type, tiers in groups.items()}


def count_by_type(accounts: Iterable[AccountRecord]) -> Counter[str]:
    """Counter: number of accounts of each type."""
    return Counter(account["type"] for account in accounts)


def count_accounts_per_client(accounts: Iterable[AccountRecord]) -> Counter[str]:
    """Counter: how many accounts each client owns."""
    return Counter(account["client"] for account in accounts)


# ---------- filtering ----------


def filter_accounts(
    accounts: Iterable[AccountRecord], predicate: Predicate
) -> list[AccountRecord]:
    """Universal filter: higher-order function that takes any predicate."""
    return [account for account in accounts if predicate(account)]


def make_min_balance_filter(min_balance: Decimal) -> Predicate:
    """Closure: the returned function remembers min_balance."""

    def has_min_balance(account: AccountRecord) -> bool:
        return account["balance"] >= min_balance

    return has_min_balance


@record_operation("Filter by minimum balance")
def filter_by_min_balance(
    accounts: Iterable[AccountRecord], min_balance: Decimal
) -> list[AccountRecord]:
    """Variant 4: accounts with balance >= min_balance."""
    return filter_accounts(accounts, make_min_balance_filter(min_balance))


def filter_by(
    accounts: Iterable[AccountRecord], **criteria: object
) -> list[AccountRecord]:
    """**kwargs: filter by any fields, e.g. filter_by(accounts, type="savings")."""
    return [
        account
        for account in accounts
        if all(account.get(field) == value for field, value in criteria.items())
    ]


# ---------- sorting ----------


def sort_accounts(
    accounts: Iterable[AccountRecord],
    field: SortField = "balance",
    descending: bool = False,
) -> list[AccountRecord]:
    """Universal sort by any field; lambda builds the sort key. O(n log n)."""
    return sorted(accounts, key=lambda account: account[field], reverse=descending)


@record_operation("Sort by balance")
def sort_by_balance(
    accounts: Iterable[AccountRecord], descending: bool = True
) -> list[AccountRecord]:
    """Variant 4: sort accounts by balance (largest first by default)."""
    return sort_accounts(accounts, "balance", descending)
