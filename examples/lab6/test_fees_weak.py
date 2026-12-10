"""Weak tests: every line and branch of transfer_fee_buggy runs, nothing is checked."""

from decimal import Decimal

from fees import transfer_fee_buggy


def test_small_amount_weak() -> None:
    transfer_fee_buggy(Decimal(10))


def test_normal_amount_weak() -> None:
    transfer_fee_buggy(Decimal(500))


def test_large_amount_weak() -> None:
    transfer_fee_buggy(Decimal(50000))
