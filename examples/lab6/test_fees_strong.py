"""Strong tests: the same inputs, but the result is verified."""

from collections.abc import Callable
from decimal import Decimal

import pytest
from fees import transfer_fee, transfer_fee_buggy

CASES = [("10", "5.00"), ("2000", "20.00"), ("50000", "100.00")]


@pytest.mark.parametrize(
    "fee_function", [transfer_fee_buggy, transfer_fee], ids=["buggy", "fixed"]
)
@pytest.mark.parametrize(("amount", "expected"), CASES, ids=["min", "normal", "max"])
def test_fee_strong(
    fee_function: Callable[[Decimal], Decimal], amount: str, expected: str
) -> None:
    assert fee_function(Decimal(amount)) == pytest.approx(Decimal(expected))
