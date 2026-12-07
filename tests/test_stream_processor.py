"""Tests for the stream processor (laboratory work 3, variant 4)."""

import inspect
from collections import Counter
from collections.abc import Iterator
from decimal import Decimal
from itertools import islice
from pathlib import Path

import pytest

from stream_processor.analytics import (
    aggregate,
    group_operations,
    repeated_operations,
    running_net_change,
    total_funds,
    until_first_rejection,
)
from stream_processor.batches import batch_summaries, batched, batched_by_weight
from stream_processor.experiment import process_eager, process_lazy, run_size
from stream_processor.export import export_operations
from stream_processor.filters import (
    InvalidRecordError,
    filter_by_client,
    filter_by_min_balance,
    find_account,
    first_accounts,
    to_record,
    validate_rows,
)
from stream_processor.generate import generate_operations_file
from stream_processor.iterators import (
    LineIterator,
    OperationsFile,
    operation_ids,
    random_operations,
)
from stream_processor.models import AppliedOperation, OperationRecord
from stream_processor.parsers import parse_csv_rows
from stream_processor.pipeline import build_pipeline, build_records
from stream_processor.readers import clean_lines, iter_csv_files, read_lines, read_many
from stream_processor.transformations import apply_operations, normalize_clients

HEADER = "account_number,client,balance,operation,amount\n"


def record(
    number: str = "UA00000001",
    operation: str = "deposit",
    amount: str = "10.00",
    balance: str = "100.00",
    client: str = "Olena Kovalenko",
) -> OperationRecord:
    return to_record(
        {
            "account_number": number,
            "client": client,
            "balance": balance,
            "operation": operation,
            "amount": amount,
        }
    )


@pytest.fixture
def csv_file(tmp_path: Path) -> Path:
    path = tmp_path / "ops.csv"
    path.write_text(
        HEADER
        + "UA00000001,olena kovalenko,100.00,withdraw,30.00\n"
        + "\n"
        + "UA00000001,Olena Kovalenko,100.00,withdraw,80.00\n"
        + "UA123,Broken,100.00,deposit,1.00\n"
        + "UA00000002,Taras Melnyk,50.00,deposit,25.50\n"
        + "UA00000003,Iryna Bondar,20000.00,withdraw,5000.00\n",
        encoding="utf-8",
    )
    return path


# ---------- iterator protocol ----------


def test_custom_iterator_protocol(csv_file: Path) -> None:
    iterator = LineIterator(csv_file)
    assert iter(iterator) is iterator
    assert next(iterator) == HEADER
    rest = list(iterator)
    assert len(rest) == 6
    with pytest.raises(StopIteration):
        next(iterator)


def test_custom_iterable_can_be_traversed_twice(csv_file: Path) -> None:
    operations_file = OperationsFile(csv_file)
    assert iter(operations_file) is not iter(operations_file)
    assert list(operations_file) == list(operations_file)


def test_generator_is_lazy_and_one_shot(csv_file: Path) -> None:
    lines = read_lines(csv_file)
    assert inspect.isgenerator(lines)
    assert inspect.getgeneratorstate(lines) == inspect.GEN_CREATED
    assert next(lines) == HEADER
    list(lines)
    assert list(lines) == []


def test_generator_closes_file_on_close(csv_file: Path) -> None:
    lines = read_lines(csv_file)
    next(lines)
    lines.close()
    assert inspect.getgeneratorstate(lines) == inspect.GEN_CLOSED


def test_infinite_generators_with_islice() -> None:
    assert list(islice(operation_ids(5), 2)) == ["OP-0000005", "OP-0000006"]
    sample = list(islice(random_operations(seed=1), 50))
    assert len(sample) == 50
    assert list(islice(random_operations(seed=1), 50)) == sample


# ---------- reading, parsing, validation ----------


def test_clean_and_parse(csv_file: Path) -> None:
    rows = list(parse_csv_rows(clean_lines(read_lines(csv_file))))
    assert len(rows) == 5
    assert rows[0]["client"] == "olena kovalenko"


