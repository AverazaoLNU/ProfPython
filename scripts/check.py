"""CI-like check: ruff, mypy --strict and pytest in one command.

Run from the project root:  python scripts/check.py
Exit code is non-zero if any step fails.
"""

import importlib.util
import subprocess
import sys

# ruff from the virtual environment if installed there, otherwise from PATH
RUFF = [sys.executable, "-m", "ruff"] if importlib.util.find_spec("ruff") else ["ruff"]
# with pytest-cov installed the run also enforces fail_under from pyproject.toml
COVERAGE = (
    ["--cov", "--cov-branch", "--cov-report=term"]
    if importlib.util.find_spec("pytest_cov")
    else []
)

STEPS: tuple[tuple[str, list[str]], ...] = (
    ("ruff", [*RUFF, "check", "src", "tests"]),
    (
        "mypy",
        [
            sys.executable,
            "-m",
            "mypy",
            "--strict",
            "src",
            "tests",
            "examples/type_errors_fixed.py",
        ],
    ),
    ("pytest", [sys.executable, "-m", "pytest", "-q", *COVERAGE]),
)


def main() -> int:
    failed = []
    for name, command in STEPS:
        print(f"=== {name} ===", flush=True)
        if subprocess.run(command, check=False).returncode != 0:
            failed.append(name)
    print(f"\nFailed: {', '.join(failed)}" if failed else "\nAll checks passed.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
