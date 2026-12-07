"""Entry point of the data processor (laboratory work 2, variant 4)."""

import argparse
from decimal import Decimal
from pathlib import Path

from bank_manager.models import format_money
from data_processor.analytics import (
    balance_statistics,
    build_summary,
    calculate_average,
    calculate_total,
    export_summary,
    find_richest,
    run_pipeline,
    totals_by_type,
)
from data_processor.benchmark import format_benchmark, run_benchmark
from data_processor.data import ACCOUNT_TYPES, AccountRecord, load_accounts
from data_processor.decorators import get_history
from data_processor.processors import (
    count_accounts_per_client,
    count_by_type,
    create_account_index,
    filter_accounts,
    filter_by,
    filter_by_min_balance,
    find_account,
    find_account_linear,
    find_accounts,
    get_unique_clients,
    get_unique_types,
    group_by_type,
    group_nested,
    make_min_balance_filter,
    sort_accounts,
    sort_by_balance,
)

SECTIONS: tuple[str, ...] = (
    "structures",
    "search",
    "grouping",
    "aggregation",
    "functions",
)
MIN_BALANCE = Decimal(5000)


def print_accounts(title: str, accounts: list[AccountRecord]) -> None:
    print(f"\n{title}")
    print("-" * 66)
    for account in accounts:
        print(
            f"{account['number']:<12}{account['client']:<20}"
            f"{account['type']:<10}{format_money(account['balance']):>20}"
        )


def show_structures(accounts: list[AccountRecord]) -> None:
    print_accounts("All accounts (list of dicts)", accounts)
    print(f"\nAccount types (tuple): {ACCOUNT_TYPES}")
    print(f"Unique types (set):    {sorted(get_unique_types(accounts))}")
    print(
        f"Unique clients (set):  {len(get_unique_clients(accounts))} "
        f"of {len(accounts)} accounts"
    )


def show_search(accounts: list[AccountRecord]) -> None:
    index = create_account_index(accounts)
    print("\nSearch by number")
    print(f"  list (linear):  {find_account_linear(accounts, 'UA00000007')}")
    print(f"  dict-index:     {find_account(index, 'ua00000007')}")
    print(f"  missing number: {find_account(index, 'UA99999999')}")
    found = find_accounts(index, "UA00000001", "UA00000008", "UA12345678")
    print(f"  several (*args): {[account['number'] for account in found]}")


def show_grouping(accounts: list[AccountRecord]) -> None:
    print("\nAccounts by type (defaultdict)")
    for account_type, group in group_by_type(accounts).items():
        print(f"  {account_type:<10} {[account['number'] for account in group]}")
    print(f"\nCount by type (Counter): {dict(count_by_type(accounts).most_common())}")
    owners = count_accounts_per_client(accounts)
    print(f"Clients with several accounts: {[c for c, n in owners.items() if n > 1]}")
    print("\nNested grouping: type -> balance tier")
    for account_type, tiers in group_nested(accounts).items():
        print(f"  {account_type:<10} {tiers}")


def show_aggregation(accounts: list[AccountRecord]) -> None:
    print(f"\nTotal funds: {format_money(calculate_total(accounts))}")
    print(f"Average balance: {format_money(calculate_average(accounts))}")
    richest = find_richest(accounts)
    if richest:
        print(
            f"Richest account: {richest['number']} {richest['client']} "
            f"({format_money(richest['balance'])})"
        )
    print("Funds by type:")
    for account_type, total in totals_by_type(accounts).items():
        print(f"  {account_type:<10}{format_money(total):>20}")
    stats = balance_statistics(accounts)
    print(
        f"Statistics (namedtuple): {stats.count} accounts, "
        f"min {format_money(stats.minimum)}, max {format_money(stats.maximum)}"
    )


def show_functions(accounts: list[AccountRecord]) -> None:
    print_accounts(
        f"Balance >= {MIN_BALANCE} (closure filter)",
        filter_by_min_balance(accounts, MIN_BALANCE),
    )
    print_accounts(
        "Sorted by balance, descending (lambda key)", sort_by_balance(accounts)
    )
    print_accounts(
        "Savings accounts (**kwargs filter)", filter_by(accounts, type="savings")
    )
    top_deposits = run_pipeline(
        accounts,
        lambda items: filter_by(items, type="deposit"),
        lambda items: filter_accounts(items, make_min_balance_filter(Decimal(10000))),
        lambda items: sort_accounts(items, "client"),
    )
    print_accounts(
        "Pipeline: deposit -> balance >= 10000 -> sort by client", top_deposits
    )
    print("\nLast operations (deque, maxlen=5):")
    for entry in get_history():
        print(f"  - {entry}")


SHOW = {
    "structures": show_structures,
    "search": show_search,
    "grouping": show_grouping,
    "aggregation": show_aggregation,
    "functions": show_functions,
}


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="data-processor",
        description="Bank accounts data analysis (Professional Python, lab 2).",
    )
    parser.add_argument(
        "--section", choices=SECTIONS, help="show only one part of the demo"
    )
    parser.add_argument(
        "--benchmark", action="store_true", help="compare list vs dict search"
    )
    parser.add_argument(
        "--export", type=Path, metavar="PATH", help="save summary to a JSON file"
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    if args.benchmark:
        print(format_benchmark(run_benchmark()))
        return

    accounts = load_accounts()
    for name in (args.section,) if args.section else SECTIONS:
        SHOW[name](accounts)

    if args.export:
        summary = build_summary(accounts, variant=4, lab=2)
        print(f"\nSummary saved to {export_summary(summary, args.export)}")


if __name__ == "__main__":
    main()
