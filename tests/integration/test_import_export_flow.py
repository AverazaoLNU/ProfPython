"""CSV -> validation -> JSON through the real entry point and real files."""

import json
from pathlib import Path

import pytest

from reliable_importer.exceptions import DataExportError
from reliable_importer.exporters import export_records
from reliable_importer.main import EXIT_DATA_ERROR, EXIT_OK, EXIT_VALIDATION_ERROR, main
from reliable_importer.models import BankRecord
from reliable_importer.services import ImportStatistics, import_records
from tests.support import FileFactory

pytestmark = pytest.mark.integration

ROWS = (
    "UA00000001,Olena Kovalenko,12500.00,deposit,1500.00",
    "UA0000002,Taras Melnyk,850.50,withdraw,300.00",
    "UA00000003,Iryna Bondar,100.00,withdraw,100.00",
    "UA00000004,Andrii Shevchuk,50.00,withdraw,50.01",
)


def read_json(path: Path) -> list[dict[str, str]]:
    data: list[dict[str, str]] = json.loads(path.read_text(encoding="utf-8"))
    return data


def test_tolerant_import_exports_valid_records(
    write_csv: FileFactory, write_config: FileFactory, project_dir: Path
) -> None:
    write_csv(*ROWS)
    write_config(currency="EUR")

    assert main([]) == EXIT_OK

    exported = read_json(project_dir / "out" / "accounts.json")
    assert [r["account_number"] for r in exported] == ["UA00000001", "UA00000003"]
    assert exported[0] == {
        "account_number": "UA00000001",
        "client": "Olena Kovalenko",
        "balance": "12500.00",
        "operation": "deposit",
        "amount": "1500.00",
        "new_balance": "14000.00",
        "currency": "EUR",
    }
    summary = json.loads((project_dir / "out" / "summary.json").read_text("utf-8"))
    assert summary["statistics"]["valid"] == 2
    assert summary["statistics"]["invalid"] == 2
    errors = (project_dir / "out" / "errors.csv").read_text("utf-8").splitlines()
    assert errors[1].startswith("3,account_number,")
    assert errors[2].startswith("5,amount,withdrawal would make the balance negative")


def test_strict_import_stops_and_keeps_previous_output(
    write_csv: FileFactory, write_config: FileFactory, project_dir: Path
) -> None:
    write_csv(*ROWS)
    write_config()
    assert main([]) == EXIT_OK
    before = (project_dir / "out" / "accounts.json").read_bytes()

    assert main(["--strict"]) == EXIT_VALIDATION_ERROR

    assert (project_dir / "out" / "accounts.json").read_bytes() == before


def test_log_contains_no_account_numbers_or_names(
    write_csv: FileFactory, write_config: FileFactory, project_dir: Path
) -> None:
    write_csv(*ROWS)
    write_config()

    main([])

    log = (project_dir / "logs" / "importer.log").read_text("utf-8")
    assert "Invalid record skipped" in log
    for secret in ("UA00000001", "UA00000004", "Kovalenko", "Shevchuk"):
        assert secret not in log


def test_failure_during_replace_leaves_old_output_and_no_tmp(
    write_csv: FileFactory, project_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Failure injection: the disk refuses the final rename."""
    source = write_csv(*ROWS)
    output = project_dir / "out" / "accounts.json"
    records = import_records(source, skip_invalid=True, statistics=ImportStatistics())
    export_records(records, output)
    before = output.read_bytes()

    def broken_replace(self: Path, target: Path) -> Path:
        raise PermissionError("output is opened in another program")

    monkeypatch.setattr(Path, "replace", broken_replace)
    records = import_records(source, skip_invalid=True, statistics=ImportStatistics())

    with pytest.raises(DataExportError) as info:
        export_records(records, output)

    assert isinstance(info.value.__cause__, PermissionError)
    assert output.read_bytes() == before
    # the project_dir fixture checks in teardown that no *.tmp file is left


def test_unwritable_output_gives_data_error_exit_code(
    write_csv: FileFactory, write_config: FileFactory, project_dir: Path
) -> None:
    write_csv(*ROWS)
    write_config()
    (project_dir / "out").write_text("a file where a folder is expected")

    assert main([]) == EXIT_DATA_ERROR


def test_exported_json_can_be_imported_again(
    write_csv: FileFactory, project_dir: Path
) -> None:
    """Round trip: our own JSON output is valid input for the JSON importer."""
    source = write_csv(*ROWS)
    first = project_dir / "first.json"
    export_records(
        import_records(source, skip_invalid=True, statistics=ImportStatistics()), first
    )

    again: list[BankRecord] = list(
        import_records(first, skip_invalid=False, statistics=ImportStatistics())
    )

    assert [r.account_number for r in again] == ["UA00000001", "UA00000003"]
