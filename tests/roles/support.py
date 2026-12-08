"""Helpers of the tests of roles: roles that record what they do, and launches that are observed."""

import asyncio
import dataclasses
import enum
import inspect
import io
import logging
import signal
import typing
from collections.abc import Callable, Coroutine, Sequence
from dataclasses import dataclass
from typing import Any

from izumi.distage import Axis, DIKey, Functoid, Lifecycle, ModuleDef, cli
from izumi.distage.roles import (
    RoleAppError,
    RoleAppMain,
    RoleDescriptor,
    RoleKind,
    RoleService,
    RoleTag,
    RoleTask,
    Stop,
)

# How long a test waits for something that must happen, in seconds.
PATIENCE = 20.0


class Repo(Axis):
    Prod = enum.auto()
    Dummy = enum.auto()


class World(Axis):
    Real = enum.auto()
    Mock = enum.auto()


class Region(Axis):
    """An axis whose name and whose choices are written in mixed case."""

    EuWest = enum.auto()
    UsEast = enum.auto()

    @classmethod
    def axis_name(cls) -> str:
        return "DataRegion"

    @property
    def choice_name(self) -> str:
        return self.name


class Halt(BaseException):
    """What is not an `Exception`: it stands for an interrupt."""


class Journal:
    """Records what the roles and the resources of a test do, in order."""

    def __init__(self) -> None:
        self.events: list[str] = []

    def add(self, event: str) -> None:
        self.events.append(event)

    def reset(self) -> None:
        self.events.clear()


def describe(args: cli.EntrypointArgs) -> str:
    """Render arguments compactly: free arguments, then values, then flags."""
    parts = [*args.free_args]
    parts.extend(f"{value.name}={value.value}" for value in args.values)
    parts.extend(f"-{flag.name}" for flag in args.flags)
    return ",".join(parts)


OPT_PORT = cli.arg("port", "the port", "<n>", short="p")
OPT_FORCE = cli.flag("force", "do it anyway", short="f")
ROLE_OPTIONS = cli.ParserDef(OPT_PORT, OPT_FORCE)


def descriptor(id: str) -> RoleDescriptor:
    return RoleDescriptor(id=id, doc=f"the role {id}", options=ROLE_OPTIONS, free_args=True)


type Work = Callable[[cli.EntrypointArgs], None]
type Hook = Callable[[], None]


class SyncTask(RoleTask):
    """A task that records its start and then does `work`, if it has any."""

    def __init__(self, journal: Journal, id: str, work: Work | None) -> None:
        self.journal = journal
        self.id = id
        self.work = work

    def start(self, args: cli.EntrypointArgs) -> None:
        self.journal.add(f"task {self.id}({describe(args)})")
        if self.work is not None:
            self.work(args)


class AsyncTask(RoleTask):
    """The same task with a start that suspends."""

    def __init__(self, journal: Journal, id: str, work: Work | None) -> None:
        self.journal = journal
        self.id = id
        self.work = work

    async def start(self, args: cli.EntrypointArgs) -> None:
        self.journal.add(f"task {self.id}({describe(args)})")
        await asyncio.sleep(0)
        if self.work is not None:
            self.work(args)


class SyncService(RoleService):
    """A service that records its start and its stop and calls the hooks it was given."""

    def __init__(
        self, journal: Journal, id: str, on_start: Hook | None, on_stop: Hook | None
    ) -> None:
        self.journal = journal
        self.id = id
        self.on_start = on_start
        self.on_stop = on_stop

    def start(self, args: cli.EntrypointArgs) -> Stop:
        self.journal.add(f"start {self.id}({describe(args)})")
        if self.on_start is not None:
            self.on_start()
        return self.stop

    def stop(self) -> None:
        self.journal.add(f"stop {self.id}")
        if self.on_stop is not None:
            self.on_stop()


class AsyncService(RoleService):
    """The same service with a start and a stop that suspend."""

    def __init__(
        self, journal: Journal, id: str, on_start: Hook | None, on_stop: Hook | None
    ) -> None:
        self.journal = journal
        self.id = id
        self.on_start = on_start
        self.on_stop = on_stop

    async def start(self, args: cli.EntrypointArgs) -> Stop:
        self.journal.add(f"start {self.id}({describe(args)})")
        await asyncio.sleep(0)
        if self.on_start is not None:
            self.on_start()
        return self.stop

    async def stop(self) -> None:
        self.journal.add(f"stop {self.id}")
        await asyncio.sleep(0)
        if self.on_stop is not None:
            self.on_stop()


class NothingToStop(RoleService):
    """A service that returns no stop function."""

    def __init__(self, journal: Journal, id: str) -> None:
        self.journal = journal
        self.id = id

    @typing.override
    def start(self, args: cli.EntrypointArgs) -> None:
        self.journal.add(f"start {self.id}")


