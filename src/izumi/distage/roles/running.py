"""Calling roles, which are plain or ``async def`` alike."""

from __future__ import annotations

import inspect
import typing
from collections.abc import Awaitable
from dataclasses import dataclass

from izumi.distage.roles.role import Stop


async def awaited[T](result: T | Awaitable[T]) -> T:
    """Return what a method of a role returned, awaiting it if the method is ``async def``."""
    if inspect.isawaitable(result):
        return typing.cast(T, await result)
    return result


@dataclass(frozen=True, slots=True)
class Running:
    """A service that was started: its id and what stops it, if anything does."""

    id: str
    stop: Stop | None
