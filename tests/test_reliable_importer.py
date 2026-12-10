"""Tests for laboratory work 5: reliable import/export of bank operations."""

import csv
import gzip
import json
import logging
from collections.abc import Iterator
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pytest

from reliable_importer.config import (
    AppConfig,
    InputConfig,
    LoggingConfig,
    OutputConfig,
    ProcessingConfig,
    apply_env_overrides,
    load_config,
)
from reliable_importer.exceptions import (
    ApplicationError,
    ConfigurationError,
    DataError,
    DataExportError,
    DataImportError,
    DataValidationError,
    RecordValidationError,
)
from reliable_importer.exporters import (
    BankJSONEncoder,
    ErrorReportWriter,
    atomic_output,
    backup_path,
    export_records,
    temporary_path,
)
from reliable_importer.logging_config import SensitiveDataFilter
from reliable_importer.main import (
    EXIT_CONFIG_ERROR,
    EXIT_OK,
    EXIT_VALIDATION_ERROR,
    main,
)
from reliable_importer.models import BankRecord, Operation, mask_account, mask_client
from reliable_importer.readers import (
    CsvImporter,
    Importer,
    JsonImporter,
    JsonLinesImporter,
    YamlImporter,
    detect_format,
    get_importer,
)
from reliable_importer.services import ImportStatistics, import_records
from reliable_importer.utils import logged_operation, retry
from reliable_importer.validators import ValidationPolicy, parse_record

HEADER = "account_number,client,balance,operation,amount\n"
VALID_ROW = {
    "account_number": "UA00000001",
    "client": "Olena Kovalenko",
    "balance": "1000.00",
    "operation": "withdraw",
    "amount": "250.50",
}


def write_csv(path: Path, *rows: str) -> Path:
    path.write_text(HEADER + "".join(row + "\n" for row in rows), encoding="utf-8")
    return path


def make_record(amount: str = "10.00") -> BankRecord:
    return BankRecord(
        "UA00000001", "Olena", Decimal("100.00"), Operation.DEPOSIT, Decimal(amount)
    )


# ---------- exceptions and masking ----------


def test_exception_hierarchy() -> None:
    assert issubclass(ConfigurationError, ApplicationError)
    assert issubclass(DataImportError, DataError)
    assert issubclass(RecordValidationError, DataValidationError)
    assert issubclass(DataExportError, DataError)
    error = RecordValidationError("bad", line_number=7, field="amount")
    assert (error.line_number, error.field) == (7, "amount")
    assert str(error) == "line 7, field 'amount': bad"


def test_masking_hides_bank_details() -> None:
    assert mask_account("UA00001234") == "UA****1234"
    assert mask_client("Olena Kovalenko") == "O. K."
    record = logging.LogRecord(
        "x", logging.INFO, "", 0, "acc %s", ("UA12345678",), None
    )
    SensitiveDataFilter().filter(record)
    assert record.getMessage() == "acc UA****5678"


# ---------- validation ----------


def test_parse_valid_record() -> None:
    record = parse_record(VALID_ROW, line_number=2)
    assert record.balance == Decimal("1000.00")
    assert record.operation is Operation.WITHDRAW
    assert record.new_balance == Decimal("749.50")
    assert record.to_dict()["new_balance"] == Decimal("749.50")


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"account_number": "UA123"}, "account_number"),
        ({"client": "   "}, "client"),
        ({"client": "12345"}, "client"),
        ({"balance": "-1"}, "balance"),
        ({"balance": "NaN"}, "balance"),
        ({"balance": "10.001"}, "balance"),
        ({"operation": "transfer"}, "operation"),
        ({"amount": "0"}, "amount"),
        ({"amount": "abc"}, "amount"),
        ({"amount": "1e400"}, "amount"),
        ({"amount": "2000000"}, "amount"),
        ({"amount": "1000.01"}, "amount"),  # balance would become negative
    ],
)
def test_invalid_records(changes: dict[str, str], field: str) -> None:
    with pytest.raises(RecordValidationError) as info:
        parse_record({**VALID_ROW, **changes}, line_number=5)
    assert info.value.field == field
    assert info.value.line_number == 5


def test_exception_chaining_keeps_original_cause() -> None:
    with pytest.raises(RecordValidationError) as info:
        parse_record({**VALID_ROW, "amount": "wrong"}, line_number=3)
    assert isinstance(info.value.__cause__, InvalidOperation)


def test_policy_restricts_operations() -> None:
    policy = ValidationPolicy(allowed_operations=frozenset({Operation.DEPOSIT}))
    with pytest.raises(RecordValidationError, match="not allowed"):
        parse_record(VALID_ROW, line_number=2, policy=policy)


def test_case_and_spaces_are_normalized() -> None:
    row = {**VALID_ROW, "operation": " DEPOSIT ", "client": " Olena   Kovalenko "}
    record = parse_record(row, line_number=2)
    assert record.operation is Operation.DEPOSIT
    assert record.client == "Olena Kovalenko"


# ---------- readers ----------


