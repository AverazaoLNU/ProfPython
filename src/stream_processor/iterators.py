"""Iterator protocol: a custom iterable, a custom iterator and infinite streams."""

import random
from collections.abc import Iterator
from decimal import Decimal
from itertools import count
from pathlib import Path
from typing import IO

from stream_processor.models import OPERATIONS, OperationRecord


class LineIterator:
    """Custom iterator over the lines of a file (__iter__ + __next__).

    It is one-shot: after StopIteration it stays exhausted, like a generator.
    """

    def __init__(self, path: Path) -> None:
        self._file: IO[str] | None = path.open("r", encoding="utf-8", newline="")
        self.line_number = 0

    def __iter__(self) -> "LineIterator":
        return self

    def __next__(self) -> str:
        if self._file is None:
            raise StopIteration
        line = self._file.readline()
        if not line:
            self.close()
            raise StopIteration
        self.line_number += 1
        return line

    def close(self) -> None:
        if self._file is not None:
            self._file.close()
            self._file = None


class OperationsFile:
    """Custom iterable: every iter() call returns a NEW iterator.

    Unlike a generator, an OperationsFile can be traversed several times.
    """

    def __init__(self, path: Path) -> None:
        self.path = path

    def __iter__(self) -> LineIterator:
        return LineIterator(self.path)


def operation_ids(start: int = 1) -> Iterator[str]:
    """Infinite generator of operation identifiers; must be limited by islice."""
    for number in count(start):
        yield f"OP-{number:07d}"


def random_operations(seed: int = 1, accounts: int = 5) -> Iterator[OperationRecord]:
    """Infinite stream of synthetic operations (for tests and demos)."""
    rng = random.Random(seed)
    while True:
        number = rng.randint(1, accounts)
        yield OperationRecord(
            account_number=f"UA{number:08d}",
            client=f"Client {number}",
            balance=Decimal(1000),
            operation=rng.choice(OPERATIONS),
            amount=Decimal(rng.randint(1, 1500)),
        )