def test_recursive_files_and_chain(tmp_path: Path) -> None:
    (tmp_path / "b" / "c").mkdir(parents=True)
    (tmp_path / "a.csv").write_text(HEADER + "UA00000001,A,1.00,deposit,1.00\n")
    (tmp_path / "b" / "c" / "d.csv").write_text(
        HEADER + "UA00000002,B,1.00,deposit,1.00\n"
    )
    (tmp_path / "b" / "note.txt").write_text("ignored")
    files = list(iter_csv_files(tmp_path))
    assert [f.name for f in files] == ["a.csv", "d.csv"]
    lines = list(read_many(files))
    assert lines.count(HEADER) == 1 and len(lines) == 3
    assert list(read_many([])) == []


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("account_number", "UA123", "invalid account number"),
        ("client", "  ", "empty client"),
        ("balance", "-1.00", "negative balance"),
        ("balance", "abc", "balance is not a number"),
        ("operation", "transfer", "unknown operation"),
        ("amount", "0", "amount out of range"),
        ("amount", "1000000.01", "amount out of range"),
        ("amount", "1.001", "amount must have at most two decimal places"),
    ],
)
def test_validation_rejects_bad_rows(field: str, value: str, reason: str) -> None:
    row = {
        "account_number": "UA00000001",
        "client": "Client",
        "balance": "10.00",
        "operation": "deposit",
        "amount": "1.00",
    }
    row[field] = value
    with pytest.raises(InvalidRecordError, match=reason):
        to_record(row)


def test_validate_rows_counts_invalid(csv_file: Path) -> None:
    invalid: Counter[str] = Counter()
    rows = parse_csv_rows(clean_lines(read_lines(csv_file)))
    valid = list(validate_rows(rows, invalid))
    assert len(valid) == 4
    assert invalid == Counter({"invalid account number": 1})


def test_lazy_exception_happens_on_consumption() -> None:
    def parse(values: list[str]) -> Iterator[int]:
        for value in values:
            yield int(value)

    generator = parse(["1", "x"])  # no error yet: nothing has run
    assert next(generator) == 1
    with pytest.raises(ValueError):
        next(generator)


# ---------- filtering, transformation ----------


def test_filters() -> None:
    records = [record(client="Olena Kovalenko"), record("UA00000002", client="Taras")]
    assert len(list(filter_by_client(records, "olena"))) == 1
    rich = [record(balance="5000.00"), record("UA00000002", balance="10.00")]
    assert [r.account_number for r in filter_by_min_balance(rich, Decimal(100))] == [
        "UA00000001"
    ]


def test_normalize_clients() -> None:
    normalized = next(normalize_clients([record(client="olena  KOVALENKO")]))
    assert normalized.client == "Olena Kovalenko"


def test_apply_operations_never_goes_negative() -> None:
    balances: dict[str, Decimal] = {}
    ops = [
        record(operation="withdraw", amount="60.00"),
        record(operation="withdraw", amount="60.00"),  # 40 left -> rejected
        record(operation="deposit", amount="20.00"),
        record(operation="withdraw", amount="60.00"),  # exactly 0 -> accepted
    ]
    applied = list(apply_operations(ops, balances))
    assert [op.accepted for op in applied] == [True, False, True, True]
    assert applied[1].balance_after == Decimal("40.00")
    assert applied[1].delta == 0
    assert balances == {"UA00000001": Decimal("0.00")}
    assert all(op.balance_after >= 0 for op in applied)


# ---------- search ----------


def test_find_account_stops_early() -> None:
    consumed = 0

    def source() -> Iterator[OperationRecord]:
        nonlocal consumed
        for number in range(1, 1_000_000):
            consumed += 1
            yield record(f"UA{number:08d}")

    found = find_account(source(), "ua00000003")
    assert found is not None and found.account_number == "UA00000003"
    assert consumed == 3


