"""Helpers of the tests of provisioning."""

import abc
import asyncio
import dataclasses
import inspect
import typing
from collections.abc import Callable
from typing import Any

from izumi.distage import (
    Activation,
    Axis,
    DIKey,
    Functoid,
    Injector,
    Lifecycle,
    Locator,
    Module,
    ModuleDef,
    Plan,
    PlannerInput,
    Roots,
    StandardAxis,
    Subcontext,
)
from izumi.distage.lifecycle import Acquired

Repo = StandardAxis.Repo
Mode = StandardAxis.Mode
EMPTY = Activation.empty()

# ---- the fixtures of Gore's tests ----


class DSN(str):
    pass


class Logger:
    def __init__(self, prefix: str) -> None:
        self.prefix = prefix


class Repository:
    def get(self, id: int) -> str:
        raise NotImplementedError


class PgRepo(Repository):
    def __init__(self, dsn: DSN) -> None:
        self.dsn = dsn

    def get(self, id: int) -> str:
        return f"{self.dsn}/{id}"


class Service:
    def __init__(self, repo: Repository, log: Logger) -> None:
        self.repo = repo
        self.log = log


class Halt(BaseException):
    """What is not an `Exception`: it stands for an interrupt or a cancellation."""


# ---- helpers ----


def as_type(form: object) -> type[Any]:
    """Pass a type form that type checkers do not accept as a `type[T]`."""
    return typing.cast(type[Any], form)


def untyped(value: object) -> Any:
    """Pass an argument that the static signature refuses, to test what happens at run time."""
    return value


def key(form: object, name: str | None = None) -> DIKey[object]:
    """The key of a type form, as a key of anything."""
    return DIKey.of(as_type(form), name)


def s(name: str) -> DIKey[object]:
    """The key of the string component with that name."""
    return DIKey.of(str, name)


def here(offset: int) -> int:
    """Return the number of the line it is called on, plus `offset`."""
    frame = inspect.currentframe()
    assert frame is not None and frame.f_back is not None
    return frame.f_back.f_lineno + offset


class Journal:
    """Records what constructors and release functions did, in order."""

    def __init__(self) -> None:
        self.events: list[str] = []

    def add(self, event: str) -> None:
        self.events.append(event)

    def text(self) -> str:
        return ",".join(self.events)

    def reset(self) -> None:
        self.events.clear()


async def _suspended[R](value: R) -> R:
    """Give the event loop a turn before the value is there."""
    await asyncio.sleep(0)
    return value


async def _released_later[R](acquired: Acquired[R]) -> Acquired[R]:
    """Make an acquisition and its release wait for the event loop."""
    await asyncio.sleep(0)
    release = acquired.release
    assert release is not None

    async def release_later() -> None:
        await asyncio.sleep(0)
        release()

    return Acquired(acquired.value, None, release_later)


class World(abc.ABC):
    """
    One of the two ways to execute plans: on the calling thread, or in an event loop. A test that
    takes the fixture `world` runs in both, and builds its providers and resources through the
    world, so that in the event loop they are asynchronous and suspend.
    """

    is_async: bool

    @abc.abstractmethod
    def produce(self, injector: Injector, plan: Plan) -> Locator: ...

    @abc.abstractmethod
    def close(self, locator: Locator) -> None: ...

    @abc.abstractmethod
    def run_in[R](self, locator: Locator, fn: Callable[..., R]) -> R: ...

    @abc.abstractmethod
    def produce_run[R](
        self, injector: Injector, input: PlannerInput, fn: Callable[..., R]
    ) -> R: ...

    @abc.abstractmethod
    def sub_run[T, R](self, subcontext: Subcontext[T], fn: Callable[[T], R]) -> R: ...

    @abc.abstractmethod
    def provider[R](self, fn: Callable[..., R]) -> Functoid[R]:
        """The functoid of a function or a class."""

    @abc.abstractmethod
    def resource(
        self, acquire: Callable[..., str], release: Callable[[str], None], *deps: DIKey[object]
    ) -> Lifecycle[str]:
        """
        A resource: the parameters of `acquire` are injected, and it depends on the given keys
        besides.
        """

    def make(
        self,
        module: Module | ModuleDef,
        activation: Activation,
        *roots: DIKey[object] | type[object],
        injector: Injector | None = None,
    ) -> Locator:
        """Plan the roots and execute the plan."""
        used = Injector() if injector is None else injector
        return self.produce(
            used, used.plan(PlannerInput([module], Roots.target(*roots), activation))
        )

    def res(self, journal: Journal, name: str, *deps: str) -> Lifecycle[str]:
        """
        A resource whose component is its name: it records ``open name`` and ``close name`` and
        depends on the named string components.
        """

        def acquire() -> str:
            journal.add(f"open {name}")
            return name

        def release(value: str) -> None:
            journal.add(f"close {value}")

        return self.resource(acquire, release, *(s(dep) for dep in deps))

    def bind_res(self, module: ModuleDef, journal: Journal, name: str, *deps: str) -> None:
        """Bind the named string component to the resource of `res`."""
        module.make(str).named(name).using().from_resource(self.res(journal, name, *deps))


