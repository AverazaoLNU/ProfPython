"""Entry point of the stream processor (laboratory work 3, variant 4)."""

import argparse
from collections import Counter
from decimal import Decimal
from itertools import islice
from pathlib import Path

from bank_manager.models import format_money
from stream_processor.analytics import (
    aggregate,
    group_operations,
    repeated_operations,
    running_net_change,
    until_first_rejection,
)
from stream_processor.batches import batch_summaries, batched_by_weight
from stream_processor.experiment import (
    early_termination,
    format_early_termination,
    format_experiment,
    run_experiment,
)
from stream_processor.export import export_operations
from stream_processor.filters import find_account, first_accounts
from stream_processor.generate import generate_operations_file
from stream_processor.iterators import OperationsFile, operation_ids, random_operations
from stream_processor.models import AppliedOperation
from stream_processor.pipeline import build_pipeline, build_records

DEFAULT_INPUT = Path("data/input.csv")
SECTIONS: tuple[str, ...] = ("iterators", "pipeline", "search", "batches", "itertools")


def show_operation(op: AppliedOperation) -> str:
    status = "ok" if op.accepted else "REJECTED"
    return (
        f"{op.account_number:<12}{op.client:<20}{op.operation:<9}"
        f"{format_money(op.amount):>16}{format_money(op.balance_after):>18}  {status}"
    )


def show_iterators(source: Path) -> None:
    print("\n=== Iterable vs iterator ===")
    data = [10, 20, 30]
    iterator = iter(data)
    print(
        f"iter(list) -> {type(iterator).__name__}; "
        f"iter(iterator) is iterator: {iter(iterator) is iterator}"
    )
    print(f"next(): {next(iterator)}, {next(iterator)}, {next(iterator)}")
    print(f"next() after the end -> default: {next(iterator, 'exhausted')}")
    if source.is_file():
        operations_file = OperationsFile(source)
        first_pass = sum(1 for _ in operations_file)
        second_pass = sum(1 for _ in operations_file)
        print(
            f"OperationsFile (custom iterable): {first_pass} lines, again {second_pass}"
        )
        squares = (n * n for n in range(3))
        print(f"Generator used twice: {list(squares)} then {list(squares)}")
    print(f"Infinite generator + islice: {list(islice(operation_ids(), 3))}")


def show_pipeline(
    source: Path, client: str | None, min_balance: Decimal | None, first: int
) -> None:
    invalid: Counter[str] = Counter()
    stages: Counter[str] = Counter()
    balances: dict[str, Decimal] = {}
    pipeline = build_pipeline(
        source,
        client=client,
        min_balance=min_balance,
        balances=balances,
        invalid=invalid,
        stages=stages,
    )
    print(f"\n=== Pipeline on {source} (first {first} operations) ===")
    for op in islice(pipeline, first):
        print(show_operation(op))
    totals = aggregate(pipeline, balances)  # consumes the rest of the same stream
    print("\nStages (records passed):", dict(stages))
    print("Invalid records by reason:", dict(invalid))
    print(
        f"Accounts: {totals.accounts}, total funds: {format_money(totals.total_funds)}"
    )


def show_search(source: Path) -> None:
    print("\n=== Search and first N accounts ===")
    found = find_account(build_records(source), "ua00000003")
    print(f"find_account('ua00000003'): {found}")
    rich = first_accounts(
        build_records(source), lambda r: r.balance >= Decimal(10000), 3
    )
    print("First 3 accounts with opening balance >= 10 000:")
    for record in rich:
        print(
            f"  {record.account_number} {record.client} {format_money(record.balance)}"
        )


def show_batches(source: Path, batch_size: int) -> None:
    print(f"\n=== Batch processing (size {batch_size}) ===")
    for summary in batch_summaries(build_pipeline(source), batch_size):
        print(
            f"  batch {summary.number}: {summary.size} operations, deposited "
            f"{format_money(summary.deposited)}, withdrawn "
            f"{format_money(summary.withdrawn)}, rejected {summary.rejected}"
        )
    dynamic = batched_by_weight(
        build_pipeline(source), Decimal(10000), lambda op: op.amount
    )
    print(
        "Dynamic batches (amount >= 10 000 per batch):",
        [len(batch) for batch in dynamic],
    )


def show_itertools(source: Path) -> None:
    print("\n=== itertools ===")
    net = list(running_net_change(build_pipeline(source)))
    last = [str(value) for value in net[-3:]]
    print(f"accumulate: net change after each operation, last 3: {last}")
    print(
        f"pairwise: accounts operated twice in a row: "
        f"{list(repeated_operations(build_pipeline(source)))}"
    )
    before = list(until_first_rejection(build_pipeline(source)))
    print(f"takewhile: {len(before)} operations accepted before the first rejection")
    groups = group_operations(list(build_pipeline(source)), key=lambda op: op.operation)
    sizes = {name: len(items) for name, items in groups.items()}
    print(f"groupby (sorted by operation): {sizes}")
    sample = list(islice(random_operations(seed=3), 4))
    numbers = [record.account_number for record in sample]
    print(f"islice over an infinite random stream: {numbers}")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="stream-processor",
        description="Streaming bank operations (Professional Python, lab 3).",
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=DEFAULT_INPUT,
        help="CSV file or directory with CSV files",
    )
    parser.add_argument("--section", choices=SECTIONS, help="show only one part")
    parser.add_argument(
        "--client", help="only accounts whose client contains this text"
    )
    parser.add_argument("--min-balance", type=Decimal, help="minimum opening balance")
    parser.add_argument("--first", type=int, default=5, help="operations to print")
    parser.add_argument("--batch-size", type=int, default=6)
    parser.add_argument(
        "--export",
        type=Path,
        metavar="PATH",
        help="stream applied operations to a CSV file",
    )
    parser.add_argument(
        "--generate",
        type=int,
        metavar="N",
        help="write N random operations to --input and exit",
    )
    parser.add_argument(
        "--experiment",
        action="store_true",
        help="eager vs lazy on 10k/100k/500k + early termination on 1M",
    )
    parser.add_argument("--data-dir", type=Path, default=Path("data/generated"))
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    if args.generate:
        path = generate_operations_file(args.input, args.generate)
        print(f"Generated {args.generate:,} operations in {path}")
        return
    if args.experiment:
        print(format_experiment(run_experiment(args.data_dir)))
        print(format_early_termination(early_termination(args.data_dir)))
        return
    if args.export:
        written = export_operations(
            build_pipeline(
                args.input, client=args.client, min_balance=args.min_balance
            ),
            args.export,
        )
        print(f"Exported {written} operations to {args.export}")
        return

    sections = (args.section,) if args.section else SECTIONS
    if "iterators" in sections:
        show_iterators(args.input)
    if "pipeline" in sections:
        show_pipeline(args.input, args.client, args.min_balance, args.first)
    if "search" in sections:
        show_search(args.input)
    if "batches" in sections:
        show_batches(args.input, args.batch_size)
    if "itertools" in sections:
        show_itertools(args.input)


if __name__ == "__main__":
    main()
