"""Locators: the components that an executed plan made, and the release of what they acquired."""

from __future__ import annotations

import enum
import logging
import threading
import typing
import warnings
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass
from types import TracebackType
from typing import Any, Self, overload

from izumi.distage.errors import (
    DefinitionError,
    DistageError,
    LocatorClosedError,
    MissingInstanceError,
    ReleaseError,
)
from izumi.distage.functoid import Functoid
from izumi.distage.keys import DIKey
from izumi.distage.origin import Origin
from izumi.distage.plan import Plan, StepKind


class _Absent(enum.Enum):
    """The absence of a component, where `None` is a component like any other."""

    ABSENT = enum.auto()


@dataclass(frozen=True, slots=True)
class Held:
    """
    Something to release when a locator is closed: what the component of `key` acquired. Exactly
    one of `release` and `release_async` is set.
    """

    key: DIKey[object]
    release: Callable[[], None] | None
    release_async: Callable[[], Awaitable[None]] | None

    def __post_init__(self) -> None:
        assert (self.release is None) != (self.release_async is None), (
            f"what {self.key} acquired has exactly one way to be released"
        )


@dataclass(slots=True, eq=False)
class Components:
    """
    The content of a locator: what one execution of a plan made and what it holds.

    The execution fills it while it runs; the locator around it reads it, and releases what it
    holds when the locator is closed. `instances` has the components of the plan and the local
    dependencies of a run, `made` lists the keys that were constructed, in the order of their
    construction, and `held` is in the order of acquisition.
    """

    instances: dict[DIKey[object], object]
    made: list[DIKey[object]]
    held: list[Held]


def error_text(error: BaseException) -> str:
    """Render an error for the message of another one: its type and, if it has one, its text."""
    text = str(error)
    return f"{type(error).__name__}: {text}" if text else type(error).__name__


def complete[R](coroutine: Coroutine[object, None, R]) -> R:
    """
    Run to its end, on the calling thread and without an event loop, a coroutine that has nothing
    to wait for.

    This is how the synchronous entry points execute the logic that the asynchronous ones await:
    a coroutine runs like a function until it awaits something that is not ready, and what is
    given to this function awaits only what is declared asynchronous, which its caller has
    refused beforehand. A coroutine that suspends all the same breaks that invariant.
    """
    try:
        coroutine.send(None)
    except StopIteration as finished:
        return typing.cast(R, finished.value)
    coroutine.close()
    raise AssertionError("a synchronous execution reached something that must be awaited")


async def _release(held: list[Held]) -> None:
    """
    Release everything, in the reverse order of acquisition. Every release runs, whatever the
    others do; the failures are raised together afterwards.
    """
    failures: list[Exception] = []
    texts: list[str] = []
    interruption: BaseException | None = None
    for item in reversed(held):
        try:
            if item.release_async is not None:
                await item.release_async()
            else:
                assert item.release is not None
                item.release()
        except Exception as error:
            error.add_note(f"raised by the release of {item.key}")
            failures.append(error)
            texts.append(f"release of {item.key}: {error_text(error)}")
        except BaseException as stop:
            # an interrupt or a cancellation: the remaining releases still run, then it continues
            if interruption is None:
                interruption = stop
            else:
                interruption.add_note(
                    f"the release of {item.key} was interrupted as well: {error_text(stop)}"
                )
    cleanup = ReleaseError("; ".join(texts), failures) if failures else None
    if interruption is not None:
        if cleanup is not None:
            interruption.add_note(f"releases failed as well: {cleanup}")
        raise interruption
    if cleanup is not None:
        raise cleanup


def _wanted[T](key: DIKey[T] | type[T], name: str | None) -> DIKey[T]:
    if isinstance(key, DIKey):
        if name is not None:
            raise DefinitionError(
                [f"the key {key} is given together with the name {name!r}: name the key itself"],
                origin=Origin.of_caller(),
                key=None,
            )
        return key
    return DIKey.of(key, name)


def raise_after(failure: BaseException | None, cleanup: ReleaseError) -> None:
    """
    Decide what is raised when closing a locator failed after its use ended with `failure`, or
    without one. Call it while `cleanup` is handled.

    Without a failure, and after an `Exception`, the `ReleaseError` is raised, from the exception.
    An interrupt or a cancellation must continue as what it is: it gets a note about the failed
    releases, and the function returns.
    """
    if failure is None or isinstance(failure, Exception):
        raise cleanup from failure
    failure.add_note(f"releasing what had been acquired also failed: {cleanup}")


