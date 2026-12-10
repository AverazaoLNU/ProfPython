"""Experiments of laboratory work 5.

python -m reliable_importer.experiments [--sizes 10000 100000 500000]
"""

import argparse
import contextlib
import csv
import io
import logging
import os
import random
import tempfile
import time
import traceback
import tracemalloc
from collections.abc import Callable, Iterator
from functools import partial
from pathlib import Path

from reliable_importer.exceptions import ApplicationError, RecordValidationError
from reliable_importer.exporters import export_records, temporary_path
from reliable_importer.main import main as run_main
from reliable_importer.models import INPUT_FIELDS, BankRecord
from reliable_importer.services import ImportStatistics, import_records
from reliable_importer.validators import parse_record

GENERATED_DIR = Path("data/generated")
FIRST_NAMES = ("Olena", "Taras", "Iryna", "Andrii", "Mariia", "Dmytro", "Sofiia")
LAST_NAMES = ("Kovalenko", "Melnyk", "Bondar", "Shevchuk", "Tkachenko", "Kravets")
BROKEN_VALUES = {
    "account_number": "UA12",
    "client": "",
    "balance": "-5.00",
    "operation": "transfer",
    "amount": "abc",
}


def generate_dataset(
    path: Path,
    size: int,
    *,
    invalid_positions: frozenset[int] = frozenset(),
    seed: int = 4,
) -> Path:
    """Write a CSV with `size` rows; rows at invalid_positions get one broken field."""
    rng = random.Random(seed)
    path.parent.mkdir(parents=True, exist_ok=True)
    broken_fields = list(BROKEN_VALUES)
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(INPUT_FIELDS)
        for index in range(size):
            balance = rng.randint(1_000, 100_000)
            operation = rng.choice(("deposit", "withdraw"))
            row = [
                f"UA{index + 1:08d}",
                f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}",
                f"{balance}.{rng.randint(0, 99):02d}",
                operation,
                f"{rng.randint(1, balance // 2)}.{rng.randint(0, 99):02d}",
            ]
            if index in invalid_positions:
                name = broken_fields[index % len(broken_fields)]
                row[INPUT_FIELDS.index(name)] = BROKEN_VALUES[name]
            writer.writerow(row)
    return path


# ---------- experiment 1: strict vs tolerant ----------


def strict_vs_tolerant(workdir: Path) -> list[dict[str, object]]:
    rng = random.Random(10)
    invalid = frozenset(rng.sample(range(1010), 10))
    source = generate_dataset(workdir / "mixed.csv", 1010, invalid_positions=invalid)
    results = []
    for mode, skip_invalid in (("strict", False), ("tolerant", True)):
        output = workdir / f"{mode}.json"
        statistics = ImportStatistics()
        records = import_records(
            source, skip_invalid=skip_invalid, statistics=statistics
        )
        try:
            statistics.exported = export_records(records, output)
            outcome = "успішно, код 0"
        except RecordValidationError as error:
            outcome = f"зупинка на рядку {error.line_number}, код 3"
        results.append(
            {
                "mode": mode,
                "processed": statistics.total,
                "valid": statistics.valid,
                "invalid": statistics.invalid,
                "exported": statistics.exported,
                "output_exists": output.exists(),
                "outcome": outcome,
                "first_invalid_line": min(invalid) + 2,
            }
        )
    return results


# ---------- experiment 2: streaming vs eager ----------


def eager_import(path: Path) -> list[BankRecord]:
    with path.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))  # the whole file in memory
    return [parse_record(row, line_number=n) for n, row in enumerate(rows, start=2)]


def streaming_import(path: Path) -> Iterator[BankRecord]:
    yield from import_records(path, skip_invalid=True, statistics=ImportStatistics())


def eager_count(path: Path) -> int:
    return len(eager_import(path))


def streaming_count(path: Path) -> int:
    return sum(1 for _ in streaming_import(path))


def measure(action: Callable[[], int]) -> tuple[float, float, int]:
    """Return (seconds, peak MB, result). Time is measured without tracemalloc."""
    start = time.perf_counter()
    result = action()
    elapsed = time.perf_counter() - start
    tracemalloc.start()
    action()
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return elapsed, peak / 1024 / 1024, result


def streaming_vs_eager(sizes: list[int]) -> list[dict[str, float]]:
    rows = []
    for size in sizes:
        path = generate_dataset(GENERATED_DIR / f"accounts_{size}.csv", size)
        eager_time, eager_peak, eager_n = measure(partial(eager_count, path))
        lazy_time, lazy_peak, lazy_n = measure(partial(streaming_count, path))
        assert eager_n == lazy_n == size
        rows.append(
            {
                "records": size,
                "file_mb": path.stat().st_size / 1024 / 1024,
                "eager_time": eager_time,
                "streaming_time": lazy_time,
                "eager_peak": eager_peak,
                "streaming_peak": lazy_peak,
            }
        )
    return rows


# ---------- experiment 3: exception chaining ----------


