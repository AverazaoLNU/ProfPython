"""Experiment 5 of lab 6: a flaky test and its deterministic version."""

import random

import pytest


def new_account_number(rng: random.Random | None = None) -> str:
    generator = rng or random.Random()
    return f"UA{generator.randint(0, 99_999_999):08d}"


def test_flaky_bad() -> None:
    # depends on the global random state: sometimes passes, sometimes fails
    assert new_account_number().endswith(("0", "1", "2", "3", "4"))


def test_deterministic_with_seed() -> None:
    assert new_account_number(random.Random(4)) == new_account_number(random.Random(4))
    assert new_account_number(random.Random(4)).startswith("UA")


def test_deterministic_with_monkeypatch(monkeypatch: pytest.MonkeyPatch) -> None:
    class FixedRandom(random.Random):
        def randint(self, a: int, b: int) -> int:
            return 42

    monkeypatch.setattr(random, "Random", FixedRandom)

    assert new_account_number() == "UA00000042"
