"""Experiment 6 of lab 6: every run gets a new empty directory."""

from pathlib import Path

from reliable_importer.exporters import atomic_write_text


def test_output_goes_to_tmp_path(tmp_path: Path) -> None:
    assert list(tmp_path.iterdir()) == []
    target = tmp_path / "out" / "result.json"

    atomic_write_text(target, "[]\n")

    assert target.read_text(encoding="utf-8") == "[]\n"
    print(f"\ntmp_path = {tmp_path}")
