"""Generic repository: abstraction (ABC) and an in-memory implementation."""

from abc import ABC, abstractmethod
from collections.abc import Callable, Hashable, Iterator
from typing import Any, Generic, TypeVar

from bank_domain.exceptions import DuplicateEntityError, EntityNotFoundError
from bank_domain.protocols import Identifiable

K = TypeVar("K", bound=Hashable)  # key type: str for accounts, int for customers
E = TypeVar("E", bound=Identifiable[Any])  # bound TypeVar: entity must have .key


class Repository(ABC, Generic[K, E]):
    """Repository abstraction: services depend on this, not on a storage."""

    @abstractmethod
    def add(self, entity: E) -> None: ...

    @abstractmethod
    def get(self, key: K) -> E:
        """Return the entity or raise EntityNotFoundError."""

    @abstractmethod
    def find(self, key: K) -> E | None: ...

    @abstractmethod
    def all(self) -> list[E]: ...

    def filter(self, predicate: Callable[[E], bool]) -> list[E]:
        return [entity for entity in self.all() if predicate(entity)]


class InMemoryRepository(Repository[K, E]):
    """Generic class: InMemoryRepository[str, Account] or [int, Customer]."""

    def __init__(self) -> None:
        self._items: dict[K, E] = {}

    def add(self, entity: E) -> None:
        key: K = entity.key
        if key in self._items:
            raise DuplicateEntityError(f"{key!r} already exists.")
        self._items[key] = entity

    def get(self, key: K) -> E:
        entity = self._items.get(key)
        if entity is None:
            raise EntityNotFoundError(f"{key!r} not found.")
        return entity

    def find(self, key: K) -> E | None:
        return self._items.get(key)

    def all(self) -> list[E]:
        return list(self._items.values())

    # custom collection dunders
    def __len__(self) -> int:
        return len(self._items)

    def __iter__(self) -> Iterator[E]:
        return iter(self._items.values())

    def __contains__(self, key: object) -> bool:
        return key in self._items

    def __getitem__(self, key: K) -> E:
        return self.get(key)
