"""Resources: components that are acquired and released."""

from __future__ import annotations

import inspect
import typing
from collections.abc import (
    AsyncGenerator,
    AsyncIterator,
    Awaitable,
    Callable,
    Coroutine,
    Generator,
    Iterator,
)
from contextlib import AbstractAsyncContextManager, AbstractContextManager
from dataclasses import dataclass
from typing import Any, Generic, NamedTuple, TypeVar, overload

from izumi.distage.functoid import CallableKind, Functoid, callable_kind, callable_name
from izumi.distage.keys import DefinitionError, DistageError
from izumi.distage.origin import Origin

# Declared with explicit variance for the reason given at `izumi.distage.keys.T_co`.
T_co = TypeVar("T_co", covariant=True)


class Acquired(NamedTuple, Generic[T_co]):
    """
    An acquired value and what releases it.

    At most one of `release` and `release_async` is set; with neither there is nothing to release.
    Whoever holds an `Acquired` calls its release function exactly once: `release()` or
    ``await release_async()``.

    It is a named tuple and not a dataclass: a dataclass field of the bare covariant type is
    refused by type checkers from Python 3.13 on, where dataclasses have `__replace__`.
    """

    value: T_co
    release: Callable[[], None] | None
    release_async: Callable[[], Awaitable[None]] | None


def _nothing_to_release[R](value: R) -> Acquired[R]:
    return Acquired(value, None, None)


def _require_one_argument(release: Callable[..., object]) -> None:
    """Refuse a release function that cannot be called with the component alone."""
    try:
        signature = inspect.signature(release)
    except Exception:
        # The signature cannot be read, as that of many built-ins: nothing is known before the
        # function is called.
        return
    try:
        signature.bind(None)
    except TypeError as error:
        raise DefinitionError(
            [
                f"the release function {callable_name(release)} must accept exactly one "
                f"positional argument, the component it releases: {error}"
            ],
            origin=Origin.of_caller(),
            key=None,
        ) from None


def _releasing[R](
    release: Callable[[R], None] | Callable[[R], Awaitable[None]],
) -> Callable[[R], Acquired[R]]:
    _require_one_argument(release)
    if callable_kind(release) is CallableKind.COROUTINE:
        release_async = typing.cast(Callable[[R], Awaitable[None]], release)

        def acquired_async(value: R) -> Acquired[R]:
            return Acquired(value, None, lambda: release_async(value))

        return acquired_async
    name = callable_name(release)

    def acquired(value: R) -> Acquired[R]:
        def run() -> None:
            result = release(value)
            if inspect.iscoroutine(result):
                result.close()
            if inspect.isawaitable(result):
                raise DistageError(
                    f"the release function {name} returned an awaitable, but it is not declared "
                    "with `async def`: what is asynchronous must be known before it is called"
                )

        return Acquired(value, run, None)

    return acquired


def _enter[R](manager: AbstractContextManager[R]) -> Acquired[R]:
    value = manager.__enter__()

    def release() -> None:
        manager.__exit__(None, None, None)

    return Acquired(value, release, None)


async def _enter_async[R](manager: AbstractAsyncContextManager[R]) -> Acquired[R]:
    value = await manager.__aenter__()

    async def release() -> None:
        await manager.__aexit__(None, None, None)

    return Acquired(value, None, release)


def _start[R](name: str) -> Callable[[Iterator[R] | AsyncIterator[R]], Acquired[R]]:
    def start(generator: Iterator[R] | AsyncIterator[R]) -> Acquired[R]:
        assert inspect.isgenerator(generator), f"{name} did not give a generator"
        running = typing.cast(Generator[R, None, None], generator)
        try:
            value = next(running)
        except StopIteration:
            raise DistageError(
                f"the generator {name} did not yield: it must yield the component once"
            ) from None

        def release() -> None:
            try:
                next(running)
            except StopIteration:
                return
            running.close()
            raise DistageError(
                f"the generator {name} yielded twice: it must finish after the component is released"
            )

        return Acquired(value, release, None)

    return start


def _start_async[R](
    name: str,
) -> Callable[[Iterator[R] | AsyncIterator[R]], Awaitable[Acquired[R]]]:
    async def start(generator: Iterator[R] | AsyncIterator[R]) -> Acquired[R]:
        assert inspect.isasyncgen(generator), f"{name} did not give an async generator"
        running = typing.cast(AsyncGenerator[R, None], generator)
        try:
            value = await anext(running)
        except StopAsyncIteration:
            raise DistageError(
                f"the generator {name} did not yield: it must yield the component once"
            ) from None

        async def release() -> None:
            try:
                await anext(running)
            except StopAsyncIteration:
                return
            await running.aclose()
            raise DistageError(
                f"the generator {name} yielded twice: it must finish after the component is released"
            )

        return Acquired(value, None, release)

    return start


