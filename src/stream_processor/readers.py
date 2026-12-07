"""Source stage: streaming readers that never load a whole file into memory."""

from collections.abc import Generator, Iterable, Iterator
from itertools import chain
from pathlib import Path


def read_lines(path: Path) -> Generator[str, None, None]:
    """Yield the lines of a file one by one.

    The file object is itself an iterator over lines, so `yield from` hands
    them on without reading the whole file. The file stays open while the
    generator is being consumed and is closed when it finishes or is closed.
    """
    with path.open("r", encoding="utf-8", newline="") as file:
        yield from file


def clean_lines(lines: Iterable[str]) -> Iterator[str]:
    """Strip line endings and skip blank lines and comments (#...)."""
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            yield stripped


def iter_csv_files(root: Path) -> Iterator[Path]:
    """Recursive generator: all *.csv files in a directory tree, sorted by name."""
    if root.is_file():
        yield root
        return
    for entry in sorted(root.iterdir()):
        if entry.is_dir():
            yield from iter_csv_files(entry)
        elif entry.suffix == ".csv":
            yield entry


def read_many(paths: Iterable[Path]) -> Iterator[str]:
    """Pipeline from several files: itertools.chain joins their lines lazily.

    The header line of every file except the first one is skipped so that
    the result looks like a single CSV file.
    """
    files = iter(paths)
    first = next(files, None)
    if first is None:
        return
    yield from chain(
        read_lines(first),
        chain.from_iterable(_without_header(path) for path in files),
    )


def _without_header(path: Path) -> Iterator[str]:
    lines = read_lines(path)
    next(lines, None)
    yield from lines