def test_csv_reader_streams_numbered_rows(tmp_path: Path) -> None:
    path = write_csv(tmp_path / "a.csv", "UA00000001,A B,1,deposit,1")
    rows = CsvImporter().read(path)
    assert isinstance(rows, Iterator)
    line_number, row = next(rows)
    assert line_number == 2 and row["client"] == "A B"


def test_csv_reader_checks_header(tmp_path: Path) -> None:
    path = tmp_path / "bad.csv"
    path.write_text("account_number,client\nUA00000001,A\n", encoding="utf-8")
    with pytest.raises(DataImportError, match="missing columns"):
        list(CsvImporter().read(path))


def test_missing_input_file_is_chained(tmp_path: Path) -> None:
    with pytest.raises(DataImportError) as info:
        list(CsvImporter().read(tmp_path / "missing.csv"))
    assert isinstance(info.value.__cause__, FileNotFoundError)


def test_other_formats(tmp_path: Path) -> None:
    jsonl = tmp_path / "a.jsonl"
    jsonl.write_text(json.dumps(VALID_ROW) + "\n\n" + json.dumps(VALID_ROW) + "\n")
    assert [n for n, _ in JsonLinesImporter().read(jsonl)] == [1, 3]
    js = tmp_path / "a.json"
    js.write_text(json.dumps([VALID_ROW, VALID_ROW]))
    assert len(list(JsonImporter().read(js))) == 2
    yml = tmp_path / "a.yaml"
    yml.write_text("- account_number: UA00000001\n  client: A\n")
    assert next(YamlImporter().read(yml))[1]["client"] == "A"


def test_broken_json_lines(tmp_path: Path) -> None:
    path = tmp_path / "a.jsonl"
    path.write_text(json.dumps(VALID_ROW) + "\n{broken\n")
    with pytest.raises(DataImportError, match="line 2") as info:
        list(JsonLinesImporter().read(path))
    assert isinstance(info.value.__cause__, json.JSONDecodeError)


def test_format_detection(tmp_path: Path) -> None:
    assert detect_format(Path("x.csv")) == "csv"
    assert detect_format(Path("x.jsonl.gz")) == "jsonl"
    assert detect_format(Path("x.txt"), "csv") == "csv"
    assert isinstance(get_importer(Path("x.yml")), Importer)
    with pytest.raises(DataImportError):
        detect_format(Path("x.txt"))


def test_gzip_input(tmp_path: Path) -> None:
    path = tmp_path / "a.csv.gz"
    with gzip.open(path, "wt", encoding="utf-8") as file:
        file.write(HEADER + "UA00000001,A B,1,deposit,1\n")
    assert len(list(get_importer(path).read(path))) == 1


# ---------- strict / tolerant import ----------


def test_tolerant_mode_counts_and_skips(tmp_path: Path) -> None:
    path = write_csv(
        tmp_path / "a.csv",
        "UA00000001,A B,100,deposit,10",
        "UA1,A B,100,deposit,10",
        "UA00000002,C D,100,withdraw,500",
        "UA00000003,E F,100,withdraw,40",
    )
    stats = ImportStatistics()
    seen: list[int | None] = []
    records = list(
        import_records(
            path,
            skip_invalid=True,
            statistics=stats,
            on_error=lambda row, error: seen.append(error.line_number),
        )
    )
    assert len(records) == 2
    assert (stats.total, stats.valid, stats.invalid) == (4, 2, 2)
    assert seen == [3, 4]
    assert stats.turnover == {"deposit": Decimal("10.00"), "withdraw": Decimal("40.00")}


def test_strict_mode_stops_at_first_error(tmp_path: Path) -> None:
    path = write_csv(
        tmp_path / "a.csv",
        "UA00000001,A B,100,deposit,10",
        "UA1,A B,100,deposit,10",
        "UA00000003,E F,100,withdraw,40",
    )
    stats = ImportStatistics()
    records = import_records(path, skip_invalid=False, statistics=stats)
    assert next(records).account_number == "UA00000001"
    with pytest.raises(RecordValidationError):
        next(records)
    assert (stats.total, stats.invalid) == (2, 1)


# ---------- export ----------


def test_json_export_and_decimal_encoder(tmp_path: Path) -> None:
    path = tmp_path / "out" / "a.json"
    count = export_records([make_record(), make_record("5.50")], path)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert count == 2 and data[1]["amount"] == "5.50"
    assert json.dumps(Decimal("1.10"), cls=BankJSONEncoder) == '"1.10"'
    assert export_records([], tmp_path / "empty.json") == 0
    assert json.loads((tmp_path / "empty.json").read_text()) == []


def test_jsonl_and_gzip_export(tmp_path: Path) -> None:
    path = tmp_path / "a.jsonl.gz"
    assert export_records([make_record()] * 3, path) == 3
    with gzip.open(path, "rt", encoding="utf-8") as file:
        assert len(file.readlines()) == 3


