from decimal import Decimal

from classify import classify_balance


def test_vip() -> None:
    assert classify_balance(Decimal(150000)) == "vip"


def test_standard() -> None:
    assert classify_balance(Decimal(5000)) == "standard"
