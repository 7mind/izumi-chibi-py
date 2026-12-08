"""The roles that come with the launcher: ``:help``, ``:all-tasks`` and ``:all-roles``."""

from __future__ import annotations

import asyncio
import dataclasses
import types
import typing
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Final

from izumi.distage import cli
from izumi.distage.bindings import Binding, BindingKind, FunctoidImpl, Module
from izumi.distage.functoid import Functoid
from izumi.distage.keys import DIKey
from izumi.distage.origin import Origin
from izumi.distage.roles.errors import Failures, RoleAppError
from izumi.distage.roles.info import RoleOutput
from izumi.distage.roles.role import (
    Bundled,
    RoleDescriptor,
    RoleService,
    RoleTag,
    RoleTask,
    Stop,
)
from izumi.distage.roles.running import Running, awaited

HELP_DESCRIPTOR: Final = RoleDescriptor(id="help", doc="show commandline help")
ALL_TASKS_DESCRIPTOR: Final = RoleDescriptor(
    id="all-tasks",
    doc="run all tasks of the application (but not the bundled ones), each with these arguments",
    free_args=True,
)
ALL_ROLES_DESCRIPTOR: Final = RoleDescriptor(
    id="all-roles",
    doc="run all services of the application (but not the bundled ones), each with these arguments",
    free_args=True,
)


@dataclass(frozen=True, slots=True, eq=False)
class TaskEntry:
    """
    An element of the set of all tasks of the application, which the launcher binds. `position`
    is that of the declaration in the module: a set has no order, so the entries carry it. A task
    with several conditional bindings has an entry for each that applies, under one id.
    """

    id: str
    position: int
    task: RoleTask


@dataclass(frozen=True, slots=True, eq=False)
class ServiceEntry:
    """An element of the set of all services of the application; see `TaskEntry`."""

    id: str
    position: int
    service: RoleService


def _depending_on[T](functoid: Functoid[T], key: DIKey[object]) -> Functoid[T]:
    """Return the functoid whose one parameter receives the component of `key`."""
    (param,) = functoid.params
    return dataclasses.replace(functoid, params=(dataclasses.replace(param, key=key),))


def task_entry(id: str, position: int, key: DIKey[object]) -> Functoid[TaskEntry]:
    """The functoid that makes the entry of the task that is the component of `key`."""

    def entry(role: RoleTask) -> TaskEntry:
        return TaskEntry(id, position, role)

    return _depending_on(Functoid.of(entry), key)


def service_entry(id: str, position: int, key: DIKey[object]) -> Functoid[ServiceEntry]:
    """The functoid that makes the entry of the service that is the component of `key`."""

    def entry(role: RoleService) -> ServiceEntry:
        return ServiceEntry(id, position, role)

    return _depending_on(Functoid.of(entry), key)


def _in_order[E: TaskEntry | ServiceEntry](entries: Iterable[E]) -> list[E]:
    """The entries in the order of their declaration, one per role."""
    by_id: dict[str, E] = {}
    for entry in sorted(entries, key=lambda entry: entry.position):
        by_id.setdefault(entry.id, entry)
    return list(by_id.values())


class Help(Bundled, RoleTask):
    """``:help`` prints the options of the launcher and of the application, the roles with their
    options, and the axes with their choices."""

    descriptor = HELP_DESCRIPTOR

    def __init__(self, schema: cli.ParserSchema, output: RoleOutput) -> None:
        self._schema = schema
        self._output = output

    @typing.override
    def start(self, args: cli.EntrypointArgs) -> None:
        """Print the help."""
        print(cli.make_docs(self._schema, colors=self._output.colors), file=self._output.stream)


class AllTasks(Bundled, RoleTask):
    """
    ``:all-tasks`` runs every task of the application, in the order of their declaration, each
    with the arguments of this role. A task that the command line names as well runs twice.
    """

    descriptor = ALL_TASKS_DESCRIPTOR

    def __init__(self, tasks: set[TaskEntry]) -> None:
        self._tasks = _in_order(tasks)

    @typing.override
    async def start(self, args: cli.EntrypointArgs) -> None:
        """Run the tasks one after another; the first failure ends the run."""
        for entry in self._tasks:
            # lets a cancellation that is pending arrive before the next task starts
            await asyncio.sleep(0)
            try:
                await awaited(entry.task.start(args))
            except Exception as error:
                raise RoleAppError.caused(f"task :{entry.id}", error) from error


async def _stop_all(running: list[Running], failures: Failures) -> None:
    """Stop the services in the reverse order of their start, each whatever the others do."""
    for service in reversed(running):
        if service.stop is None:
            continue
        try:
            await awaited(service.stop())
        except Exception as error:
            failures.add(RoleAppError.caused(f"service :{service.id}", error))
        except BaseException as stop:
            failures.add(stop)


class AllRoles(Bundled, RoleService):
    """
    ``:all-roles`` starts every service of the application, in the order of their declaration,
    each with the arguments of this role, and stops them in reverse. A service that the command
    line names as well runs twice.

    Once it has begun it starts all of them: a request to stop the application, by a signal or
    through the `ShutdownInitiator`, that arrives while they start takes effect when they have
    started. A cancellation of the launch does end the start: the services that run are stopped.
    """

    descriptor = ALL_ROLES_DESCRIPTOR

    def __init__(self, services: set[ServiceEntry]) -> None:
        self._services = _in_order(services)

    @typing.override
    async def start(self, args: cli.EntrypointArgs) -> Stop:
        """
        Start the services one after another. When one fails to start, those that run are stopped
        and the failures are raised together.
        """
        running: list[Running] = []
        failures = Failures.none()
        for entry in self._services:
            try:
                # lets a cancellation that is pending arrive before the next service starts
                await asyncio.sleep(0)
                stop = await awaited(entry.service.start(args))
            except Exception as error:
                failures.add(RoleAppError.caused(f"service :{entry.id}", error))
                break
            except BaseException as interruption:
                failures.add(interruption)
                break
            running.append(Running(entry.id, stop))
        if failures:
            await _stop_all(running, failures)
        failures.raise_if_any()

        async def stop_all() -> None:
            stopping = Failures.none()
            await _stop_all(running, stopping)
            stopping.raise_if_any()

        return stop_all


def origin_of(function: Callable[..., object]) -> Origin:
    """Where a function of the launcher is defined: the position of what the launcher binds."""
    assert isinstance(function, types.FunctionType), f"{function!r} is not a function"
    return Origin(function.__code__.co_filename, function.__code__.co_firstlineno)


def _bundled(role: type[RoleTask | RoleService]) -> Binding:
    """
    The binding of a bundled role to its constructor. It is made here and not with the DSL, whose
    position of a definition is the nearest caller outside the library: for a module that exists
    when the library is imported that would be whoever imported it.
    """
    constructor: Callable[..., object] = role
    return Binding(
        DIKey.of(role),
        BindingKind.MAKE,
        frozenset(),
        FunctoidImpl(Functoid.of(constructor)),
        origin_of(role.start),
        (RoleTag.of(role),),
    )


# The roles that come with the launcher, for an application to include.
BUNDLED_ROLES: Final = Module((_bundled(Help), _bundled(AllTasks), _bundled(AllRoles)))