def depending[R](lifecycle: Lifecycle[R], *deps: DIKey[object]) -> Lifecycle[R]:
    """The lifecycle with further dependencies, which are constructed before it is acquired."""
    return dataclasses.replace(lifecycle, acquire=lifecycle.acquire.add_dependency(*deps))


class SyncWorld(World):
    is_async = False

    def produce(self, injector: Injector, plan: Plan) -> Locator:
        return injector.produce(plan)

    def close(self, locator: Locator) -> None:
        locator.close()

    def run_in[R](self, locator: Locator, fn: Callable[..., R]) -> R:
        return locator.run(fn)

    def produce_run[R](self, injector: Injector, input: PlannerInput, fn: Callable[..., R]) -> R:
        return injector.produce_run(input, fn)

    def sub_run[T, R](self, subcontext: Subcontext[T], fn: Callable[[T], R]) -> R:
        return subcontext.produce_run(fn)

    def provider[R](self, fn: Callable[..., R]) -> Functoid[R]:
        return Functoid.of(fn)

    def resource(
        self, acquire: Callable[..., str], release: Callable[[str], None], *deps: DIKey[object]
    ) -> Lifecycle[str]:
        return depending(Lifecycle.make(acquire, release), *deps)


class AsyncWorld(World):
    is_async = True

    def __init__(self, runner: asyncio.Runner) -> None:
        self.runner = runner

    def produce(self, injector: Injector, plan: Plan) -> Locator:
        return self.runner.run(injector.produce_async(plan))

    def close(self, locator: Locator) -> None:
        self.runner.run(locator.aclose())

    def run_in[R](self, locator: Locator, fn: Callable[..., R]) -> R:
        return self.runner.run(locator.run_async(fn))

    def produce_run[R](self, injector: Injector, input: PlannerInput, fn: Callable[..., R]) -> R:
        return self.runner.run(injector.produce_run_async(input, fn))

    def sub_run[T, R](self, subcontext: Subcontext[T], fn: Callable[[T], R]) -> R:
        return self.runner.run(subcontext.produce_run_async(fn))

    def provider[R](self, fn: Callable[..., R]) -> Functoid[R]:
        return Functoid.of(fn).map_async(_suspended)

    def resource(
        self, acquire: Callable[..., str], release: Callable[[str], None], *deps: DIKey[object]
    ) -> Lifecycle[str]:
        made = Lifecycle.make(acquire, release)
        return depending(Lifecycle(made.acquire.map_async(_released_later), True), *deps)


def make_axis(name: str, choices: list[str]) -> type[Axis]:
    """Declare an axis at run time."""
    declare: Any = Axis
    axis: type[Axis] = declare(name, choices)
    return axis


class BadMessage(Exception):
    """An exception whose text cannot be built."""

    def __str__(self) -> str:
        raise ValueError("the message of this exception cannot be built")


class NoNotes(Exception):
    """An exception that takes no notes."""

    def add_note(self, note: str) -> None:
        raise TypeError(f"this exception takes no notes, not even {note!r}")
