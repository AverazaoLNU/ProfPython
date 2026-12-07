"""Benchmark: search by account number in list vs dict vs set."""

import random
from collections.abc import Callable
from time import perf_counter
from typing import NamedTuple

from data_processor.data import AccountRecord, generate_accounts
from data_processor.processors import create_account_index, find_account_linear

SIZES: tuple[int, ...] = (1_000, 10_000, 100_000)
LOOKUPS = 1_000


class BenchmarkRow(NamedTuple):
    size: int
    list_search: float  # average seconds per lookup
    dict_search: float
    set_membership: float
    index_build: float  # seconds to build the dict-index once


def _time_lookups(lookup: Callable[[str], object], numbers: list[str]) -> float:
    """Average time of one lookup over all numbers, in seconds."""
    start = perf_counter()
    for number in numbers:
        lookup(number)
    return (perf_counter() - start) / len(numbers)


def benchmark_size(size: int, lookups: int = LOOKUPS, seed: int = 7) -> BenchmarkRow:
    """Measure list search, dict search and set membership for one data size."""
    accounts: list[AccountRecord] = generate_accounts(size)
    rng = random.Random(seed)
    numbers = [accounts[rng.randrange(size)]["number"] for _ in range(lookups)]

    start = perf_counter()
    index = create_account_index(accounts)
    index_build = perf_counter() - start
    number_set = {account["number"] for account in accounts}

    return BenchmarkRow(
        size=size,
        list_search=_time_lookups(lambda n: find_account_linear(accounts, n), numbers),
        dict_search=_time_lookups(index.get, numbers),
        set_membership=_time_lookups(number_set.__contains__, numbers),
        index_build=index_build,
    )


def run_benchmark(sizes: tuple[int, ...] = SIZES) -> list[BenchmarkRow]:
    return [benchmark_size(size) for size in sizes]


def format_benchmark(rows: list[BenchmarkRow]) -> str:
    """Table with times in microseconds per lookup and list/dict speedup."""
    header = (
        f"{'Records':>9} | {'list, us':>10} | {'dict, us':>9} | {'set, us':>8} | "
        f"{'index build, ms':>15} | {'speedup':>8}"
    )
    lines = [header, "-" * 75]
    for row in rows:
        speedup = row.list_search / row.dict_search if row.dict_search else float("inf")
        lines.append(
            f"{row.size:>9,} | {row.list_search * 1e6:>10.2f} | "
            f"{row.dict_search * 1e6:>9.3f} | {row.set_membership * 1e6:>8.3f} | "
            f"{row.index_build * 1e3:>15.2f} | {speedup:>7,.0f}x"
        )
    return "\n".join(lines)
