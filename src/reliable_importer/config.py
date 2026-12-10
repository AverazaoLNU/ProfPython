"""Loading and validating the YAML configuration (fail-fast)."""

import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import yaml

from bank_manager.config import MAX_OPERATION_AMOUNT, MIN_BALANCE
from reliable_importer.exceptions import ConfigurationError
from reliable_importer.models import Operation

SCHEMA_VERSION = 1
INPUT_FORMATS = ("auto", "csv", "json", "jsonl", "yaml")
OUTPUT_FORMATS = ("auto", "json", "jsonl")
LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
SUPPORTED_CURRENCIES = ("UAH", "USD", "EUR")
ENV_PREFIX = "BANK_IMPORTER_"


@dataclass(frozen=True, slots=True)
class InputConfig:
    path: Path
    format: str = "auto"


@dataclass(frozen=True, slots=True)
class OutputConfig:
    path: Path
    format: str = "auto"
    backup: bool = True
    errors_path: Path | None = None
    summary_path: Path | None = None


@dataclass(frozen=True, slots=True)
class ProcessingConfig:
    skip_invalid: bool = True
    allowed_operations: frozenset[Operation] = frozenset(Operation)
    max_amount: Decimal = MAX_OPERATION_AMOUNT
    min_balance: Decimal = MIN_BALANCE
    currency: str = "UAH"


@dataclass(frozen=True, slots=True)
class LoggingConfig:
    level: str = "INFO"
    path: Path = Path("logs/importer.log")
    max_bytes: int = 1_048_576
    backup_count: int = 3


@dataclass(frozen=True, slots=True)
class AppConfig:
    input: InputConfig
    output: OutputConfig
    processing: ProcessingConfig
    logging: LoggingConfig
    schema_version: int = SCHEMA_VERSION


def load_config(
    path: Path,
    *,
    environ: Mapping[str, str] | None = None,
    check_input: bool = True,
) -> AppConfig:
    """Read, convert, override from environment and validate the configuration."""
    raw = _read_yaml(path)
    config = _build_config(raw)
    config = apply_env_overrides(config, os.environ if environ is None else environ)
    validate_config(config, check_input=check_input)
    return config


def _read_yaml(path: Path) -> Mapping[str, Any]:
    try:
        with path.open("r", encoding="utf-8") as file:
            raw = yaml.safe_load(file)
    except FileNotFoundError as error:
        raise ConfigurationError(f"Configuration file not found: {path}") from error
    except OSError as error:
        raise ConfigurationError(f"Cannot read configuration: {path}") from error
    except yaml.YAMLError as error:
        raise ConfigurationError(f"Invalid YAML in {path}") from error
    if not isinstance(raw, Mapping):
        raise ConfigurationError("Configuration root must be a mapping")
    return raw


def _section(raw: Mapping[str, Any], name: str, *, required: bool) -> Mapping[str, Any]:
    value = raw.get(name)
    if value is None:
        if required:
            raise ConfigurationError(f"Missing required section '{name}'")
        return {}
    if not isinstance(value, Mapping):
        raise ConfigurationError(f"Section '{name}' must be a mapping")
    return value


def _optional_path(value: Any) -> Path | None:
    return None if value in (None, "") else Path(str(value))


def _decimal(value: Any, name: str) -> Decimal:
    try:
        number = Decimal(str(value))
        return number.quantize(Decimal("0.01")) if number.is_finite() else number
    except InvalidOperation as error:
        raise ConfigurationError(f"'{name}' must be a number, got {value!r}") from error


