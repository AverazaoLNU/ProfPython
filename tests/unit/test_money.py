"""Value objects and interest calculations."""

from decimal import Decimal

import pytest

from bank_domain.exceptions import CurrencyMismatchError, InvalidValueError
from bank_domain.generics import percent_of
from bank_domain.policies import FixedRateInterest, TieredInterest
from bank_domain.value_objects import AccountNumber, Money


def test_money_is_rounded_to_cents_and_currency_normalized() -> None:
    money = Money(Decimal("10.006"), "uah")

    assert money.amount == Decimal("10.01")
    assert Money(Decimal("10.004")).amount == Decimal("10.00")
    assert money.currency == "UAH"


def test_money_arithmetic_returns_new_objects() -> None:
    a, b = Money.of("100.50"), Money.of("0.50")

    assert a + b == Money.of("101.00")
    assert a - b == Money.of("100.00")
    assert b * 3 == Money.of("1.50")
    assert a == Money.of("100.50")  # unchanged: immutable


def test_money_of_different_currencies_cannot_be_added() -> None:
    with pytest.raises(CurrencyMismatchError, match="UAH vs USD"):
        _ = Money.of("1") + Money.of("1", "USD")


@pytest.mark.parametrize(
    "currency",
    ["UA", "UAHH", "U1H", ""],
    ids=["too-short", "too-long", "digit", "empty"],
)
def test_invalid_currency_code(currency: str) -> None:
    with pytest.raises(InvalidValueError, match="currency"):
        Money.of("1", currency)


@pytest.mark.parametrize("text", ["abc", "", "1,5"], ids=["letters", "empty", "comma"])
def test_money_of_text_that_is_not_a_number(text: str) -> None:
    """A wrong amount must be a domain error, not decimal.InvalidOperation."""
    with pytest.raises(InvalidValueError) as info:
        Money.of(text)

    assert info.value.__cause__ is not None  # the original error is chained


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity"])
def test_money_must_be_finite(value: str) -> None:
    with pytest.raises(InvalidValueError, match="finite"):
        Money(Decimal(value))


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("ua00000001", "UA00000001"), ("  UA12345678 ", "UA12345678")],
    ids=["lower-case", "spaces"],
)
def test_account_number_is_normalized(raw: str, expected: str) -> None:
    assert AccountNumber(raw).value == expected


@pytest.mark.parametrize(
    "raw",
    ["UA1234567", "UA123456789", "UK12345678", "UA1234567A", ""],
    ids=["7-digits", "9-digits", "wrong-prefix", "letter", "empty"],
)
def test_invalid_account_number(raw: str) -> None:
    with pytest.raises(InvalidValueError, match="Invalid account number"):
        AccountNumber(raw)


def test_compound_rate_is_compared_with_approx() -> None:
    """Float results of a rate calculation are compared with pytest.approx."""
    yearly = 1.0
    for _ in range(12):
        yearly *= 1 + 0.15 / 12  # monthly compounding of 15 % a year

    assert yearly == pytest.approx(1.16075, abs=1e-5)
    assert 0.1 + 0.2 != 0.3  # why == is not used for floats
    assert 0.1 + 0.2 == pytest.approx(0.3)


@pytest.mark.parametrize(
    ("value", "percent", "expected"),
    [(200, 5, 10), (Decimal("250.00"), Decimal("1.5"), Decimal("3.75"))],
    ids=["int", "decimal"],
)
def test_percent_of_keeps_the_argument_type(
    value: int | Decimal, percent: int | Decimal, expected: int | Decimal
) -> None:
    result = percent_of(value, percent)  # type: ignore[type-var]

    assert result == expected
    assert type(result) is type(expected)


@pytest.mark.parametrize(
    ("rate", "balance", "interest"),
    [
        (Decimal(0), "1000.00", "0.00"),
        (Decimal("0.01"), "1000.00", "10.00"),
        (Decimal(1), "1000.00", "1000.00"),
        (Decimal("0.015"), "333.33", "5.00"),
    ],
    ids=["min-rate", "one-percent", "max-rate", "rounding"],
)
def test_fixed_rate_interest(rate: Decimal, balance: str, interest: str) -> None:
    assert FixedRateInterest(rate).interest_for(Money.of(balance)) == Money.of(interest)


@pytest.mark.parametrize("rate", [Decimal("-0.01"), Decimal("1.01")])
def test_fixed_rate_outside_range_is_rejected(rate: Decimal) -> None:
    with pytest.raises(ValueError, match="between 0 and 1"):
        FixedRateInterest(rate)


@pytest.mark.parametrize(
    ("balance", "interest"),
    [("9999.99", "100.00"), ("10000.00", "200.00")],
    ids=["below-threshold", "at-threshold"],
)
def test_tiered_interest_boundary(balance: str, interest: str) -> None:
    policy = TieredInterest(Money.of("10000"), Decimal("0.01"), Decimal("0.02"))

    assert policy.interest_for(Money.of(balance)) == Money.of(interest)
