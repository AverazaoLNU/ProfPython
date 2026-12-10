"""Importer of lab 5 in isolation: validation boundaries, readers, configuration."""

from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from reliable_importer import utils
from reliable_importer.config import load_config
from reliable_importer.exceptions import (
    ConfigurationError,
    DataImportError,
    RecordValidationError,
)
from reliable_importer.models import Operation
from reliable_importer.readers import CsvImporter, get_importer
from reliable_importer.validators import ValidationPolicy, parse_record
from tests.support import FileFactory

ROW = {
    "account_number": "UA00000001",
    "client": "Olena Kovalenko",
    "balance": "1000.00",
    "operation": "withdraw",
    "amount": "100.00",
}


def row(**changes: str) -> dict[str, str]:
    return {**ROW, **changes}


# ---------- boundaries of amount and balance ----------


@pytest.mark.parametrize(
    ("amount", "valid"),
    [
        ("0.00", False),
        ("0.01", True),
        ("1000000.00", True),
        ("1000000.01", False),
    ],
    ids=["zero", "min", "max-limit", "above-limit"],
)
def test_deposit_amount_boundaries(amount: str, valid: bool) -> None:
    data = row(operation="deposit", amount=amount)

    if valid:
        assert parse_record(data, line_number=2).amount == Decimal(amount)
    else:
        with pytest.raises(RecordValidationError) as info:
            parse_record(data, line_number=2)
        assert info.value.field == "amount"


@pytest.mark.parametrize(
    ("amount", "new_balance"),
    [("999.99", "0.01"), ("1000.00", "0.00")],
    ids=["leaves-one-cent", "empties-account"],
)
def test_withdrawal_up_to_whole_balance_is_valid(amount: str, new_balance: str) -> None:
    record = parse_record(row(amount=amount), line_number=2)

    assert record.new_balance == Decimal(new_balance)


def test_withdrawal_above_balance_is_invalid() -> None:
    with pytest.raises(RecordValidationError, match="negative"):
        parse_record(row(amount="1000.01"), line_number=7)


@pytest.mark.parametrize(
    ("balance", "valid"),
    [("-0.01", False), ("0.00", True)],
    ids=["below-zero", "zero"],
)
def test_balance_boundary(balance: str, valid: bool) -> None:
    data = row(balance=balance, operation="deposit")
    if valid:
        assert parse_record(data, line_number=2).balance == Decimal("0.00")
    else:
        with pytest.raises(RecordValidationError, match="balance"):
            parse_record(data, line_number=2)


# ---------- malformed records ----------


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"account_number": "UA0000001"}, "account_number"),
        ({"client": ""}, "client"),
        ({"balance": "1 000"}, "balance"),
        ({"operation": "transfer"}, "operation"),
        ({"amount": "12.345"}, "amount"),
        ({"amount": ""}, "amount"),
    ],
    ids=[
        "short-number",
        "no-client",
        "space-in-number",
        "bad-operation",
        "3-decimals",
        "missing",
    ],
)
def test_malformed_record_reports_field_and_line(
    changes: dict[str, str], field: str
) -> None:
    with pytest.raises(RecordValidationError) as info:
        parse_record(row(**changes), line_number=11)

    assert (info.value.field, info.value.line_number) == (field, 11)
    assert str(info.value).startswith("line 11")


def test_row_with_extra_column_is_malformed(write_csv: FileFactory) -> None:
    path = write_csv("UA00000001,Olena,10,deposit,5,EXTRA")
    ((_, raw),) = CsvImporter().read(path)

    with pytest.raises(RecordValidationError, match="extra values"):
        parse_record(raw, line_number=2)


def test_number_error_keeps_original_cause() -> None:
    with pytest.raises(RecordValidationError) as info:
        parse_record(row(amount="ten"), line_number=3)

    assert type(info.value.__cause__).__name__ == "InvalidOperation"


# ---------- configuration: allowed operations and currency ----------


def test_policy_allows_only_configured_operations() -> None:
    policy = ValidationPolicy(allowed_operations=frozenset({Operation.DEPOSIT}))

    assert parse_record(row(operation="deposit"), line_number=2, policy=policy)
    with pytest.raises(RecordValidationError, match="not allowed by configuration"):
        parse_record(row(), line_number=2, policy=policy)


