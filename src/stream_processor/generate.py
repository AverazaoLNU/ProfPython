"""Generation of large CSV files with bank operations for the experiment."""

import csv
import random
from pathlib import Path

from stream_processor.models import CSV_FIELDS

INVALID_ROWS: tuple[tuple[str, str, str, str, str], ...] = (
    ("UA123", "Broken Number", "100.00", "deposit", "10.00"),
    ("UA00000001", "", "100.00", "deposit", "10.00"),
    ("UA00000001", "Negative Balance", "-5.00", "deposit", "10.00"),
    ("UA00000001", "Bad Operation", "100.00", "transfer", "10.00"),
    ("UA00000001", "Bad Amount", "100.00", "withdraw", "ten"),
    ("UA00000001", "Zero Amount", "100.00", "withdraw", "0"),
)


def generate_operations_file(
    path: Path,
    count: int,
    *,
    accounts: int | None = None,
    invalid_every: int = 100,
    seed: int = 42,
) -> Path:
    """Write `count` operation rows; every `invalid_every`-th row is invalid.

    Rows are written one by one, so even a huge file needs little memory.
    """
    rng = random.Random(seed)
    account_count = accounts or max(10, count // 10)
    opening = {
        number: f"{rng.randint(0, 5_000_000) / 100:.2f}"
        for number in range(1, account_count + 1)
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(CSV_FIELDS)
        for index in range(1, count + 1):
            if invalid_every and index % invalid_every == 0:
                writer.writerow(rng.choice(INVALID_ROWS))
                continue
            number = rng.randint(1, account_count)
            writer.writerow(
                (
                    f"UA{number:08d}",
                    f"Client {number}",
                    opening[number],
                    rng.choice(("deposit", "withdraw")),
                    f"{rng.randint(1, 2_000_000) / 100:.2f}",
                )
            )
    return path
