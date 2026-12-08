"""Subcontexts: scopes of a plan that are run on demand."""

from __future__ import annotations

import typing
from collections.abc import AsyncIterator, Awaitable, Callable, Coroutine, Iterator, Mapping
from contextlib import asynccontextmanager, contextmanager
from typing import Any, overload

from izumi.distage.errors import DistageError, SubcontextError
from izumi.distage.functoid import CallableKind, callable_kind, callable_name
from izumi.distage.keys import DIKey
from izumi.distage.locator import Locator, complete
from izumi.distage.plan import Plan, StepKind

type Execute = Callable[
    [Plan, Locator | None, Mapping[DIKey[object], object], bool],
    Coroutine[object, None, Locator],
]
"""
The execution of a plan into a new locator, as `izumi.distage._provision.execute` does it: under
a parent locator, with the local dependencies of the plan, awaiting or refusing what is
asynchronous. A subcontext is handed the function, because the execution of plans is what makes
subcontexts.
"""


class Subcontext[T]:
    """
    Makes a ``T`` on demand, any number of times, each time with components of its own: the
    handling of one request, one job, one session.

    A subcontext is bound under the key ``Subcontext[T]`` with ``make_subcontext(T)`` and a module
    of its own. It is a component like any other; whoever receives it starts runs::

        with handler.provide(Request, request).produce() as handle:
            handle.serve()

    Every run constructs what the ``T`` needs from the module of the subcontext, with the values
    given by `provide` as its local dependencies, and releases what it constructed when the run
    ends. What that module does not bind comes from the surrounding module: it is constructed
    once, with the locator that holds the subcontext, and is shared by all runs.

    A subcontext is immutable, `provide` returns a new one, and it may be used from several
    threads at once. Its runs end with `LocatorClosedError` once the locator that holds it is
    closed.
    """

    __slots__ = ("_declared", "_execute", "_key", "_parent", "_plan", "_provided", "_result")

    def __init__(
        self,
        key: DIKey[object],
        declared: tuple[DIKey[object], ...],
        result: DIKey[T],
        plan: Plan,
        parent: Locator,
        execute: Execute,
        provided: Mapping[DIKey[object], object],
    ) -> None:
        """
        Not part of the API: subcontexts are made by executing plans. `plan` is the plan of one
        run, whose root is `result`; `parent` is the locator that holds the subcontext; `declared`
        are its local dependencies and `provided` the values given so far.
        """
        assert provided.keys() <= set(declared), f"{key}: values for undeclared local dependencies"
        assert plan.roots == (result,), f"{key}: the plan of a run makes {plan.roots}, not {result}"
        self._key = key
        self._declared = declared
        self._result = result
        self._plan = plan
        self._parent = parent
        self._execute = execute
        self._provided = dict(provided)

    def provide[V](self, key: DIKey[V] | type[V], value: V) -> Subcontext[T]:
        """
        Return the subcontext with the local dependency of the key, or of the unnamed key of a
        type, given: its runs use `value` as the component of that key.

        Raises `SubcontextError` for a key that is not declared as a local dependency and for one
        that was given before.
        """
        wanted: DIKey[object] = key if isinstance(key, DIKey) else DIKey.of(key)
        if wanted not in self._declared:
            declared = ", ".join(str(local) for local in self._declared) or "none"
            raise SubcontextError(
                f"{self._key}: {wanted} is not declared as a local dependency (declared: {declared})"
            )
        if wanted in self._provided:
            raise SubcontextError(f"{self._key}: the local dependency {wanted} is given twice")
        return Subcontext(
            self._key,
            self._declared,
            self._result,
            self._plan,
            self._parent,
            self._execute,
            {**self._provided, wanted: value},
        )

    def _run(self, may_await: bool) -> Coroutine[object, None, Locator]:
        """
        Start a run: the execution of its plan into a child of the locator that holds the
        subcontext. A local dependency that the run needs and that is not given is refused here,
        before anything runs; one that is given and not needed is left out.
        """
        needed = [step.key for step in self._plan.steps if step.kind is StepKind.LOCAL]
        missing = [str(local) for local in needed if local not in self._provided]
        if missing:
            noun = "dependency" if len(missing) == 1 else "dependencies"
            verb = "is" if len(missing) == 1 else "are"
            raise SubcontextError(
                f"{self._key}: the local {noun} {', '.join(missing)} {verb} not given: "
                "give every local dependency with provide()"
            )
        local = {key: self._provided[key] for key in needed}
        return self._execute(self._plan, self._parent, local, may_await)

    @contextmanager
    def produce(self) -> Iterator[T]:
        """
        Run the subcontext for the duration of a ``with`` block: the block receives the ``T``,
        and what the run constructed is released when the block ends, as ``with locator:``
        releases.

        Entering raises `SubcontextError` when a local dependency that the run needs is not
        given, `LocatorClosedError` when the locator that holds the subcontext is closed,
        `ProvisioningError` when a constructor of the run fails, and `DistageError` when the run
        needs an event loop: `produce_async` is for those.
        """
        with complete(self._run(may_await=False)) as child:
            yield child.get(self._result)

    def produce_run[R](self, fn: Callable[[T], R]) -> R:
        """
        Run the subcontext, call `fn` with the ``T`` and return its result; what the run
        constructed is released when `fn` returns or raises. An exception of `fn` propagates
        unchanged; if releasing fails as well, the `ReleaseError` is raised from it.

        Raises what entering `produce` raises, and `DistageError` for a function declared with
        ``async def``: `produce_run_async` awaits those.
        """
        if callable_kind(fn) is CallableKind.COROUTINE:
            raise DistageError(
                f"{self._key}: {callable_name(fn)} is declared with `async def`: "
                "run it with produce_run_async()"
            )
        with self.produce() as value:
            return fn(value)

    @asynccontextmanager
    async def produce_async(self) -> AsyncIterator[T]:
        """
        Run the subcontext for the duration of an ``async with`` block, as `produce` does for a
        ``with`` block, awaiting what is asynchronous in constructing and in releasing.
        """
        async with await self._run(may_await=True) as child:
            yield child.get(self._result)

    @overload
    async def produce_run_async[R](self, fn: Callable[[T], Coroutine[Any, Any, R]]) -> R: ...

    @overload
    async def produce_run_async[R](self, fn: Callable[[T], R]) -> R: ...

    async def produce_run_async(self, fn: Callable[[T], object]) -> object:
        """
        Run the subcontext and call `fn` as `produce_run` does, awaiting what is asynchronous;
        the result of a function declared with ``async def`` is awaited. A `StopIteration` that
        `fn` raises arrives as a `RuntimeError` raised from it, because it cannot leave a
        coroutine (PEP 479).
        """
        async with self.produce_async() as value:
            result = fn(value)
            if callable_kind(fn) is CallableKind.COROUTINE:
                return await typing.cast(Awaitable[object], result)
            return result
