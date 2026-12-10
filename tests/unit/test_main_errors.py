"""Failure injection into the entry point: every failure ends with a defined
exit code instead of a traceback."""

from pathlib import Path
from unittest.mock import Mock

import pytest

from reliable_importer import main as entry
from reliable_importer.exceptions import DataImportError
from tests.support import FileFactory


@pytest.fixture
def ready_project(write_csv: FileFactory, write_config: FileFactory) -> Path:
    write_csv("UA00000001,Olena Kovalenko,10.00,deposit,5.00")
    return write_config()


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (DataImportError("disk is gone"), entry.EXIT_DATA_ERROR),
        (KeyboardInterrupt(), entry.EXIT_INTERRUPTED),
        (RuntimeError("bug"), entry.EXIT_UNEXPECTED),
    ],
    ids=["data-error", "ctrl-c", "programming-error"],
)
def test_failures_map_to_exit_codes(
    ready_project: Path,
    monkeypatch: pytest.MonkeyPatch,
    error: BaseException,
    code: int,
) -> None:
    monkeypatch.setattr(entry, "run", Mock(side_effect=error))

    assert entry.main([]) == code


def test_unexpected_error_is_logged_with_traceback(
    ready_project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(entry, "run", Mock(side_effect=RuntimeError("bug")))

    entry.main([])

    log = (ready_project.parent / "logs" / "importer.log").read_text("utf-8")
    assert "CRITICAL | reliable_importer | Unexpected error" in log
    assert "Traceback (most recent call last)" in log
    assert log.rstrip().endswith("RuntimeError: bug")


def test_run_receives_configuration_with_cli_mode(
    ready_project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = Mock()
    monkeypatch.setattr(entry, "run", run)

    assert entry.main(["--strict"]) == entry.EXIT_OK

    run.assert_called_once()
    (config,), _ = run.call_args
    assert config.processing.skip_invalid is False
