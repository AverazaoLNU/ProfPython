"""Type-checking experiment (lab 4): the same code after fixing the errors.

Run:  python -m mypy --strict examples/type_errors_fixed.py
"""

from decimal import Decimal

from bank_domain.models import Account, CurrentAccount, Customer
from bank_domain.repositories import InMemoryRepository
from bank_domain.value_objects import AccountNumber, Money

# Fix 1: an int is passed where an int is expected
customer_id: int = 1
customer = Customer(customer_id, "Olena Kovalenko")


# Fix 2: the function returns Decimal, as its annotation says
def total_balance(accounts: list[Account]) -> Decimal:
    total = sum((account.balance for account in accounts), Money.zero())
    return total.amount


# Fix 3: the repository of accounts receives an account; customers get their own
accounts: InMemoryRepository[str, Account] = InMemoryRepository()
accounts.add(CurrentAccount(AccountNumber("UA00000001"), customer, Money.of("100")))
customers: InMemoryRepository[int, Customer] = InMemoryRepository()
customers.add(customer)
