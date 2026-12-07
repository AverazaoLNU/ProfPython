"""Parsing stage: CSV lines -> dicts, lazily."""

import csv
from collections.abc import Iterable, Iterator


def parse_csv_rows(lines: Iterable[str]) -> Iterator[dict[str, str]]:
    """csv.DictReader is itself lazy: it pulls one line at a time from `lines`."""
    yield from csv.DictReader(lines)
