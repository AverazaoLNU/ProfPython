"""Exception hierarchy of the reliable importer.

ApplicationError
├── ConfigurationError
└── DataError
    ├── DataImportError
    ├── DataValidationError
    │   └── RecordValidationError
    └── DataExportError
"""


class ApplicationError(Exception):
    """Base class of every expected error of the application."""


class ConfigurationError(ApplicationError):
    """The configuration file is missing, malformed or contains bad values."""


class DataError(ApplicationError):
    """Base class of errors related to external data."""


class DataImportError(DataError):
    """The input file cannot be opened, decoded or parsed."""


class DataValidationError(DataError):
    """Data was read successfully but does not satisfy the business rules."""


class RecordValidationError(DataValidationError):
    """One input record is invalid.

    Keeps the position of the record and the name of the wrong field,
    so the error can be logged and written to the error report.
    """

    def __init__(
        self,
        message: str,
        *,
        line_number: int | None = None,
        field: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.line_number = line_number
        self.field = field

    def __str__(self) -> str:
        location = f"line {self.line_number}" if self.line_number else "record"
        field = f", field '{self.field}'" if self.field else ""
        return f"{location}{field}: {self.message}"


class DataExportError(DataError):
    """The output file cannot be written."""
