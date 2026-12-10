"""Laboratory work 6: run the test suite with coverage and the coverage experiments.

Run from the project root:

    python scripts/lab6_coverage.py

With pytest-cov installed (`python -m pip install -e ".[dev]"`) the reports
come from pytest-cov/coverage.py; without it the script falls back to
scripts/stdlib_coverage.py (sys.monitoring, no third-party packages).
Everything printed is saved to coverage_output/*.txt, the HTML report to
htmlcov/ (pytest-cov) or htmlcov_stdlib/ (fallback). All are in .gitignore.
"""

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

OUTPUT = Path("coverage_output")
EXAMPLES = "examples/lab6"
PYTEST_COV = importlib.util.find_spec("pytest_cov") is not None
PYTEST = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider"]
FALLBACK = [sys.executable, "scripts/stdlib_coverage.py"]
TESTS = [
    f"{EXAMPLES}/test_{name}.py"
    for name in ("fees_weak", "fees_strong", "classify_partial", "classify_full")
]


def coverage_run(
    tests: list[str],
    source: list[str],
    *,
    branch: bool = True,
    html: bool = False,
    json_name: str | None = None,
    verbose: bool = False,
    omit: list[str] | None = None,
) -> list[str]:
    flags = ["-v" if verbose else "-q", *tests]
    if PYTEST_COV:
        command = [*PYTEST, *flags, "--cov-report=term-missing", "--cov-fail-under=0"]
        # coverage.py measures directories/packages, not single files
        folders = sorted({str(Path(item).parent) for item in source})
        command += [f"--cov={folder}" for folder in folders] if source else ["--cov"]
        command += ["--cov-branch"] if branch else []
        command += ["--cov-report=html"] if html else []
        if json_name:
            command.append(f"--cov-report=json:{OUTPUT / json_name}")
        return command
    command = [
        *FALLBACK,
        "--source",
        *(source or ["src/bank_domain", "src/reliable_importer"]),
    ]
    command += ["--omit", *(omit or ["__main__.py"])]
    command += [] if branch else ["--no-branch"]
    command += ["--html", "htmlcov_stdlib"] if html else []
    command += ["--json", str(OUTPUT / json_name)] if json_name else []
    return [*command, "--", "-p", "no:cacheprovider", *flags]


EXAMPLE_FILES = ["examples/lab6/fees.py", "examples/lab6/classify.py"]
RUNS: tuple[tuple[str, str, list[str]], ...] = (
    (
        "full_suite",
        "Full test suite, statement + branch coverage, HTML report",
        coverage_run([], [], html=True, json_name="coverage.json", verbose=True),
    ),
    (
        "unit_only",
        "Unit tests only (-m 'not integration')",
        coverage_run(["-m", "not integration"], [], json_name="coverage_unit.json"),
    ),
    (
        "exp1_weak_vs_strong",
        "Experiment 1: weak vs strong tests",
        [*PYTEST, "-v", "--no-header", TESTS[0], TESTS[1]],
    ),
    (
        "exp2_coverage_without_asserts",
        "Experiment 2: coverage of the buggy function by tests without assertions",
        coverage_run([TESTS[0]], [EXAMPLE_FILES[0]]),
    ),
    (
        "exp3_branch_partial",
        "Experiment 3a: classify_balance tested with 150000 and 5000, statements only",
        coverage_run([TESTS[2]], [EXAMPLE_FILES[1]], branch=False),
    ),
    (
        "exp3_branch_partial_branch",
        "Experiment 3b: the same tests with branch coverage",
        coverage_run([TESTS[2]], [EXAMPLE_FILES[1]]),
    ),
    (
        "exp3_branch_full",
        "Experiment 3c: all boundaries of classify_balance",
        coverage_run([TESTS[3]], [EXAMPLE_FILES[1]]),
    ),
)


def main() -> int:
    OUTPUT.mkdir(exist_ok=True)
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "COLUMNS": "120"}
    print(
        "coverage tool:", "pytest-cov" if PYTEST_COV else "scripts/stdlib_coverage.py"
    )
    status = 0
    for name, title, command in RUNS:
        print(f"\n===== {title} =====", flush=True)
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env,
            check=False,
        )
        text = result.stdout + result.stderr
        print(text)
        header = f"$ python {' '.join(command[1:])}"
        (OUTPUT / f"{name}.txt").write_text(
            f"{header}\n{text}\nexit code: {result.returncode}\n", encoding="utf-8"
        )
        if name == "full_suite":
            status = result.returncode
    print(f"\nSaved to {OUTPUT}/")
    return status


if __name__ == "__main__":
    sys.exit(main())