def task_key(id: str) -> DIKey[object]:
    return DIKey.of(RoleTask, id)


def service_key(id: str) -> DIKey[object]:
    return DIKey.of(RoleService, id)


def s(name: str) -> DIKey[object]:
    """The key of the string component with that name."""
    return DIKey.of(str, name)


def declare_task(
    module: ModuleDef, role: RoleTask, id: str, *deps: DIKey[object], tags: Sequence[Axis] = ()
) -> None:
    """Declare the task under the key ``RoleTask@id``, depending on the given keys."""
    made = Functoid.pure(role).add_dependency(*deps)
    tag = RoleTag(descriptor(id), RoleKind.TASK)
    module.make(RoleTask).named(id).annotated(tag).tagged(*tags).using().functoid(made)


def declare_service(
    module: ModuleDef, role: RoleService, id: str, *deps: DIKey[object], tags: Sequence[Axis] = ()
) -> None:
    """Declare the service under the key ``RoleService@id``, depending on the given keys."""
    made = Functoid.pure(role).add_dependency(*deps)
    tag = RoleTag(descriptor(id), RoleKind.SERVICE)
    module.make(RoleService).named(id).annotated(tag).tagged(*tags).using().functoid(made)


def depending[R](lifecycle: Lifecycle[R], *deps: DIKey[object]) -> Lifecycle[R]:
    """The lifecycle with further dependencies, which are constructed before it is acquired."""
    return dataclasses.replace(lifecycle, acquire=lifecycle.acquire.add_dependency(*deps))


@dataclass(frozen=True)
class Flavour:
    """
    One of the two ways to write roles: plain, or ``async def`` with a suspension in every
    method. A test that takes the fixture `flavour` runs with both.
    """

    is_async: bool

    def __str__(self) -> str:
        return "async" if self.is_async else "sync"

    def new_task(self, journal: Journal, id: str, work: Work | None = None) -> RoleTask:
        return AsyncTask(journal, id, work) if self.is_async else SyncTask(journal, id, work)

    def new_service(
        self, journal: Journal, id: str, on_start: Hook | None = None, on_stop: Hook | None = None
    ) -> RoleService:
        if self.is_async:
            return AsyncService(journal, id, on_start, on_stop)
        return SyncService(journal, id, on_start, on_stop)

    def task(
        self,
        module: ModuleDef,
        journal: Journal,
        id: str,
        *deps: DIKey[object],
        work: Work | None = None,
    ) -> None:
        """Declare a task under the key ``RoleTask@id`` that depends on the given keys."""
        declare_task(module, self.new_task(journal, id, work), id, *deps)

    def service(
        self,
        module: ModuleDef,
        journal: Journal,
        id: str,
        *deps: DIKey[object],
        on_start: Hook | None = None,
        on_stop: Hook | None = None,
    ) -> None:
        """Declare a service under the key ``RoleService@id`` that depends on the given keys."""
        declare_service(module, self.new_service(journal, id, on_start, on_stop), id, *deps)

    def resource(
        self, module: ModuleDef, journal: Journal, name: str, *deps: DIKey[object]
    ) -> None:
        """
        Bind the string component of that name to a resource that records ``open name`` and
        ``close name`` and depends on the given keys.
        """
        lifecycle: Lifecycle[str]
        if self.is_async:

            async def acquire_later() -> str:
                await asyncio.sleep(0)
                journal.add(f"open {name}")
                return name

            async def release_later(value: str) -> None:
                await asyncio.sleep(0)
                journal.add(f"close {value}")

            lifecycle = Lifecycle.make(acquire_later, release_later)
        else:

            def acquire() -> str:
                journal.add(f"open {name}")
                return name

            def release(value: str) -> None:
                journal.add(f"close {value}")

            lifecycle = Lifecycle.make(acquire, release)
        module.make(str).named(name).using().from_resource(depending(lifecycle, *deps))


SYNC = Flavour(False)
ASYNC = Flavour(True)


class Unprintable(Exception):
    """An exception whose text cannot be built."""

    def __str__(self) -> str:
        raise RuntimeError("this exception has no text")


class UnprintableRoleError(RoleAppError):
    """An error of the launcher's own kind whose text cannot be built."""

    def __str__(self) -> str:
        raise RuntimeError("this error has no text")


def cancel_launch() -> None:
    """Request the cancellation of the task that runs the launch, from a role."""
    task = asyncio.current_task()
    assert task is not None
    task.cancel()


def fail(error: BaseException) -> Hook:
    """A hook that raises the error."""

    def hook() -> None:
        raise error

    return hook


def here(offset: int) -> int:
    """Return the number of the line it is called on, plus `offset`."""
    frame = inspect.currentframe()
    assert frame is not None and frame.f_back is not None
    return frame.f_back.f_lineno + offset


