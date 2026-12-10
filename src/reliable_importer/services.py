"""Streaming import with strict or tolerant handling of invalid records."""

import logging
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from reliable_importer.exceptions import RecordValidationError
from reliable_importer.models import BankRecord, Operation
from reliable_importer.readers import Importer, RawRow, get_importer
from reliable_importer.validators import ValidationPolicy, parse_record

logger = logging.getLogger(__name__)

ErrorHandler = Callable[[RawRow, RecordValidationError], None]


@dataclass
class ImportStatistics:
    total: int = 0
    valid: int = 0
    invalid: int = 0
    exported: int = 0
    errors_by_field: Counter[str] = field(default_factory=Counter)
    turnover: dict[str, Decimal] = field(
        default_factory=lambda: {op.value: Decimal("0.00") for op in Operation}
    )

    def register_valid(self, record: BankRecord) -> None:
        self.valid += 1
        self.turnover[record.operation.value] += record.amount

    def register_invalid(self, error: RecordValidationError) -> None:
        self.invalid += 1
        self.errors_by_field[error.field or "row"] += 1

    def to_dict(self) -> dict[str, object]:
        return {
            "total": self.total,
            "valid": self.valid,
            "invalid": self.invalid,
            "exported": self.exported,
            "errors_by_field": dict(self.errors_by_field.most_common()),
            "turnover": {name: str(value) for name, value in self.turnover.items()},
        }


def import_records(
    path: Path,
    *,
    skip_invalid: bool,
    statistics: ImportStatistics,
    policy: ValidationPolicy | None = None,
    importer: Importer | None = None,
    on_error: ErrorHandler | None = None,
    progress_every: int = 100_000,
) -> Iterator[BankRecord]:
    """Yield valid records one by one.

    tolerant mode (skip_invalid=True): log the invalid record, count it, continue;
    strict mode (skip_invalid=False): the first invalid record stops the import.
    """
    importer = importer or get_importer(path)
    policy = policy or ValidationPolicy()
    for line_number, row in importer.read(path):
        statistics.total += 1
        if progress_every and statistics.total % progress_every == 0:
            logger.info(
                "Progress: %d records read, %d invalid",
                statistics.total,
                statistics.invalid,
            )
        try:
            record = parse_record(row, line_number=line_number, policy=policy)
        except RecordValidationError as error:
            statistics.register_invalid(error)
            if on_error is not None:
                on_error(row, error)
            if not skip_invalid:
                logger.error("Strict mode: import stopped at %s", error)
                raise
            logger.warning("Invalid record skipped: %s", error)
            continue
        statistics.register_valid(record)
        yield record
