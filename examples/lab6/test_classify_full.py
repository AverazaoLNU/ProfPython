from decimal import Decimal

import pytest
from classify import classify_balance


@pytest.mark.parametrize(
    ("balance", "expected"),
    [
        ("150000", "vip"),
        ("100000", "vip"),
        ("99999.99", "standard"),
        ("1000", "standard"),
        ("999.99", "low"),
        ("0", "low"),
    ],
)
def test_classify_balance(balance: str, expected: str) -> None:
    assert classify_balance(Decimal(balance)) == expected
