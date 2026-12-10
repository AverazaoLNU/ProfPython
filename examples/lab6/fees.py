"""Experiments 1-2 of lab 6: a transfer fee with a deliberate defect.

Rule: 1 % of the amount, but not less than 5.00 and not more than 100.00 UAH.
"""

from decimal import Decimal

RATE = Decimal("0.01")
MIN_FEE = Decimal("5.00")
MAX_FEE = Decimal("100.00")
CENT = Decimal("0.01")


def transfer_fee_buggy(amount: Decimal) -> Decimal:
    fee = amount * Decimal("0.1")  # DEFECT: 10 % instead of 1 %
    if fee < MIN_FEE:
        return MIN_FEE
    if fee > MAX_FEE:
        return MAX_FEE
    return fee.quantize(CENT)


def transfer_fee(amount: Decimal) -> Decimal:
    fee = amount * RATE
    if fee < MIN_FEE:
        return MIN_FEE
    if fee > MAX_FEE:
        return MAX_FEE
    return fee.quantize(CENT)
