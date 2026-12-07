"""External payloads (TypedDict) and conversion to and from domain objects.

A payload is plain data as it comes from JSON or an API: no behaviour, no
invariants. Domain objects are created only after validation, so the rest of
the program never works with a half-valid dict.
"""

from decimal import Decimal, InvalidOperation
from typing import Literal, NotRequired, TypedDict

from bank_domain.exceptions import InvalidValueError
from bank_domain.factory import create_account
from bank_domain.models import Account, CurrentAccount, Customer, SavingsAccount
from bank_domain.policies import FixedRateInterest
from bank_domain.value_objects import AccountNumber, Money

AccountType = Literal["current", "savings"]


class CustomerPayload(TypedDict):
    id: int
    name: str
    email: NotRequired[str]


class AccountPayload(TypedDict):
    number: str
    owner_id: int
    type: AccountType
    balance: str
    currency: NotRequired[str]
    fee: NotRequired[str]  # current accounts
    interest_rate: NotRequired[str]  # savings accounts


def _decimal(text: str, field: str) -> Decimal:
    try:
        return Decimal(text)
    except InvalidOperation as error:
        raise InvalidValueError(f"{field}: {text!r} is not a number") from error


def customer_from_payload(payload: CustomerPayload) -> Customer:
    return Customer(payload["id"], payload["name"], payload.get("email", ""))


def account_from_payload(payload: AccountPayload, owner: Customer) -> Account:
    currency = payload.get("currency", "UAH")
    opening = Money(_decimal(payload["balance"], "balance"), currency)
    number = AccountNumber(payload["number"])
    if payload["type"] == "current":
        fee = Money(_decimal(payload.get("fee", "0"), "fee"), currency)
        return create_account("current", number, owner, opening, fee=fee)
    rate = _decimal(payload.get("interest_rate", "0"), "interest_rate")
    return create_account(
        "savings", number, owner, opening, policy=FixedRateInterest(rate)
    )


def account_to_payload(account: Account) -> AccountPayload:
    payload: AccountPayload = {
        "number": account.number.value,
        "owner_id": account.owner.id,
        "type": "savings" if isinstance(account, SavingsAccount) else "current",
        "balance": str(account.balance.amount),
        "currency": account.balance.currency,
    }
    if isinstance(account, CurrentAccount):
        payload["fee"] = str(account.withdrawal_fee(account.balance).amount)
    return payload
