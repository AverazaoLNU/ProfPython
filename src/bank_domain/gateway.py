"""Asynchronous external dependency: a payment gateway (processing centre).

A cash withdrawal must be authorised by an external system before the
account is debited. The gateway is reached over the network, so its API is
async; the service never debits the account if the authorisation failed.
"""

import asyncio
from dataclasses import dataclass
from typing import Protocol

from bank_domain.exceptions import DomainError, InsufficientFundsError
from bank_domain.models import Transaction
from bank_domain.services import BankService
from bank_domain.value_objects import Money


class GatewayError(Exception):
    """Raised by a gateway implementation when the remote side refuses or fails."""


class PaymentDeclinedError(DomainError):
    """The withdrawal was not authorised; the balance is unchanged."""


class PaymentGateway(Protocol):
    async def authorize(self, account_number: str, amount: Money) -> str:
        """Return an authorisation id or raise GatewayError."""
        ...


@dataclass(frozen=True, slots=True)
class WithdrawalReceipt:
    authorization_id: str
    transactions: list[Transaction]
    balance: Money


class AsyncWithdrawalService:
    """Withdrawal with remote authorisation: check -> authorise -> debit."""

    def __init__(
        self, bank: BankService, gateway: PaymentGateway, timeout: float = 5.0
    ) -> None:
        self._bank = bank
        self._gateway = gateway
        self._timeout = timeout

    async def withdraw(self, number: str, amount: Money) -> WithdrawalReceipt:
        account = self._bank.get_account(number)
        # fail fast: do not bother the remote system if the money is not there
        if not account.can_withdraw(amount):
            raise InsufficientFundsError(
                f"{account.number}: cannot withdraw {amount}, balance {account.balance}"
            )
        try:
            authorization = await asyncio.wait_for(
                self._gateway.authorize(account.number.value, amount), self._timeout
            )
        except (GatewayError, ConnectionError, TimeoutError) as error:
            raise PaymentDeclinedError(
                f"{account.number}: withdrawal of {amount} was not authorised"
            ) from error
        transactions = self._bank.withdraw(number, amount)
        return WithdrawalReceipt(authorization, transactions, account.balance)

    async def withdraw_many(
        self, requests: list[tuple[str, Money]]
    ) -> list[WithdrawalReceipt | DomainError]:
        """Run several withdrawals concurrently; errors are returned, not raised."""
        results = await asyncio.gather(
            *(self.withdraw(number, amount) for number, amount in requests),
            return_exceptions=True,
        )
        output: list[WithdrawalReceipt | DomainError] = []
        for result in results:
            if isinstance(result, BaseException) and not isinstance(
                result, DomainError
            ):
                raise result
            output.append(result)
        return output
