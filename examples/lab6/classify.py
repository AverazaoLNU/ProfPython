"""Experiment 3 of lab 6: branch coverage."""

from decimal import Decimal


def classify_balance(balance: Decimal) -> str:
    if balance >= Decimal(100000):
        return "vip"
    if balance >= Decimal(1000):
        return "standard"
    return "low"
