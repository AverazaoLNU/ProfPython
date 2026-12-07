"""Decorators: execution time measurement and operation history."""

from collections import deque
from collections.abc import Callable
from functools import wraps
from time import perf_counter
from typing import ParamSpec, TypeVar

P = ParamSpec("P")
R = TypeVar("R")

# deque with maxlen keeps only the last N operations; old ones drop off in O(1).
HISTORY_SIZE = 5
operation_history: deque[str] = deque(maxlen=HISTORY_SIZE)


def measure_time(func: Callable[P, R]) -> Callable[P, R]:
    """Print how long the decorated function took."""

    @wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        start = perf_counter()
        result = func(*args, **kwargs)
        elapsed = perf_counter() - start
        print(f"{func.__name__}: {elapsed:.8f} s")
        return result

    return wrapper


def record_operation(label: str) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Parametrized decorator: remember each call of a function in the history.

    `label` is captured by a closure, so every decorated function has its own
    description in operation_history.
    """

    def decorator(func: Callable[P, R]) -> Callable[P, R]:
        @wraps(func)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            result = func(*args, **kwargs)
            operation_history.append(f"{label} ({func.__name__})")
            return result

        return wrapper

    return decorator


def get_history() -> tuple[str, ...]:
    """Return the history as an immutable snapshot."""
    return tuple(operation_history)