def test_atomic_export_keeps_previous_output(tmp_path: Path) -> None:
    path = tmp_path / "a.json"
    export_records([make_record()], path)
    previous = path.read_text(encoding="utf-8")

    def failing() -> Iterator[BankRecord]:
        yield make_record()
        raise RecordValidationError("broken", line_number=9)

    with pytest.raises(RecordValidationError):
        export_records(failing(), path)
    assert path.read_text(encoding="utf-8") == previous
    assert not temporary_path(path).exists()


def test_backup_of_existing_output(tmp_path: Path) -> None:
    path = tmp_path / "a.json"
    export_records([make_record()], path)
    export_records([make_record(), make_record()], path, backup=True)
    assert len(json.loads(backup_path(path).read_text())) == 1
    assert len(json.loads(path.read_text())) == 2


def test_os_error_becomes_export_error(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("x")
    with pytest.raises(DataExportError) as info, atomic_output(blocker / "a.json"):
        pass
    assert isinstance(info.value.__cause__, OSError)


def test_error_report_is_masked(tmp_path: Path) -> None:
    path = tmp_path / "errors.csv"
    with ErrorReportWriter(path) as report:
        report(
            {"account_number": "UA00001234", "client": "Olena Kovalenko"},
            RecordValidationError("bad", line_number=4, field="amount"),
        )
    with path.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    assert rows[0]["account_number"] == "UA****1234"
    assert rows[0]["client"] == "O. K."
    assert report.count == 1


# ---------- configuration ----------

CONFIG = """
schema_version: 1
input: {path: data.csv}
output: {path: out/result.json, errors_path: out/errors.csv,
         summary_path: out/summary.json}
processing: {skip_invalid: true, max_amount: 5000}
logging: {level: info, path: logs/app.log}
"""


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    write_csv(
        tmp_path / "data.csv",
        "UA00000001,A B,100,deposit,10",
        "UA1,A B,100,deposit,10",
    )
    (tmp_path / "config.yaml").write_text(CONFIG, encoding="utf-8")
    return tmp_path


def test_load_config(project: Path) -> None:
    config = load_config(project / "config.yaml", environ={})
    assert config.processing.max_amount == Decimal("5000.00")
    assert config.logging.level == "INFO"
    assert config.output.errors_path == Path("out/errors.csv")


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("input: [unclosed", "Invalid YAML"),
        ("output: {path: a.json}", "Missing required section 'input'"),
        ("input: {}\noutput: {path: a.json}", "Missing required key"),
        (CONFIG.replace("5000", "5000000"), "max_amount"),
        (CONFIG.replace("data.csv", "missing.csv"), "Input file not found"),
        (CONFIG.replace("schema_version: 1", "schema_version: 2"), "schema_version"),
        (CONFIG + "\n", None),
    ],
)
def test_configuration_errors(project: Path, text: str, message: str | None) -> None:
    (project / "config.yaml").write_text(text, encoding="utf-8")
    if message is None:
        load_config(project / "config.yaml", environ={})
        return
    with pytest.raises(ConfigurationError, match=message):
        load_config(project / "config.yaml", environ={})


def test_missing_config_file(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError) as info:
        load_config(tmp_path / "nope.yaml")
    assert isinstance(info.value.__cause__, FileNotFoundError)


def test_environment_override() -> None:
    config = AppConfig(
        InputConfig(Path("a.csv")),
        OutputConfig(Path("b.json")),
        ProcessingConfig(),
        LoggingConfig(),
    )
    changed = apply_env_overrides(
        config,
        {"BANK_IMPORTER_SKIP_INVALID": "false", "BANK_IMPORTER_LOG_LEVEL": "debug"},
    )
    assert changed.processing.skip_invalid is False
    assert changed.logging.level == "DEBUG"
    with pytest.raises(ConfigurationError):
        apply_env_overrides(config, {"BANK_IMPORTER_SKIP_INVALID": "maybe"})


# ---------- helpers and entry point ----------


def test_retry_repeats_transient_errors() -> None:
    calls = []

    def flaky() -> str:
        calls.append(1)
        if len(calls) < 3:
            raise PermissionError("locked")
        return "ok"

    assert retry(flaky, delay=0) == "ok" and len(calls) == 3
    with pytest.raises(FileNotFoundError):
        retry(lambda: (_ for _ in ()).throw(FileNotFoundError()), delay=0)


def test_logged_operation(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO), logged_operation("Demo"):
        pass
    assert "Demo finished" in caplog.text


def test_main_tolerant_and_strict(project: Path) -> None:
    assert main(["--config", "config.yaml"]) == EXIT_OK
    summary = json.loads((project / "out" / "summary.json").read_text())
    assert summary["statistics"]["invalid"] == 1
    assert (project / "logs" / "app.log").exists()
    first = (project / "out" / "result.json").read_text()
    assert main(["--config", "config.yaml", "--strict"]) == EXIT_VALIDATION_ERROR
    assert (project / "out" / "result.json").read_text() == first
    assert "UA00000001" not in (project / "logs" / "app.log").read_text()


def test_main_missing_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    assert main([]) == EXIT_CONFIG_ERROR
