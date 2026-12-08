"""Helpers of the tests of the definition layer."""

import asyncio
import inspect
import typing
from typing import Any


def as_type(form: object) -> type[Any]:
    """Pass a type form that type checkers do not accept as a `type[T]`, or a wrong argument."""
    return typing.cast(type[Any], form)


def old(name: str) -> Any:
    """
    The alias of `typing` with that name, such as ``old("List")[int]``: the spelling from before
    the built-in generics and the ``|`` of unions, which the linter would rewrite if it were
    written out.
    """
    return getattr(typing, name)


def untyped(value: object) -> Any:
    """Pass an argument that the static signature refuses, to test what happens at run time."""
    return value


def sub(origin: Any, *arguments: object) -> Any:
    """Subscribe a generic with type forms that are values: ``sub(list, old("List")[int])``."""
    return origin[arguments[0] if len(arguments) == 1 else arguments]


def here(offset: int) -> int:
    """Return the number of the line it is called on, plus `offset`."""
    frame = inspect.currentframe()
    assert frame is not None and frame.f_back is not None
    return frame.f_back.f_lineno + offset


def this_file(module_file: str) -> str:
    """The last two elements of a path, as `Origin.__str__` renders them."""
    return "/".join(module_file.replace("\\", "/").split("/")[-2:])


def run(awaitable: Any) -> Any:
    """Await what a call of an asynchronous functoid returned, in an event loop of its own."""

    async def wait() -> Any:
        return await awaitable

    return asyncio.run(wait())
