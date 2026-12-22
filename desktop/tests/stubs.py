"""Stand-ins for the functions a test replaces."""

from collections.abc import Callable


def returns[T](value: T) -> Callable[..., T]:
    """Return a function that ignores what it gets and gives `value`."""

    def stub(*_args: object, **_kwargs: object) -> T:
        return value

    return stub