def test_currency_from_policy_is_written_to_record() -> None:
    record = parse_record(row(), line_number=2, policy=ValidationPolicy(currency="EUR"))

    assert record.to_dict()["currency"] == "EUR"


def test_config_reads_operations_and_currency(
    write_config: FileFactory, write_csv: FileFactory
) -> None:
    write_csv()
    path = write_config(operations="[deposit]", currency="usd")

    config = load_config(path)

    assert config.processing.allowed_operations == frozenset({Operation.DEPOSIT})
    assert config.processing.currency == "USD"


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"currency": "GBP"}, "Unsupported currency"),
        ({"operations": "[deposit, transfer]"}, "Invalid configuration value"),
        ({"operations": "[]"}, "must not be empty"),
    ],
    ids=["currency", "unknown-operation", "no-operations"],
)
def test_invalid_operations_or_currency_in_config(
    write_config: FileFactory,
    write_csv: FileFactory,
    kwargs: dict[str, str],
    message: str,
) -> None:
    write_csv()

    with pytest.raises(ConfigurationError, match=message):
        load_config(write_config(**kwargs))


def test_environment_variables_override_file(
    write_config: FileFactory, write_csv: FileFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_csv()
    monkeypatch.setenv("BANK_IMPORTER_CURRENCY", "eur")
    monkeypatch.setenv("BANK_IMPORTER_SKIP_INVALID", "false")

    config = load_config(write_config())

    assert config.processing.currency == "EUR"
    assert config.processing.skip_invalid is False


def test_removed_environment_variable_falls_back_to_file(
    write_config: FileFactory, write_csv: FileFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_csv()
    monkeypatch.setenv("BANK_IMPORTER_CURRENCY", "EUR")
    monkeypatch.delenv("BANK_IMPORTER_CURRENCY")

    assert load_config(write_config()).processing.currency == "UAH"


def test_wrong_currency_in_environment_is_a_configuration_error(
    write_config: FileFactory, write_csv: FileFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_csv()
    monkeypatch.setenv("BANK_IMPORTER_CURRENCY", "BTC")

    with pytest.raises(ConfigurationError, match="BTC"):
        load_config(write_config())


# ---------- readers: files and retry ----------


def test_csv_saved_by_excel_with_bom_is_read(tmp_path: Path) -> None:
    """Excel on Windows saves 'CSV UTF-8' with a byte order mark."""
    path = tmp_path / "excel.csv"
    path.write_bytes(
        "﻿account_number,client,balance,operation,amount\n"
        "UA00000001,Олена Коваленко,10.00,deposit,5.00\n".encode()
    )

    rows = list(CsvImporter().read(path))

    assert rows[0][1]["account_number"] == "UA00000001"
    assert rows[0][1]["client"] == "Олена Коваленко"


def test_missing_input_file(tmp_path: Path) -> None:
    with pytest.raises(DataImportError, match="Cannot read input file") as info:
        list(CsvImporter().read(tmp_path / "nope.csv"))

    assert isinstance(info.value.__cause__, FileNotFoundError)


def test_locked_file_is_retried(
    monkeypatch: pytest.MonkeyPatch, write_csv: FileFactory
) -> None:
    """monkeypatch replaces open_text where the reader uses it: the first two
    attempts fail as if Excel kept the file open."""
    path = write_csv("UA00000001,Olena,10,deposit,5")
    real_open = utils.open_text
    opener = Mock(
        side_effect=[
            PermissionError("locked"),
            PermissionError("locked"),
            real_open(path, "r", newline=""),
        ]
    )
    monkeypatch.setattr("reliable_importer.readers.open_text", opener)

    with patch("reliable_importer.utils.time.sleep") as sleep:  # no real waiting
        rows = list(CsvImporter().read(path))

    assert len(rows) == 1
    assert opener.call_count == 3
    assert sleep.call_count == 2


def test_file_locked_for_too_long_becomes_import_error(
    monkeypatch: pytest.MonkeyPatch, write_csv: FileFactory
) -> None:
    path = write_csv()
    monkeypatch.setattr(
        "reliable_importer.readers.open_text",
        Mock(side_effect=PermissionError("locked")),
    )
    monkeypatch.setattr("reliable_importer.utils.time.sleep", lambda seconds: None)

    with pytest.raises(DataImportError) as info:
        list(CsvImporter().read(path))

    assert isinstance(info.value.__cause__, PermissionError)


@pytest.mark.parametrize(
    ("name", "content", "message"),
    [
        ("bad.csv", b"account_number,client\n\xff\xfe\n", "not valid UTF-8"),
        ("empty.csv", b"", "empty or has no header"),
        ("bad.json", b'[{"account_number": ', "Invalid JSON document"),
        ("object.json", b'{"account_number": "UA00000001"}', "must be a list"),
        ("items.json", b"[1, 2]", "item 1 is not an object"),
        ("bad.jsonl", b'{"a": 1}\n[1]\n', "item 2 is not an object"),
        ("bad.yaml", b"- account_number: [unclosed\n", "Invalid YAML document"),
        ("latin.yaml", b"- client: \xff\n", "not valid UTF-8"),
    ],
    ids=[
        "csv-encoding",
        "csv-empty",
        "json-syntax",
        "json-object",
        "json-items",
        "jsonl-item",
        "yaml-syntax",
        "yaml-encoding",
    ],
)
def test_broken_input_files_become_import_errors(
    tmp_path: Path, name: str, content: bytes, message: str
) -> None:
    path = tmp_path / name
    path.write_bytes(content)

    with pytest.raises(DataImportError, match=message):
        list(get_importer(path).read(path))


IN = "input: {path: accounts.csv}"
OUT = "output: {path: out/a.json}"


@pytest.mark.parametrize(
    ("yaml_text", "message"),
    [
        (f"input: {{path: accounts.csv, format: xml}}\n{OUT}", "Unknown input format"),
        (f"{IN}\noutput: {{path: out/a.json, format: xml}}", "Unknown output format"),
        (f"{IN}\n{OUT}\nprocessing: {{min_balance: -1}}", "min_balance must not"),
        (f"{IN}\n{OUT}\nlogging: {{level: VERBOSE}}", "Unknown log level"),
        (f"{IN}\n{OUT}\nlogging: {{max_bytes: 0}}", "Invalid log rotation"),
        (f"{IN}\n{OUT}\nprocessing: {{max_amount: ten}}", "must be a number"),
        (f"{IN}\noutput: [out/a.json]", "Section 'output' must be a mapping"),
        ("- just\n- a list", "root must be a mapping"),
    ],
    ids=[
        "input-format",
        "output-format",
        "min-balance",
        "log-level",
        "rotation",
        "amount-text",
        "section-type",
        "root-type",
    ],
)
def test_config_values_are_validated(
    write_csv: FileFactory, project_dir: Path, yaml_text: str, message: str
) -> None:
    """Paths found by the coverage report: the remaining checks of the loader."""
    write_csv()
    path = project_dir / "config.yaml"
    path.write_text(yaml_text, encoding="utf-8")

    with pytest.raises(ConfigurationError, match=message):
        load_config(path)


def test_output_path_that_is_a_directory_is_rejected(
    write_csv: FileFactory, write_config: FileFactory, project_dir: Path
) -> None:
    write_csv()
    (project_dir / "out" / "accounts.json").mkdir(parents=True)

    with pytest.raises(ConfigurationError, match="Output path is a directory"):
        load_config(write_config())


def test_paths_and_tolerant_mode_from_environment(
    write_csv: FileFactory,
    write_config: FileFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    write_csv(name="other.csv")
    write_csv()
    monkeypatch.setenv("BANK_IMPORTER_INPUT", "other.csv")
    monkeypatch.setenv("BANK_IMPORTER_OUTPUT", "elsewhere/result.jsonl")
    monkeypatch.setenv("BANK_IMPORTER_SKIP_INVALID", "yes")

    config = load_config(write_config(skip_invalid=False))

    assert config.input.path == Path("other.csv")
    assert config.output.path == Path("elsewhere/result.jsonl")
    assert config.processing.skip_invalid is True
