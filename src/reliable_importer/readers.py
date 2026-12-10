"""Streaming readers for CSV, JSON Lines, JSON and YAML input.

Every importer yields (line_number, row) pairs one by one, so the caller
can report the position of an invalid record.
"""

import csv
import json
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Protocol, TypeAlias, runtime_checkable

import yaml

from reliable_importer.exceptions import DataImportError
from reliable_importer.models import INPUT_FIELDS
from reliable_importer.utils import data_suffix, open_text, retry

RawRow: TypeAlias = Mapping[str, object]
NumberedRow: TypeAlias = tuple[int, RawRow]


@runtime_checkable
class Importer(Protocol):
    """Common interface of all input formats."""

    def read(self, path: Path) -> Iterator[NumberedRow]: ...


class CsvImporter:
    """csv.DictReader over an open file: one row in memory at a time."""

    def __init__(self, required_fields: tuple[str, ...] = INPUT_FIELDS) -> None:
        self.required_fields = required_fields

    def read(self, path: Path) -> Iterator[NumberedRow]:
        try:
            with retry(lambda: open_text(path, "r", newline="")) as file:
                reader = csv.DictReader(file)
                self._check_header(reader.fieldnames, path)
                yield from enumerate(reader, start=2)
        except csv.Error as error:
            raise DataImportError(f"Malformed CSV in {path.name}") from error
        except UnicodeDecodeError as error:
            raise DataImportError(f"{path.name} is not valid UTF-8") from error
        except OSError as error:
            raise DataImportError(f"Cannot read input file: {path}") from error

    def _check_header(self, fieldnames: Sequence[str] | None, path: Path) -> None:
        if not fieldnames:
            raise DataImportError(f"{path.name} is empty or has no header")
        missing = [name for name in self.required_fields if name not in fieldnames]
        if missing:
            raise DataImportError(f"{path.name}: missing columns {', '.join(missing)}")


class JsonLinesImporter:
    """One JSON object per line: the streaming JSON format."""

    def read(self, path: Path) -> Iterator[NumberedRow]:
        try:
            with retry(lambda: open_text(path, "r")) as file:
                for line_number, line in enumerate(file, start=1):
                    if not line.strip():
                        continue
                    try:
                        value = json.loads(line)
                    except json.JSONDecodeError as error:
                        raise DataImportError(
                            f"Invalid JSON at line {line_number} of {path.name}"
                        ) from error
                    yield line_number, _as_mapping(value, line_number, path)
        except UnicodeDecodeError as error:
            raise DataImportError(f"{path.name} is not valid UTF-8") from error
        except OSError as error:
            raise DataImportError(f"Cannot read input file: {path}") from error


class JsonImporter:
    """JSON array of objects. The standard library parses the whole document,
    so this format is for small files; large data should use JSON Lines."""

    def read(self, path: Path) -> Iterator[NumberedRow]:
        try:
            with retry(lambda: open_text(path, "r")) as file:
                document = json.load(file)
        except json.JSONDecodeError as error:
            raise DataImportError(f"Invalid JSON document {path.name}") from error
        except UnicodeDecodeError as error:
            raise DataImportError(f"{path.name} is not valid UTF-8") from error
        except OSError as error:
            raise DataImportError(f"Cannot read input file: {path}") from error
        yield from _numbered_items(document, path)


class YamlImporter:
    """YAML list of mappings, parsed only with yaml.safe_load."""

    def read(self, path: Path) -> Iterator[NumberedRow]:
        try:
            with retry(lambda: open_text(path, "r")) as file:
                document = yaml.safe_load(file)
        except yaml.YAMLError as error:
            raise DataImportError(f"Invalid YAML document {path.name}") from error
        except UnicodeDecodeError as error:
            raise DataImportError(f"{path.name} is not valid UTF-8") from error
        except OSError as error:
            raise DataImportError(f"Cannot read input file: {path}") from error
        yield from _numbered_items(document, path)


def _as_mapping(value: object, position: int, path: Path) -> RawRow:
    if not isinstance(value, Mapping):
        raise DataImportError(f"{path.name}: item {position} is not an object")
    return value


def _numbered_items(document: object, path: Path) -> Iterator[NumberedRow]:
    if not isinstance(document, list):
        raise DataImportError(f"{path.name}: top level must be a list of records")
    for position, item in enumerate(document, start=1):
        yield position, _as_mapping(item, position, path)


IMPORTERS: dict[str, type[Importer]] = {
    "csv": CsvImporter,
    "jsonl": JsonLinesImporter,
    "json": JsonImporter,
    "yaml": YamlImporter,
}
SUFFIX_FORMATS = {
    ".csv": "csv",
    ".jsonl": "jsonl",
    ".json": "json",
    ".yaml": "yaml",
    ".yml": "yaml",
}


def detect_format(path: Path, declared: str = "auto") -> str:
    """Use the declared format, or choose one from the extension."""
    if declared != "auto":
        return declared
    try:
        return SUFFIX_FORMATS[data_suffix(path)]
    except KeyError:
        raise DataImportError(
            f"Cannot detect input format of {path.name}; set input.format"
        ) from None


def get_importer(path: Path, declared: str = "auto") -> Importer:
    return IMPORTERS[detect_format(path, declared)]()