def _build_config(raw: Mapping[str, Any]) -> AppConfig:
    input_raw = _section(raw, "input", required=True)
    output_raw = _section(raw, "output", required=True)
    processing_raw = _section(raw, "processing", required=False)
    logging_raw = _section(raw, "logging", required=False)
    try:
        operations = processing_raw.get("allowed_operations", list(Operation))
        return AppConfig(
            schema_version=int(raw.get("schema_version", SCHEMA_VERSION)),
            input=InputConfig(
                path=Path(input_raw["path"]),
                format=str(input_raw.get("format", "auto")).lower(),
            ),
            output=OutputConfig(
                path=Path(output_raw["path"]),
                format=str(output_raw.get("format", "auto")).lower(),
                backup=bool(output_raw.get("backup", True)),
                errors_path=_optional_path(output_raw.get("errors_path")),
                summary_path=_optional_path(output_raw.get("summary_path")),
            ),
            processing=ProcessingConfig(
                skip_invalid=bool(processing_raw.get("skip_invalid", True)),
                allowed_operations=frozenset(Operation(str(op)) for op in operations),
                max_amount=_decimal(
                    processing_raw.get("max_amount", MAX_OPERATION_AMOUNT), "max_amount"
                ),
                min_balance=_decimal(
                    processing_raw.get("min_balance", MIN_BALANCE), "min_balance"
                ),
                currency=str(processing_raw.get("currency", "UAH")).upper(),
            ),
            logging=LoggingConfig(
                level=str(logging_raw.get("level", "INFO")).upper(),
                path=Path(logging_raw.get("path", "logs/importer.log")),
                max_bytes=int(logging_raw.get("max_bytes", 1_048_576)),
                backup_count=int(logging_raw.get("backup_count", 3)),
            ),
        )
    except KeyError as error:
        raise ConfigurationError(f"Missing required key {error}") from error
    except (TypeError, ValueError) as error:
        raise ConfigurationError(f"Invalid configuration value: {error}") from error


def _parse_bool(value: str) -> bool:
    normalized = value.strip().lower()
    if normalized in ("1", "true", "yes", "on"):
        return True
    if normalized in ("0", "false", "no", "off"):
        return False
    raise ConfigurationError(f"Cannot interpret {value!r} as a boolean")


def apply_env_overrides(config: AppConfig, environ: Mapping[str, str]) -> AppConfig:
    """Environment variables win over the file: BANK_IMPORTER_SKIP_INVALID=false."""
    if (value := environ.get(ENV_PREFIX + "INPUT")) is not None:
        config = replace(config, input=replace(config.input, path=Path(value)))
    if (value := environ.get(ENV_PREFIX + "OUTPUT")) is not None:
        config = replace(config, output=replace(config.output, path=Path(value)))
    if (value := environ.get(ENV_PREFIX + "SKIP_INVALID")) is not None:
        processing = replace(config.processing, skip_invalid=_parse_bool(value))
        config = replace(config, processing=processing)
    if (value := environ.get(ENV_PREFIX + "CURRENCY")) is not None:
        processing = replace(config.processing, currency=value.strip().upper())
        config = replace(config, processing=processing)
    if (value := environ.get(ENV_PREFIX + "LOG_LEVEL")) is not None:
        config = replace(config, logging=replace(config.logging, level=value.upper()))
    return config


def validate_config(config: AppConfig, *, check_input: bool = True) -> None:
    """Reject a bad configuration before any processing starts."""
    if config.schema_version != SCHEMA_VERSION:
        raise ConfigurationError(
            f"Unsupported schema_version {config.schema_version}, "
            f"expected {SCHEMA_VERSION}"
        )
    if config.input.format not in INPUT_FORMATS:
        raise ConfigurationError(f"Unknown input format '{config.input.format}'")
    if config.output.format not in OUTPUT_FORMATS:
        raise ConfigurationError(f"Unknown output format '{config.output.format}'")
    processing = config.processing
    if not processing.allowed_operations:
        raise ConfigurationError("allowed_operations must not be empty")
    if not 0 < processing.max_amount <= MAX_OPERATION_AMOUNT:
        raise ConfigurationError(
            f"max_amount must be in (0, {MAX_OPERATION_AMOUNT}], "
            f"got {processing.max_amount}"
        )
    if processing.currency not in SUPPORTED_CURRENCIES:
        raise ConfigurationError(
            f"Unsupported currency '{processing.currency}', "
            f"expected one of {', '.join(SUPPORTED_CURRENCIES)}"
        )
    if processing.min_balance < 0:
        raise ConfigurationError("min_balance must not be negative")
    if config.logging.level not in LOG_LEVELS:
        raise ConfigurationError(f"Unknown log level '{config.logging.level}'")
    if config.logging.max_bytes <= 0 or config.logging.backup_count < 0:
        raise ConfigurationError("Invalid log rotation settings")
    if config.output.path.is_dir():
        raise ConfigurationError(f"Output path is a directory: {config.output.path}")
    if check_input and not config.input.path.is_file():
        raise ConfigurationError(f"Input file not found: {config.input.path}")
    logging.getLogger(__name__).debug("Configuration is valid")