@dataclass(frozen=True, slots=True, eq=False)
class Lifecycle(Generic[T_co]):
    """
    How to acquire a component and how to release it. Bind it with ``from_resource``.

    A lifecycle is a value: it can be bound any number of times, and every execution of a plan
    acquires anew.

    For whoever executes plans, a lifecycle is one operation, the functoid `acquire`:
    ``lifecycle.acquire.call(arguments)`` acquires and returns an `Acquired`, the value together
    with what releases it (an awaitable of the `Acquired` when ``acquire.is_async``). The
    parameters of `acquire` are the dependencies of the resource. `is_async` says that acquiring or
    releasing needs an event loop; it can be true while ``acquire.is_async`` is false, when only the
    release is asynchronous.

    A function counts as asynchronous when it is declared with ``async def``.
    """

    acquire: Functoid[Acquired[T_co]]
    is_async: bool

    @overload
    @staticmethod
    def make[R](
        acquire: Callable[..., Coroutine[Any, Any, R]],
        release: Callable[[R], None] | Callable[[R], Awaitable[None]],
    ) -> Lifecycle[R]: ...

    @overload
    @staticmethod
    def make[R](
        acquire: Callable[..., R],
        release: Callable[[R], None] | Callable[[R], Awaitable[None]],
    ) -> Lifecycle[R]: ...

    @staticmethod
    def make(
        acquire: Callable[..., object],
        release: Callable[[Any], None] | Callable[[Any], Awaitable[None]],
    ) -> Lifecycle[object]:
        """
        A resource made by `acquire`, whose parameters are injected, and released by `release`,
        which receives what `acquire` made as its one positional argument; a `release` that cannot
        be called that way is a `DefinitionError`.

        Either may be asynchronous, and is recognised as such by its declaration only: a function
        declared with ``async def``. A `release` that is not declared so and returns an awaitable
        all the same raises `DistageError` when the resource is released; nothing is awaited or
        dropped silently.
        """
        functoid = Functoid.of(acquire)
        return Lifecycle(
            functoid.map(_releasing(release)),
            functoid.is_async or callable_kind(release) is CallableKind.COROUTINE,
        )

    @staticmethod
    def pure[R](value: R) -> Lifecycle[R]:
        """A value that exists already, with nothing to release."""
        return Lifecycle(Functoid.pure(value).map(_nothing_to_release), False)

    @overload
    @staticmethod
    def from_factory[R](fn: Callable[..., Coroutine[Any, Any, R]]) -> Lifecycle[R]: ...

    @overload
    @staticmethod
    def from_factory[R](fn: Callable[..., R]) -> Lifecycle[R]: ...

    @staticmethod
    def from_factory(fn: Callable[..., object]) -> Lifecycle[object]:
        """A component made by `fn`, whose parameters are injected, with nothing to release."""
        functoid = Functoid.of(fn)
        return Lifecycle(functoid.map(_nothing_to_release), functoid.is_async)

    @staticmethod
    def from_context_manager[R](fn: Callable[..., AbstractContextManager[R]]) -> Lifecycle[R]:
        """
        A resource from a context manager: `fn`, whose parameters are injected, gives the manager;
        the component is what ``__enter__`` returns, and releasing calls
        ``__exit__(None, None, None)``. `fn` may be a class that is a context manager or a function
        decorated with `contextlib.contextmanager`.
        """
        functoid = Functoid.of(fn)
        return Lifecycle(functoid.map(_enter), functoid.is_async)

    @staticmethod
    def from_async_context_manager[R](
        fn: Callable[..., AbstractAsyncContextManager[R]],
    ) -> Lifecycle[R]:
        """
        A resource from an async context manager: as `from_context_manager`, with ``__aenter__``
        and ``__aexit__``.
        """
        return Lifecycle(Functoid.of(fn).map_async(_enter_async), True)

    @staticmethod
    def from_generator[R](
        fn: Callable[..., Iterator[R]] | Callable[..., AsyncIterator[R]],
    ) -> Lifecycle[R]:
        """
        A resource from a generator function, or an async generator function, that yields exactly
        once: the component is what it yields, and releasing resumes the generator, which must then
        finish. Its parameters are injected.

        A generator that does not yield, or that yields a second time, raises `DistageError` when
        the resource is acquired or released.

        An async generator belongs to the event loop that acquired it: a loop that shuts down
        closes its generators, so the resource must be released in the same loop.
        """
        functoid = Functoid.of_generator(fn)
        if callable_kind(fn) is CallableKind.ASYNC_GENERATOR:
            return Lifecycle(functoid.map_async(_start_async(functoid.name)), True)
        return Lifecycle(functoid.map(_start(functoid.name)), False)
