"""Serialization of records with atomic replacement of the output file."""

import csv
import json
import logging
import os
import shutil
from collections.abc import Iterable, Iterator, Mapping
from contextlib import AbstractContextManager, contextmanager
from decimal import Decimal
from pathlib import Path
from types import TracebackType
from typing import IO, Protocol, Self

from reliable_importer.exceptions import DataExportError, RecordValidationError
from reliable_importer.models import BankRecord, mask_account, mask_client
from reliable_importer.utils import data_suffix, is_gzip, open_text

logger = logging.getLogger(__name__)


class BankJSONEncoder(json.JSONEncoder):
    """Decimal is written as a string ("1500.00") so no cent is lost to float."""

    def default(self, o: object) -> object:
        if isinstance(o, Decimal):
            return str(o)
        return super().default(o)


class Exporter(Protocol):
    def write(self, records: Iterable[BankRecord], file: IO[str]) -> int: ...


class JsonArrayExporter:
    """A JSON array written element by element (records are never collected)."""

    def write(self, records: Iterable[BankRecord], file: IO[str]) -> int:
        count = 0
        file.write("[")
        for record in records:
            file.write(",\n  " if count else "\n  ")
            json.dump(record.to_dict(), file, cls=BankJSONEncoder, ensure_ascii=False)
            count += 1
        file.write("\n]\n" if count else "]\n")
        return count


class JsonLinesExporter:
    """One JSON object per line."""

    def write(self, records: Iterable[BankRecord], file: IO[str]) -> int:
        count = 0
        for record in records:
            file.write(
                json.dumps(record.to_dict(), cls=BankJSONEncoder, ensure_ascii=False)
            )
            file.write("\n")
            count += 1
        return count


EXPORTERS: dict[str, type[Exporter]] = {
    "json": JsonArrayExporter,
    "jsonl": JsonLinesExporter,
}


def temporary_path(path: Path) -> Path:
    return path.with_name(path.name + ".tmp")


def backup_path(path: Path) -> Path:
    return path.with_name(path.name + ".bak")


@contextmanager
def atomic_output(
    path: Path, *, backup: bool = False, newline: str | None = None
) -> Iterator[IO[str]]:
    """Transaction-like write: everything goes to <name>.tmp first.

    success  -> (optional copy of the old file to <name>.bak) -> replace
    any error -> the .tmp file is deleted, the previous output stays untouched
    """
    temporary = temporary_path(path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        file = open_text(temporary, "w", newline=newline, compress=is_gzip(path))
    except OSError as error:
        raise DataExportError(f"Cannot create output file {path}") from error
    try:
        with file:
            yield file
            file.flush()
            os.fsync(file.fileno())
        if backup and path.exists():
            shutil.copy2(path, backup_path(path))
        temporary.replace(path)
    except BaseException as error:
        temporary.unlink(missing_ok=True)
        logger.debug("Removed temporary file %s", temporary.name)
        if isinstance(error, OSError):
            raise DataExportError(f"Cannot write output file {path}") from error
        raise


def detect_output_format(path: Path, declared: str = "auto") -> str:
    if declared != "auto":
        return declared
    suffix = data_suffix(path)
    if suffix == ".jsonl":
        return "jsonl"
    if suffix == ".json":
        return "json"
    raise DataExportError(f"Cannot detect output format of {path.name}")


def export_records(
    records: Iterable[BankRecord],
    path: Path,
    *,
    output_format: str = "auto",
    backup: bool = False,
) -> int:
    """Stream records into the output file atomically; return how many were written."""
    exporter = EXPORTERS[detect_output_format(path, output_format)]()
    with atomic_output(path, backup=backup) as file:
        return exporter.write(records, file)


def atomic_write_text(path: Path, text: str) -> None:
    with atomic_output(path) as file:
        file.write(text)


def write_summary(path: Path, summary: Mapping[str, object]) -> None:
    text = json.dumps(summary, cls=BankJSONEncoder, ensure_ascii=False, indent=2)
    atomic_write_text(path, text + "\n")


class ErrorReportWriter:
    """Class-based context manager that collects invalid rows into a CSV report.

    Bank details are masked in the report as well as in the log.
    """

    FIELDS = ("line_number", "field", "message", "account_number", "client")

    def __init__(self, path: Path | None) -> None:
        self.path = path
        self.count = 0
        self._context: AbstractContextManager[IO[str]] | None = None
        self._writer: csv.DictWriter[str] | None = None

    def __enter__(self) -> Self:
        if self.path is not None:
            self._context = atomic_output(self.path, newline="")
            file = self._context.__enter__()
            self._writer = csv.DictWriter(file, fieldnames=self.FIELDS)
            self._writer.writeheader()
        return self

    def __call__(self, row: Mapping[str, object], error: RecordValidationError) -> None:
        self.count += 1
        if self._writer is None:
            return
        account = str(row.get("account_number") or "")
        client = str(row.get("client") or "")
        self._writer.writerow(
            {
                "line_number": error.line_number,
                "field": error.field or "",
                "message": error.message,
                "account_number": mask_account(account) if account else "",
                "client": mask_client(client) if client else "",
            }
        )

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        if self._context is not None:
            # The report is kept even when the import itself failed:
            # it explains which record stopped a strict run.
            self._context.__exit__(None, None, None)
        # returning None (falsy) never suppresses the original exception