def chaining_demo(workdir: Path) -> str:
    path = workdir / "wrong.csv"
    path.write_text(
        "account_number,client,balance,operation,amount\n"
        "UA00000001,Olena Kovalenko,wrong,deposit,100.00\n",
        encoding="utf-8",
    )
    try:
        list(import_records(path, skip_invalid=False, statistics=ImportStatistics()))
    except RecordValidationError as error:
        return "".join(traceback.format_exception(error))
    raise AssertionError("the record must be invalid")


# ---------- experiment 4: atomic output ----------


def atomic_demo(workdir: Path) -> dict[str, object]:
    source = generate_dataset(workdir / "atomic.csv", 50)
    output = workdir / "accounts.json"
    good = export_records(
        import_records(source, skip_invalid=True, statistics=ImportStatistics()), output
    )
    before = output.read_bytes()

    def crashing() -> Iterator[BankRecord]:
        for number, record in enumerate(
            import_records(source, skip_invalid=True, statistics=ImportStatistics())
        ):
            if number == 25:
                raise OSError(28, "No space left on device (simulated)")
            yield record

    try:
        export_records(crashing(), output)
        outcome = "no error"
    except ApplicationError as error:
        outcome = f"{type(error).__name__}: {error} (cause: {error.__cause__!r})"
    return {
        "previous_records": good,
        "outcome": outcome,
        "output_unchanged": output.read_bytes() == before,
        "tmp_removed": not temporary_path(output).exists(),
    }


# ---------- experiment 5: configuration errors ----------

BASE_CONFIG = """schema_version: 1
input: {path: data.csv}
output: {path: out/accounts.json}
processing: {skip_invalid: true, max_amount: 1000000}
logging: {level: INFO, path: logs/importer.log}
"""

CONFIG_CASES: list[tuple[str, str | None]] = [
    ("відсутній config.yaml", None),
    ("неправильний YAML", "input: [data.csv\noutput: {path: a.json}\n"),
    ("немає ключа input", BASE_CONFIG.replace("input: {path: data.csv}\n", "")),
    ("max_amount = 5 000 000", BASE_CONFIG.replace("1000000", "5000000")),
    ("input file відсутній", BASE_CONFIG.replace("data.csv", "missing.csv")),
    (
        "output directory не існує",
        BASE_CONFIG.replace("out/accounts.json", "new/dir/accounts.json"),
    ),
]


def configuration_errors(workdir: Path) -> list[tuple[str, int, str]]:
    results = []
    for number, (title, text) in enumerate(CONFIG_CASES, start=1):
        case = workdir / f"config_case_{number}"
        case.mkdir()
        generate_dataset(case / "data.csv", 5)
        if text is not None:
            (case / "config.yaml").write_text(text, encoding="utf-8")
        handler = _MemoryHandler()
        logger = logging.getLogger("reliable_importer")
        logger.addHandler(handler)
        try:
            code = _run_in(case)
        finally:
            logger.removeHandler(handler)
        message = handler.messages[-1] if handler.messages else ""
        if code == 0:
            message = "каталог створено автоматично, експорт виконано"
        results.append((title, code, message))
    return results


class _MemoryHandler(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.ERROR)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())


def _run_in(directory: Path) -> int:
    """Run the real entry point in `directory`; console output is suppressed."""
    previous = Path.cwd()
    os.chdir(directory)
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            return run_main([])
    finally:
        os.chdir(previous)
        root = logging.getLogger()
        for handler in root.handlers[:]:
            handler.close()  # release the log file (Windows cannot delete open files)
            root.removeHandler(handler)


def main() -> None:
    parser = argparse.ArgumentParser(description="Laboratory work 5 experiments")
    parser.add_argument(
        "--sizes", type=int, nargs="+", default=[10_000, 100_000, 500_000]
    )
    args = parser.parse_args()
    package_logger = logging.getLogger("reliable_importer")
    package_logger.setLevel(logging.CRITICAL)  # keep the experiment output readable
    with tempfile.TemporaryDirectory() as directory:
        workdir = Path(directory)
        print("Experiment 1. Strict vs tolerant (1000 valid + 10 invalid)")
        for row in strict_vs_tolerant(workdir):
            print("  ", row)
        print("\nExperiment 2. Streaming vs eager")
        for result in streaming_vs_eager(args.sizes):
            print(
                f"  {result['records']:>7} records ({result['file_mb']:.1f} MB): "
                f"eager {result['eager_time']:.2f} s / {result['eager_peak']:.2f} MB, "
                f"streaming {result['streaming_time']:.2f} s / "
                f"{result['streaming_peak']:.3f} MB"
            )
        print("\nExperiment 3. Exception chaining")
        print(chaining_demo(workdir))
        print("Experiment 4. Atomic output")
        print("  ", atomic_demo(workdir))
        package_logger.setLevel(logging.NOTSET)
        print("\nExperiment 5. Configuration errors")
        for title, code, message in configuration_errors(workdir):
            print(f"   {title}: exit {code}; {message}")


if __name__ == "__main__":
    main()