def test_first_accounts_unique_and_limited() -> None:
    records = [
        record("UA00000001"),
        record("UA00000001"),
        record("UA00000002"),
        record("UA00000003"),
    ]
    first = first_accounts(records, lambda r: True, 2)
    assert [r.account_number for r in first] == ["UA00000001", "UA00000002"]


# ---------- batching, aggregation, itertools ----------


def test_batched() -> None:
    assert list(batched(range(7), 3)) == [[0, 1, 2], [3, 4, 5], [6]]
    assert list(batched([], 3)) == []
    with pytest.raises(ValueError):
        list(batched(range(3), 0))


def test_dynamic_batches() -> None:
    weights = [Decimal(v) for v in (5, 6, 1, 10, 2)]
    assert list(batched_by_weight(weights, Decimal(10), lambda w: w)) == [
        [Decimal(5), Decimal(6)],
        [Decimal(1), Decimal(10)],
        [Decimal(2)],
    ]


def test_pipeline_aggregate_and_batches(csv_file: Path) -> None:
    balances: dict[str, Decimal] = {}
    stages: Counter[str] = Counter()
    totals = aggregate(
        build_pipeline(csv_file, balances=balances, stages=stages), balances
    )
    assert (totals.operations, totals.accepted, totals.rejected) == (4, 3, 1)
    assert totals.total_funds == Decimal("100.00") - 30 + Decimal("75.50") + 15000
    assert totals.total_funds == total_funds(balances)
    assert stages["valid"] == 4
    summaries = list(batch_summaries(build_pipeline(csv_file), 3))
    assert [s.size for s in summaries] == [3, 1]
    assert summaries[0].rejected == 1


def test_pipeline_filters(csv_file: Path) -> None:
    ops = list(build_pipeline(csv_file, client="melnyk"))
    assert [op.client for op in ops] == ["Taras Melnyk"]
    ops = list(build_pipeline(csv_file, min_balance=Decimal(1000)))
    assert [op.account_number for op in ops] == ["UA00000003"]


def test_itertools_helpers(csv_file: Path) -> None:
    net = list(running_net_change(build_pipeline(csv_file)))
    assert net[0] == 0 and net[-1] == Decimal("-30.00") + Decimal("25.50") - 5000
    assert list(repeated_operations(build_pipeline(csv_file))) == ["UA00000001"]
    assert len(list(until_first_rejection(build_pipeline(csv_file)))) == 1
    groups = group_operations(
        list(build_pipeline(csv_file)), key=lambda op: op.operation
    )
    assert {k: len(v) for k, v in groups.items()} == {"deposit": 1, "withdraw": 3}


def test_build_records_from_directory(tmp_path: Path) -> None:
    (tmp_path / "x").mkdir()
    (tmp_path / "1.csv").write_text(HEADER + "UA00000001,A,1.00,deposit,1.00\n")
    (tmp_path / "x" / "2.csv").write_text(HEADER + "UA00000002,B,1.00,deposit,1.00\n")
    assert len(list(build_records(tmp_path))) == 2


# ---------- export, generation, experiment ----------


def test_export(csv_file: Path, tmp_path: Path) -> None:
    out = tmp_path / "out" / "applied.csv"
    assert export_operations(build_pipeline(csv_file), out) == 4
    lines = out.read_text(encoding="utf-8").splitlines()
    assert lines[0].split(",") == list(AppliedOperation._fields)


def test_generate_and_eager_equals_lazy(tmp_path: Path) -> None:
    path = generate_operations_file(tmp_path / "gen.csv", 2_000, invalid_every=50)
    assert len(path.read_text(encoding="utf-8").splitlines()) == 2_001
    eager = process_eager(path)
    lazy = process_lazy(path)
    assert eager == lazy
    assert eager.operations == 2_000 - 2_000 // 50
    row = run_size(path, 2_000)
    assert row.same_result
    assert row.lazy_peak < row.eager_peak