class Locator:
    """
    The components that one execution of a plan made, and what must be released when they are no
    longer needed.

    A locator is made by `Injector.produce` and its relatives and does not change afterwards: its
    components may be read from several threads at once. It answers for its own components and
    for those of its parents. Close it when the components are no longer used: `close`, `aclose`,
    or use it as a context manager (``with`` closes, ``async with`` acloses). Locators produced
    with this one as their parent must be closed first.

    A locator that is garbage-collected without having been closed releases nothing and emits a
    `ResourceWarning` if it holds something to release.
    """

    __slots__ = ("_closed", "_closing", "_components", "_parent", "_plan")

    def __init__(self, plan: Plan, parent: Locator | None, components: Components) -> None:
        """
        Not part of the API: locators are made by executing plans. `components` is what the
        execution fills; when the execution starts it has the local dependencies of the plan and
        nothing else.
        """
        assert isinstance(plan, Plan), f"a locator of {plan!r}, which is not a plan"
        assert parent is None or isinstance(parent, Locator), f"{parent!r} is not a locator"
        assert isinstance(components, Components), f"{components!r} is not the content of a locator"
        local = {step.key for step in plan.steps if step.kind is StepKind.LOCAL}
        assert components.instances.keys() == local, (
            "a locator starts with the local dependencies of its plan: "
            f"{sorted(map(str, components.instances))} for {sorted(map(str, local))}"
        )
        assert not components.made and not components.held, "a locator starts with nothing made"
        self._plan = plan
        self._parent = parent
        self._components = components
        self._closed = False
        self._closing = threading.Lock()

    def __del__(self) -> None:
        try:
            held = self._components.held
        except AttributeError:
            # the constructor did not finish, so the locator never held anything
            return
        if held:
            keys = ", ".join(str(item.key) for item in held)
            warnings.warn(
                f"a locator was never closed, what its components acquired is not released: {keys}",
                ResourceWarning,
                stacklevel=2,
                source=self,
            )

    # ---- reading ----

    def _find(self, key: DIKey[object]) -> object:
        """The component of the key, here or in a parent, closed or not; `_Absent.ABSENT` if none."""
        at: Locator | None = self
        while at is not None:
            value = at._components.instances.get(key, _Absent.ABSENT)
            if value is not _Absent.ABSENT:
                return value
            at = at._parent
        return _Absent.ABSENT

    def _open(self) -> None:
        if self._closed:
            raise LocatorClosedError("the locator is closed")

    def get[T](self, key: DIKey[T] | type[T], name: str | None = None) -> T:
        """
        Return the component of a key, or of the key of a type with an optional name: one that
        this locator made or one of its parents.

        Raises `MissingInstanceError` when there is none: a locator holds what its plan needed for
        its roots, and a binding that no root reached made no component. Raises
        `LocatorClosedError` after the locator was closed.
        """
        wanted = _wanted(key, name)
        self._open()
        value = self._find(wanted)
        if value is _Absent.ABSENT:
            raise MissingInstanceError(wanted)
        return typing.cast(T, value)

    def find[T](self, key: DIKey[T] | type[T], name: str | None = None) -> T | None:
        """
        Return the component as `get` does, or `None` when there is none. A component that is
        `None` cannot be told apart from a missing one this way; `has` can. Raises
        `LocatorClosedError` after the locator was closed.
        """
        wanted = _wanted(key, name)
        self._open()
        value = self._find(wanted)
        return None if value is _Absent.ABSENT else typing.cast(T, value)

    def has(self, key: DIKey[object] | type[object], name: str | None = None) -> bool:
        """
        Report whether the locator, or one of its parents, has a component of the key. A closed
        locator has none.
        """
        wanted = _wanted(key, name)
        return not self._closed and self._find(wanted) is not _Absent.ABSENT

    def keys(self) -> tuple[DIKey[object], ...]:
        """
        The keys of the components that this locator made, in the order of their construction.
        What it takes from its parent, and the local dependencies of a run, are not listed.
        """
        return tuple(self._components.made)

    @property
    def plan(self) -> Plan:
        """The plan that the locator was produced from."""
        return self._plan

    @property
    def parent(self) -> Locator | None:
        """The locator that this one inherits from, if any."""
        return self._parent

    @property
    def closed(self) -> bool:
        """Whether the locator was closed."""
        return self._closed

    # ---- running functions ----

    def _arguments(self, functoid: Functoid[object]) -> dict[str, object]:
        """The arguments of a function that runs against the locator, by parameter name."""
        arguments: dict[str, object] = {}
        for param in functoid.params:
            value = self._find(param.key)
            if value is not _Absent.ABSENT:
                arguments[param.name] = value
            elif param.auto_logger:
                arguments[param.name] = logging.getLogger(functoid.name)
            elif not param.optional:
                error = MissingInstanceError(param.key)
                error.add_note(f"needed by the parameter {param.name!r} of {functoid.name}")
                raise error
        return arguments

    def run[R](self, fn: Callable[..., R]) -> R:
        """
        Call `fn` with the components that its parameters name, as a constructor would be called
        (see `Functoid.of`), and return its result. Nothing is released.

        An optional parameter without a component is absent: it receives its default, or `None`.
        A required one raises `MissingInstanceError`. A parameter that is an unnamed
        `logging.Logger` without a component receives the logger named after `fn`. An exception
        of `fn` propagates unchanged.

        Raises `LocatorClosedError` after the locator was closed, `DefinitionError` for a function
        whose parameters cannot be injected, and `DistageError` for a function declared with
        ``async def``: `run_async` awaits those.
        """
        self._open()
        functoid = Functoid.of(fn)
        if functoid.is_async:
            raise DistageError(
                f"{functoid.name} is declared with `async def`: run it with run_async()"
            )
        return functoid.call(self._arguments(functoid))

    @overload
    async def run_async[R](self, fn: Callable[..., Coroutine[Any, Any, R]]) -> R: ...

    @overload
    async def run_async[R](self, fn: Callable[..., R]) -> R: ...

    async def run_async(self, fn: Callable[..., object]) -> object:
        """Call `fn` as `run` does, and await its result if it is declared with ``async def``."""
        self._open()
        functoid = Functoid.of(fn)
        result = functoid.call(self._arguments(functoid))
        if functoid.is_async:
            return await typing.cast(Awaitable[object], result)
        return result

    # ---- releasing ----

    def _take(self, asynchronous: bool) -> list[Held]:
        """
        Close the locator and return what it held; nothing if it was closed already. The lock
        makes every release function belong to exactly one caller.
        """
        with self._closing:
            if self._closed:
                return []
            held = self._components.held
            if not asynchronous:
                waiting = [str(item.key) for item in held if item.release_async is not None]
                if waiting:
                    raise DistageError(
                        "the locator holds what is released asynchronously "
                        f"({', '.join(waiting)}): close it with `await locator.aclose()` "
                        "or `async with`"
                    )
            self._closed = True
            taken = list(held)
            held.clear()
            return taken

    def close(self) -> None:
        """
        Release everything the locator acquired, in the reverse order of acquisition. Every
        release function is called, whatever the others do; their failures are raised together
        afterwards as one `ReleaseError`, each with a note that names its key. An interrupt during
        a release continues after the remaining releases ran.

        Closing again does nothing. A second caller does not wait for the first: the locator
        counts as closed from the moment its closing starts.

        Raises `DistageError`, before anything is released, when the locator holds something that
        is released asynchronously: `aclose` releases both kinds.
        """
        complete(_release(self._take(asynchronous=False)))

    async def aclose(self) -> None:
        """
        Release everything as `close` does, and await what is released asynchronously. A resource
        from an async generator must be released in the event loop that acquired it.
        """
        await _release(self._take(asynchronous=True))

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        failure: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """
        Close the locator. If closing fails after the block raised an exception, the
        `ReleaseError` is raised from that exception; an interrupt or a cancellation continues
        instead, with a note about the failed releases.
        """
        try:
            self.close()
        except ReleaseError as cleanup:
            raise_after(failure, cleanup)

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        kind: type[BaseException] | None,
        failure: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Close the locator with `aclose`; a failure of closing is reported as ``with`` does."""
        try:
            await self.aclose()
        except ReleaseError as cleanup:
            raise_after(failure, cleanup)
