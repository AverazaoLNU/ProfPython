"""Async banking dependency (payment gateway) replaced by AsyncMock.

pytest-asyncio is not needed: each test drives the coroutine with asyncio.run.
"""

import asyncio
from unittest.mock import AsyncMock, Mock

import pytest

from bank_domain.exceptions import InsufficientFundsError
from bank_domain.gateway import (
    AsyncWithdrawalService,
    GatewayError,
    PaymentDeclinedError,
    PaymentGateway,
    WithdrawalReceipt,
)
from bank_domain.services import BankService
from bank_domain.value_objects import Money
from tests.support import AccountFactory


@pytest.fixture
def gateway() -> AsyncMock:
    mock = AsyncMock(spec=PaymentGateway)
    mock.authorize.return_value = "AUTH-0001"
    return mock


@pytest.fixture
def service(bank: BankService, gateway: AsyncMock) -> AsyncWithdrawalService:
    return AsyncWithdrawalService(bank, gateway, timeout=0.05)


def test_authorised_withdrawal_debits_account(
    service: AsyncWithdrawalService,
    gateway: AsyncMock,
    bank: BankService,
    make_account: AccountFactory,
) -> None:
    make_account("1000")

    receipt = asyncio.run(service.withdraw("UA00000001", Money.of("300")))

    assert receipt.authorization_id == "AUTH-0001"
    assert receipt.balance == Money.of("700")
    assert bank.balance("UA00000001") == Money.of("700")
    gateway.authorize.assert_awaited_once_with("UA00000001", Money.of("300"))


def test_declined_withdrawal_keeps_balance_and_sends_nothing(
    service: AsyncWithdrawalService,
    gateway: AsyncMock,
    bank: BankService,
    make_account: AccountFactory,
    notifier: Mock,
) -> None:
    make_account("1000")
    gateway.authorize.side_effect = GatewayError("card blocked")

    with pytest.raises(PaymentDeclinedError, match="not authorised") as info:
        asyncio.run(service.withdraw("UA00000001", Money.of("300")))

    assert isinstance(info.value.__cause__, GatewayError)  # exception chaining
    assert bank.balance("UA00000001") == Money.of("1000")
    notifier.notify.assert_not_called()


def test_insufficient_funds_are_detected_before_calling_gateway(
    service: AsyncWithdrawalService, gateway: AsyncMock, make_account: AccountFactory
) -> None:
    make_account("100")

    with pytest.raises(InsufficientFundsError):
        asyncio.run(service.withdraw("UA00000001", Money.of("100.01")))

    gateway.authorize.assert_not_awaited()


def test_slow_gateway_is_cut_by_timeout(
    service: AsyncWithdrawalService,
    gateway: AsyncMock,
    bank: BankService,
    make_account: AccountFactory,
) -> None:
    make_account("1000")

    async def hang(*args: object) -> str:
        await asyncio.sleep(10)
        return "never"

    gateway.authorize.side_effect = hang

    with pytest.raises(PaymentDeclinedError) as info:
        asyncio.run(service.withdraw("UA00000001", Money.of("1")))

    assert isinstance(info.value.__cause__, TimeoutError)
    assert bank.balance("UA00000001") == Money.of("1000")


def test_withdraw_many_returns_errors_next_to_receipts(
    service: AsyncWithdrawalService,
    gateway: AsyncMock,
    bank: BankService,
    make_account: AccountFactory,
) -> None:
    make_account("1000")
    make_account("1000")
    gateway.authorize.side_effect = ["AUTH-1", ConnectionError("network down")]

    results = asyncio.run(
        service.withdraw_many(
            [("UA00000001", Money.of("10")), ("UA00000002", Money.of("20"))]
        )
    )

    assert isinstance(results[0], WithdrawalReceipt)
    assert isinstance(results[1], PaymentDeclinedError)
    assert gateway.authorize.await_count == 2
    assert bank.total_funds() == Money.of("1990")


def test_unexpected_error_of_gateway_is_not_hidden(
    service: AsyncWithdrawalService, gateway: AsyncMock, make_account: AccountFactory
) -> None:
    """A programming error (not a gateway failure) must not become 'declined'."""
    make_account("1000")
    gateway.authorize.side_effect = KeyError("bug in the client library")

    with pytest.raises(KeyError):
        asyncio.run(service.withdraw_many([("UA00000001", Money.of("10"))]))
