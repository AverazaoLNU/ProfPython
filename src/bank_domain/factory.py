"""Class factory: create an account of the requested type by its name.

New account types are registered in ACCOUNT_CLASSES without changing the
code that creates accounts (Open/Closed Principle).
"""

from typing import Any

from bank_domain.exceptions import InvalidValueError
from bank_domain.models import Account, CurrentAccount, Customer, SavingsAccount
from bank_domain.value_objects import AccountNumber, Money

ACCOUNT_CLASSES: dict[str, type[Account]] = {
    CurrentAccount.kind: CurrentAccount,
    SavingsAccount.kind: SavingsAccount,
}


def create_account(
    kind: str,
    number: AccountNumber,
    owner: Customer,
    opening: Money,
    **options: Any,
) -> Account:
    try:
        account_class = ACCOUNT_CLASSES[kind]
    except KeyError as error:
        raise InvalidValueError(f"Unknown account type {kind!r}.") from error
    return account_class(number, owner, opening, **options)
