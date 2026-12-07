"""Type-checking experiment (lab 4): three deliberate type errors.

Run:  python -m mypy examples/type_errors.py
The program may even start, but mypy reports every error before running.
"""

from decimal import Decimal

from bank_domain.models import Account, Customer
from bank_domain.repositories import InMemoryRepository
from bank_domain.value_objects import Money

# Error 1: wrong type of a variable / argument
customer_id: int = "1"
customer = Customer(customer_id, "Olena Kovalenko")


# Error 2: the function promises Decimal but returns str
def total_balance(accounts: list[Account]) -> Decimal:
    total = sum((account.balance for account in accounts), Money.zero())
    return str(total.amount)


# Error 3: a repository of accounts receives a customer
accounts: InMemoryRepository[str, Account] = InMemoryRepository()
accounts.add(customer)