def untyped(value: object) -> Any:
    """Pass an argument that the static signature refuses, to test what happens at run time."""
    return value


# ---- observed launches ----


@dataclass(frozen=True)
class Surroundings:
    """What a launch must leave as it found it: the root logger and the handlers of the signals."""

    handlers: tuple[logging.Handler, ...]
    level: int
    signals: tuple[object, ...]

    @staticmethod
    def now() -> "Surroundings":
        root = logging.getLogger()
        return Surroundings(
            tuple(root.handlers),
            root.level,
            (signal.getsignal(signal.SIGINT), signal.getsignal(signal.SIGTERM)),
        )


async def other_tasks() -> list[str]:
    """The tasks of the running event loop besides the one that asks."""
    return [repr(task) for task in asyncio.all_tasks() if task is not asyncio.current_task()]


@dataclass(frozen=True)
class Result:
    stdout: str
    stderr: str
    error: BaseException | None

    def raised[E: BaseException](self, kind: type[E]) -> E:
        assert isinstance(self.error, kind), f"{self.error!r} is not a {kind.__name__}"
        return self.error


def launch(app: RoleAppMain, *args: str, wait: bool = False) -> Result:
    """
    Launch the application in an event loop of its own and stop it as soon as its services have
    started, unless it is to `wait`. Whatever way the launch ends, it must leave nothing behind:
    no handler on the root logger, no handler of a signal, no task in the event loop.
    """
    out, log = io.StringIO(), io.StringIO()
    before = Surroundings.now()
    error: BaseException | None = None

    async def bounded() -> None:
        async with asyncio.timeout(PATIENCE):
            await app.run_async(args, stdout=out, stderr=log, exit_immediately=not wait)

    with asyncio.Runner() as runner:
        try:
            runner.run(bounded())
        except TimeoutError:
            raise AssertionError(f"the launch did not end; log:\n{log.getvalue()}") from None
        except (Exception, Halt) as failure:
            error = failure
        leftover = runner.run(other_tasks())
    assert leftover == [], f"the launch left tasks behind: {leftover}"
    assert Surroundings.now() == before, "the launch changed the root logger or a signal handler"
    return Result(out.getvalue(), log.getvalue(), error)


def must_launch(app: RoleAppMain, *args: str, wait: bool = False) -> Result:
    """Launch the application and expect it to succeed."""
    result = launch(app, *args, wait=wait)
    assert result.error is None, f"launch{args} failed: {result.error!r}\nlog:\n{result.stderr}"
    return result


def refused(app: RoleAppMain, args: Sequence[str], *parts: str) -> Result:
    """Launch the application and expect a failure whose message has all the given parts."""
    result = launch(app, *args)
    assert result.error is not None, f"launch{tuple(args)} succeeded; log:\n{result.stderr}"
    message = str(result.error)
    for part in parts:
        assert part in message, f"launch{tuple(args)}: the error lacks {part!r}:\n{message}"
    return result


class Background:
    """A launch that runs as a task of the event loop of the test, until something stops it."""

    def __init__(self, app: RoleAppMain, *args: str, exit_immediately: bool = False) -> None:
        self.out = io.StringIO()
        self.log = io.StringIO()
        self.task = asyncio.ensure_future(
            app.run_async(args, stdout=self.out, stderr=self.log, exit_immediately=exit_immediately)
        )

    async def outcome(self) -> BaseException | None:
        """Wait for the end of the launch and return what it raised, if anything."""
        try:
            await asyncio.wait_for(asyncio.shield(self.task), PATIENCE)
        except TimeoutError:
            raise AssertionError(f"the launch did not end; log:\n{self.log.getvalue()}") from None
        except (Exception, asyncio.CancelledError, Halt) as failure:
            return failure
        return None

    async def still_runs(self) -> bool:
        """Give the launch some time and tell whether it is still running."""
        await asyncio.sleep(0.05)
        return not self.task.done()


def observed(scenario: Callable[[], Coroutine[Any, Any, None]]) -> None:
    """
    Run a scenario in an event loop of its own. The launches of the scenario must leave nothing
    behind: no handler on the root logger, no handler of a signal, no task in the event loop.
    """
    before = Surroundings.now()
    with asyncio.Runner() as runner:
        runner.run(scenario())
        leftover = runner.run(other_tasks())
    assert leftover == [], f"the scenario left tasks behind: {leftover}"
    assert Surroundings.now() == before, "a launch changed the root logger or a signal handler"


async def reached(event: asyncio.Event, what: str) -> None:
    """Wait until the event is set."""
    try:
        await asyncio.wait_for(event.wait(), PATIENCE)
    except TimeoutError:
        raise AssertionError(f"timed out waiting for {what}") from None
