"""Smoke tests of the demo entry points of labs 4 and 5.

They check that the scripts used in the reports still run end to end and
print the expected sections; the experiments use small data sizes.
"""

import sys
from pathlib import Path

import pytest

from bank_domain import main as domain_main
from reliable_importer import experiments

pytestmark = pytest.mark.integration


def test_bank_domain_demo_prints_every_section(
    capsys: pytest.CaptureFixture[str],
) -> None:
    domain_main.main([])

    output = capsys.readouterr().out
    for section in (
        "=== Opening accounts ===",
        "=== Operations ===",
        "=== Experiments ===",
    ):
        assert section in output
    assert "rejected: InsufficientFundsError" in output


def test_importer_experiments_on_small_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(experiments, "GENERATED_DIR", tmp_path / "generated")
    monkeypatch.setattr(sys, "argv", ["experiments", "--sizes", "300"])

    experiments.main()

    output = capsys.readouterr().out
    assert "'mode': 'strict', 'processed': 16" in output
    assert "'mode': 'tolerant', 'processed': 1010" in output
    assert "300 records" in output
    assert "The above exception was the direct cause" in output
    assert "'output_unchanged': True, 'tmp_removed': True" in output
    assert output.count(": exit 2;") == 5
    assert "output directory не існує: exit 0" in output
