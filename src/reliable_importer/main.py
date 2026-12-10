"""Entry point: bank-importer [--config config.yaml] [--strict | --tolerant]."""

import argparse
import logging
import sys
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter

from reliable_importer.config import AppConfig, load_config
from reliable_importer.exceptions import (
    ApplicationError,
    ConfigurationError,
    DataValidationError,
)
from reliable_importer.exporters import ErrorReportWriter, export_records, write_summary
from reliable_importer.logging_config import configure_logging
from reliable_importer.readers import get_importer
from reliable_importer.services import ImportStatistics, import_records
from reliable_importer.utils import logged_operation
from reliable_importer.validators import ValidationPolicy

logger = logging.getLogger("reliable_importer")

EXIT_OK = 0
EXIT_DATA_ERROR = 1
EXIT_CONFIG_ERROR = 2
EXIT_VALIDATION_ERROR = 3
EXIT_INTERRUPTED = 130
EXIT_UNEXPECTED = 70


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="bank-importer",
        description="Reliable import/export of bank account operations (variant 4)",
    )
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--strict", action="store_true", help="stop at first invalid record"
    )
    mode.add_argument("--tolerant", action="store_true", help="skip invalid records")
    return parser.parse_args(argv)


def run(config: AppConfig) -> ImportStatistics:
    """Read -> validate -> export (streaming) -> summary. Raises ApplicationError."""
    statistics = ImportStatistics()
    mode = "tolerant" if config.processing.skip_invalid else "strict"
    started = perf_counter()
    logger.info(
        "Input: %s, output: %s, mode: %s",
        config.input.path,
        config.output.path,
        mode,
    )
    with (
        logged_operation("Bank accounts import/export"),
        ErrorReportWriter(config.output.errors_path) as error_report,
    ):
        records = import_records(
            config.input.path,
            skip_invalid=config.processing.skip_invalid,
            statistics=statistics,
            policy=ValidationPolicy.from_config(config.processing),
            importer=get_importer(config.input.path, config.input.format),
            on_error=error_report,
        )
        statistics.exported = export_records(
            records,
            config.output.path,
            output_format=config.output.format,
            backup=config.output.backup,
        )

    logger.info(
        "Total=%d, valid=%d, invalid=%d, exported=%d",
        statistics.total,
        statistics.valid,
        statistics.invalid,
        statistics.exported,
    )
    if config.output.summary_path is not None:
        write_summary(
            config.output.summary_path,
            {
                "finished_at": datetime.now(UTC)
                .astimezone()
                .isoformat(timespec="seconds"),
                "input": config.input.path.as_posix(),
                "output": config.output.path.as_posix(),
                "mode": mode,
                "duration_s": round(perf_counter() - started, 4),
                "statistics": statistics.to_dict(),
            },
        )
        logger.info("Summary written to %s", config.output.summary_path)
    return statistics


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    # Console-only logging until the configuration tells where the log file is.
    logging.basicConfig(level=logging.INFO, format="%(levelname)-8s | %(message)s")
    try:
        config = load_config(args.config)
        if args.strict or args.tolerant:
            processing = replace(config.processing, skip_invalid=args.tolerant)
            config = replace(config, processing=processing)
        configure_logging(
            config.logging.level,
            config.logging.path,
            max_bytes=config.logging.max_bytes,
            backup_count=config.logging.backup_count,
        )
        run(config)
    except ConfigurationError as error:
        logger.error("Configuration error: %s", error)
        return EXIT_CONFIG_ERROR
    except DataValidationError as error:
        logger.error("Import aborted (strict mode): %s", error)
        return EXIT_VALIDATION_ERROR
    except ApplicationError as error:
        logger.error("Application error: %s (cause: %r)", error, error.__cause__)
        return EXIT_DATA_ERROR
    except KeyboardInterrupt:
        logger.warning("Interrupted by user; output was not changed")
        return EXIT_INTERRUPTED
    except Exception:
        logger.critical("Unexpected error", exc_info=True)
        return EXIT_UNEXPECTED
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
