"""Tests for the data processor (laboratory work 2, variant 4)."""

import json
from collections import Counter
from decimal import Decimal
from pathlib import Path

import pytest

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
from data_processor.benchmark import benchmark_size, format_benchmark
from data_processor.data import (
    ACCOUNT_TYPES,
    AccountRecord,
    generate_accounts,
    load_accounts,
)
from data_processor.decorators import (
    HISTORY_SIZE,
    get_history,
    measure_time,
    operation_history,
    record_operation,
)
from data_processor.processors import (
    balance_tier,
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


@pytest.fixture
def accounts() -> list[AccountRecord]:
    return load_accounts()


def numbers(items: list[AccountRecord]) -> list[str]:
    return [account["number"] for account in items]


def test_load_accounts_builds_dicts_with_decimal(accounts: list[AccountRecord]) -> None:
    assert len(accounts) == 10
    assert all(isinstance(a["balance"], Decimal) for a in accounts)
    assert {a["type"] for a in accounts} <= set(ACCOUNT_TYPES)


def test_unique_values(accounts: list[AccountRecord]) -> None:
    assert get_unique_types(accounts) == set(ACCOUNT_TYPES)
    assert len(get_unique_clients(accounts)) == 8


def test_search_list_and_index_agree(accounts: list[AccountRecord]) -> None:
    index = create_account_index(accounts)
    assert len(index) == len(accounts)
    for account in accounts:
        assert find_account(index, account["number"]) is find_account_linear(
            accounts, account["number"]
        )
    assert find_account(index, " ua00000003 ") is not None
    assert find_account(index, "UA99999999") is None
    assert find_account_linear(accounts, "UA99999999") is None


def test_find_several_accounts(accounts: list[AccountRecord]) -> None:
    index = create_account_index(accounts)
    assert numbers(find_accounts(index, "UA00000002", "UA00000000", "UA00000008")) == [
        "UA00000002",
        "UA00000008",
    ]


def test_group_by_type(accounts: list[AccountRecord]) -> None:
    groups = group_by_type(accounts)
    assert numbers(groups["deposit"]) == ["UA00000003", "UA00000007"]
    assert sum(len(g) for g in groups.values()) == len(accounts)


def test_nested_grouping(accounts: list[AccountRecord]) -> None:
    nested = group_nested(accounts)
    assert nested["current"]["low"] == ["UA00000002"]
    assert nested["business"] == {"high": ["UA00000008", "UA00000010"]}


@pytest.mark.parametrize(
    ("balance", "tier"),
    [
        ("0", "low"),
        ("999.99", "low"),
        ("1000", "medium"),
        ("19999.99", "medium"),
        ("20000", "high"),
    ],
)
def test_balance_tier_bounds(balance: str, tier: str) -> None:
    assert balance_tier(Decimal(balance)) == tier


def test_counters(accounts: list[AccountRecord]) -> None:
    assert count_by_type(accounts) == Counter(
        current=3, savings=3, deposit=2, business=2
    )
    assert count_accounts_per_client(accounts)["Olena Kovalenko"] == 2


def test_total_average_and_richest(accounts: list[AccountRecord]) -> None:
    assert calculate_total(accounts) == Decimal("280601.85")
    assert calculate_average(accounts) == Decimal("28060.18")
    richest = find_richest(accounts)
    assert richest is not None and richest["number"] == "UA00000008"


def test_aggregates_on_empty_list() -> None:
    assert calculate_total([]) == Decimal("0.00")
    assert calculate_average([]) == Decimal("0.00")
    assert find_richest([]) is None
    assert balance_statistics([]).count == 0


def test_totals_by_type_sum_to_total(accounts: list[AccountRecord]) -> None:
    totals = totals_by_type(accounts)
    assert list(totals) == list(ACCOUNT_TYPES)
    assert sum(totals.values()) == calculate_total(accounts)


def test_statistics(accounts: list[AccountRecord]) -> None:
    stats = balance_statistics(accounts)
    assert (stats.count, stats.minimum, stats.maximum) == (
        10,
        Decimal("0.00"),
        Decimal("158400.00"),
    )


def test_min_balance_filter_closure(accounts: list[AccountRecord]) -> None:
    at_least_5000 = make_min_balance_filter(Decimal(5000))
    assert at_least_5000(accounts[0]) is True
    assert at_least_5000(accounts[1]) is False
    result = filter_by_min_balance(accounts, Decimal(5000))
    assert all(a["balance"] >= 5000 for a in result)
    assert len(result) == 6


def test_universal_filters(accounts: list[AccountRecord]) -> None:
    assert len(filter_accounts(accounts, lambda a: a["type"] == "business")) == 2
    assert numbers(filter_by(accounts, type="savings", client="Iryna Bondar")) == [
        "UA00000009"
    ]
    assert filter_by(accounts) == accounts


def test_sorting(accounts: list[AccountRecord]) -> None:
    by_balance = sort_by_balance(accounts)
    assert by_balance[0]["number"] == "UA00000008"
    assert by_balance[-1]["number"] == "UA00000004"
    ascending = sort_accounts(accounts, "balance")
    assert [a["balance"] for a in ascending] == sorted(a["balance"] for a in accounts)
    assert sort_accounts(accounts, "client")[0]["client"] == "Andrii Shevchenko"


def test_pipeline(accounts: list[AccountRecord]) -> None:
    result = run_pipeline(
        accounts,
        lambda items: filter_by(items, type="deposit"),
        lambda items: sort_accounts(items, "balance"),
    )
    assert numbers(result) == ["UA00000007", "UA00000003"]
    assert run_pipeline(accounts) == accounts


def test_summary_and_export(accounts: list[AccountRecord], tmp_path: Path) -> None:
    summary = build_summary(accounts, variant=4)
    assert summary["total_balance"] == "280601.85"
    assert summary["variant"] == 4
    path = export_summary(summary, tmp_path / "out" / "summary.json")
    assert (
        json.loads(path.read_text(encoding="utf-8"))["richest_account"] == "UA00000008"
    )


def test_record_operation_keeps_last_entries() -> None:
    operation_history.clear()

    @record_operation("demo")
    def double(value: int) -> int:
        return value * 2

    for value in range(HISTORY_SIZE + 2):
        assert double(value) == value * 2
    assert len(get_history()) == HISTORY_SIZE
    assert get_history()[0] == "demo (double)"
    assert double.__name__ == "double"  # functools.wraps


def test_measure_time_prints_and_returns(capsys: pytest.CaptureFixture[str]) -> None:
    @measure_time
    def add(a: int, b: int = 0) -> int:
        return a + b

    assert add(2, b=3) == 5
    assert "add:" in capsys.readouterr().out


def test_generate_accounts_is_reproducible() -> None:
    assert generate_accounts(50) == generate_accounts(50)
    assert len({a["number"] for a in generate_accounts(500)}) == 500


def test_benchmark_row() -> None:
    row = benchmark_size(200, lookups=20)
    assert row.size == 200
    assert row.list_search > 0 and row.dict_search > 0
    assert "200" in format_benchmark([row])
