"""The launcher: an application of roles, and what one launch of it does."""

from __future__ import annotations

import asyncio
import io
import logging
import os
import signal
import sys
import typing
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from types import FrameType
from typing import Final, TextIO, assert_never

from izumi.distage import cli
from izumi.distage.axis import Activation, Axis
from izumi.distage.bindings import (
    Binding,
    BindingKind,
    FunctoidImpl,
    Module,
    ModuleBuilder,
    ValueImpl,
)
from izumi.distage.errors import DefinitionError
from izumi.distage.injector import Injector
from izumi.distage.keys import DIKey
from izumi.distage.locator import Locator, error_text
from izumi.distage.origin import Origin
from izumi.distage.planner_input import PlannerInput
from izumi.distage.roles.activation import parse_choices, unset_axes
from izumi.distage.roles.bundled import (
    ServiceEntry,
    TaskEntry,
    origin_of,
    service_entry,
    task_entry,
)
from izumi.distage.roles.check import parse_exclusions, select_roles
from izumi.distage.roles.errors import Failures, RoleAppError, failure_text
from izumi.distage.roles.info import (
    ActivationInfo,
    AppInfo,
    RoleBinding,
    RoleOutput,
    RolesInfo,
    RoleVariant,
    discover,
    format_axes,
    role_list,
)
from izumi.distage.roles.logs import (
    DEFAULT_LEVEL,
    LogFormat,
    launch_logging,
    parse_format,
    parse_level,
)
from izumi.distage.roles.role import RoleKind, RoleService, RoleTask
from izumi.distage.roles.running import Running, awaited
from izumi.distage.roles.shutdown import LaunchShutdown, ShutdownInitiator
from izumi.distage.roots import Roots
from izumi.distage.verify import Report

# The options of the launcher.
OPTION_LOG_LEVEL: Final = cli.arg(
    "log-level-root", "root log level", "{trace|debug|info|warn|error|critical}", short="ll"
)
OPTION_LOG_FORMAT: Final = cli.arg("log-format", "log format", "{text|json}", short="lf")
OPTION_USE: Final = cli.arg(
    "use", "activate a choice on functionality axis", "<axis>:<choice>", short="u"
)
LAUNCHER_OPTIONS: Final = cli.ParserDef(OPTION_LOG_LEVEL, OPTION_LOG_FORMAT, OPTION_USE)

_TRY_HELP: Final = "Try ':help' to get application specific help"
_DEFAULT_PROGRAM: Final = "launcher"
_DEFAULT_TITLE: Final = "role application launcher"
# What asks an application to stop.
_STOP_SIGNALS: Final = (signal.SIGINT, signal.SIGTERM)
_FAILURE_STATUS: Final = 1
# The variables that say whether a terminal shows colors.
_NO_COLOR: Final = "NO_COLOR"
_TERM: Final = "TERM"
_DUMB_TERMINAL: Final = "dumb"

_log: Final = logging.getLogger("izumi.distage.roles")

# What `signal.getsignal` returns.
type _SignalHandler = Callable[[int, FrameType | None], object] | int | signal.Handlers | None


def _shows_colors(stream: TextIO) -> bool:
    if os.environ.get(_NO_COLOR, "") != "" or os.environ.get(_TERM) == _DUMB_TERMINAL:
        return False
    return stream.isatty()


def _with_required(
    named: Sequence[cli.RoleArgs], required: Sequence[cli.RoleArgs]
) -> tuple[cli.RoleArgs, ...]:
    """Add the required roles that the command line does not name, each once."""
    roles = {role.role: role for role in named}
    for role in required:
        roles.setdefault(role.role, role)
    return tuple(roles.values())


def _ids(roles: Sequence[RoleBinding]) -> list[str]:
    return [role.descriptor.id for role in roles]


@dataclass(frozen=True, slots=True)
class _Parts:
    """The values that the launcher puts into the module of the application."""

    args: cli.RoleAppArgs
    info: RolesInfo
    axes: tuple[type[Axis], ...]
    app: AppInfo
    output: RoleOutput
    shutdown: ShutdownInitiator
    schema: cli.ParserSchema


def _provided[T](tpe: type[T], value: T, origin: Origin) -> Binding:
    return Binding(DIKey.of(tpe), BindingKind.MAKE, frozenset(), ValueImpl(value), origin, ())


def _launcher_module(parts: _Parts, variants: Sequence[RoleVariant]) -> Module:
    """
    What the launcher provides to an application: the values of the launch, and the sets of all
    tasks and of all services of the application, for ``:all-tasks`` and ``:all-roles``. An
    element of those exists under the condition of the binding it stands for.
    """
    origin = origin_of(_launcher_module)
    tasks, services = DIKey.of(set[TaskEntry]), DIKey.of(set[ServiceEntry])
    bindings = [
        _provided(cli.RoleAppArgs, parts.args, origin),
        _provided(RolesInfo, parts.info, origin),
        _provided(ActivationInfo, ActivationInfo(parts.axes), origin),
        _provided(AppInfo, parts.app, origin),
        _provided(ShutdownInitiator, parts.shutdown, origin),
        _provided(RoleOutput, parts.output, origin),
        _provided(cli.ParserSchema, parts.schema, origin),
        Binding(tasks, BindingKind.SET, frozenset(), None, origin, ()),
        Binding(services, BindingKind.SET, frozenset(), None, origin, ()),
    ]
    for variant in variants:
        role, declared = variant.role, variant.binding
        if role.bundled:
            continue
        key: DIKey[object]
        entry: FunctoidImpl
        match role.kind:
            case RoleKind.TASK:
                key = tasks
                entry = FunctoidImpl(task_entry(role.descriptor.id, variant.position, role.key))
            case RoleKind.SERVICE:
                key = services
                entry = FunctoidImpl(service_entry(role.descriptor.id, variant.position, role.key))
            case _:
                assert_never(role.kind)
        bindings.append(
            Binding(key, BindingKind.ELEMENT, declared.tags, entry, declared.origin, ())
        )
    return Module(tuple(bindings))


@dataclass(frozen=True, slots=True)
class _RunConfig:
    """How a launch runs: where roles print, where the log goes, and when it ends."""

    stdout: TextIO
    stderr: TextIO
    # stop the services as soon as all of them have started
    exit_immediately: bool
    # SIGINT and SIGTERM ask the application to stop: the launch of a program
    signals: bool


@dataclass(frozen=True, slots=True)
class _Prepared:
    """What is decided before anything is constructed."""

    args: cli.RoleAppArgs  # with the required roles
    level: int
    format: LogFormat
    info: RolesInfo
    activation: Activation
    module: Module
    shutdown: LaunchShutdown


@dataclass(slots=True, eq=False)
class _Requests:
    """
    The requests to stop that a launch waits for. `wake` is set by a signal and by the
    `ShutdownInitiator`. `signal` is the signal that asked the application to stop, if one did.
    `cancellation_stops` says that the event loop cannot handle signals, so that an interrupt
    arrives as the cancellation of the launch and, while the launch waits, means a request to stop.
    """

    wake: asyncio.Event
    signal: signal.Signals | None
    cancellation_stops: bool


@contextmanager
def _signals(requests: _Requests) -> Iterator[None]:
    """
    Make SIGINT and SIGTERM requests to stop for the duration of the block. The first signal is
    the request and ends the handling: a second one has its default effect. When the block ends,
    the handlers that the signals had before are back.
    """
    loop = asyncio.get_running_loop()
    # the handlers to put back, for the signals whose handling was taken over
    previous: dict[signal.Signals, _SignalHandler] = {}
    handled: list[signal.Signals] = []

    def release() -> None:
        while handled:
            loop.remove_signal_handler(handled.pop())

    def on_signal(number: signal.Signals) -> None:
        requests.signal = number
        release()
        requests.wake.set()

    try:
        try:
            for number in _STOP_SIGNALS:
                before = signal.getsignal(number)
                loop.add_signal_handler(number, on_signal, number)
                handled.append(number)
                previous[number] = before
        except NotImplementedError:
            # an event loop without signal handling, as on Windows
            requests.cancellation_stops = True
        yield
    finally:
        release()
        for number, handler in previous.items():
            # None stands for a handler that was not installed from Python: it cannot be set
            if handler is not None:
                signal.signal(number, handler)


@dataclass(frozen=True, slots=True)
class _Entrypoint:
    """A role of a launch: its declaration, its arguments and the component that is the role."""

    role: RoleBinding
    args: cli.EntrypointArgs
    instance: object

    @property
    def id(self) -> str:
        return self.role.descriptor.id


@dataclass(frozen=True, slots=True)
class _Launch:
    """One launch, from the plan to the release of what was acquired."""

    app: AppInfo
    prepared: _Prepared
    config: _RunConfig
    requests: _Requests

    async def run(self) -> None:
        prepared = self.prepared
        named = {"application": self.app.name, "version": self.app.version}
        _log.info(
            "Application is about to start",
            extra={field: value for field, value in named.items() if value is not None},
        )
        _log.info(
            "Roles",
            extra={
                "launching": _ids(prepared.info.required),
                "available": _ids(prepared.info.available),
            },
        )
        unset = unset_axes(prepared.module.axes(), prepared.activation)
        if unset:
            _log.warning(
                "Some axes have no choice, neither on the command line nor by default",
                extra={"axes": format_axes(unset)},
            )
        injector = Injector()
        roots = Roots.target(*(role.key for role in prepared.info.required))
        plan = injector.plan(PlannerInput([prepared.module], roots, prepared.activation))
        _log.info(
            "Planning finished",
            extra={"activation": str(prepared.activation), "steps": len(plan.steps)},
        )
        _log.debug("Plan", extra={"plan": str(plan)})

        locator = await injector.produce_async(plan)
        failures = Failures.none()
        try:
            await self._roles(locator, failures)
        except BaseException as failure:
            failures.add(failure)
        # A cancellation that ended the roles was delivered by now, and one that is pending is
        # delivered next, so neither interrupts the release. One that is requested later is
        # delivered to whatever is awaited then.
        await self._deliver_pending(failures)
        try:
            await locator.aclose()
        except BaseException as failure:
            failures.add(failure)
        _log.info("Application finished")
        # read last: a cause that is given while the application is stopped counts as well
        cause = prepared.shutdown.end()
        if cause is not None:
            failures.add_cause(cause)
        failures.raise_if_any()

    async def _deliver_pending(self, failures: Failures) -> None:
        """
        Let the event loop run once before stopping or releasing begins, as
        `Injector.produce_async` does before it hands over its locator. A cancellation that a
        role requested without waiting afterwards is delivered here, and not to the first stop or
        release that waits.
        """
        try:
            await asyncio.sleep(0)
        except BaseException as interruption:
            failures.add(interruption)

    async def _roles(self, locator: Locator, failures: Failures) -> None:
        """
        Run the tasks, then start the services, wait, and stop the services. A failure that ends
        the roles is raised; what goes wrong while the services are stopped is added to `failures`.
        """
        entrypoints = [
            _Entrypoint(role, args.role_parameters, locator.get(role.key))
            for role, args in zip(
                self.prepared.info.required, self.prepared.args.roles, strict=True
            )
        ]
        tasks = [entry for entry in entrypoints if entry.role.kind is RoleKind.TASK]
        services = [entry for entry in entrypoints if entry.role.kind is RoleKind.SERVICE]

        _log.info("Going to run tasks", extra={"tasks": len(tasks)})
        for entry in tasks:
            await self._checkpoint()
            if self.requests.signal is not None:
                raise RoleAppError(
                    f"interrupted before the task :{entry.id}: received {self.requests.signal.name}"
                )
            _log.info("Task is about to start", extra={"task": entry.id})
            try:
                await awaited(typing.cast(RoleTask, entry.instance).start(entry.args))
            except Exception as error:
                raise RoleAppError.caused(f"the task :{entry.id} failed", error) from error
            _log.info("Task finished", extra={"task": entry.id})
        if not services:
            _log.info("No services to run, exiting...")
            return

        _log.info("Going to run services", extra={"services": len(services)})
        running: list[Running] = []
        try:
            await self._serve(services, running)
        except BaseException as failure:
            failures.add(failure)
        # As for the release: a cancellation that ended the wait was delivered by now, and one
        # that is pending is delivered next.
        await self._deliver_pending(failures)
        _log.info("Going to shut down...")
        await self._stop(running, failures)

    async def _checkpoint(self) -> None:
        """
        Let the event loop run once before a role starts. A cancellation that is pending is
        delivered here, also between roles that never wait, and a signal that the loop has seen
        is handled.
        """
        await asyncio.sleep(0)

    async def _serve(self, services: Sequence[_Entrypoint], running: list[Running]) -> None:
        """
        Start the services in order, adding each to `running` once it runs, and wait for the
        request to stop.
        """
        for entry in services:
            await self._checkpoint()
            if self.requests.signal is not None:
                # asked to stop while starting: no further service starts, what runs is stopped
                break
            _log.info("Role is about to initialize", extra={"role": entry.id})
            try:
                stop = await awaited(typing.cast(RoleService, entry.instance).start(entry.args))
            except Exception as error:
                raise RoleAppError.caused(
                    f"the service :{entry.id} failed to start", error
                ) from error
            running.append(Running(entry.id, stop))
            _log.info("Role initialized", extra={"role": entry.id})
        if self.config.exit_immediately:
            return
        _log.info("Waiting for termination...")
        try:
            await self.requests.wake.wait()
        except asyncio.CancelledError:
            _log.warning("Termination requested")
            if not self.requests.cancellation_stops:
                raise
            # The interrupt of a program whose event loop cannot handle signals: a request to
            # stop, which the launch has taken now.
            task = asyncio.current_task()
            assert task is not None, "a launch runs in a task"
            task.uncancel()
            return
        if self.requests.signal is not None:
            _log.warning("Termination requested", extra={"signal": self.requests.signal.name})
        else:
            _log.info("Shutdown initiated by the application")

    async def _stop(self, running: Sequence[Running], failures: Failures) -> None:
        """Stop the services in the reverse order of their start, each whatever the others do."""
        for service in reversed(running):
            if service.stop is None:
                continue
            try:
                await awaited(service.stop())
            except Exception as error:
                failures.add(
                    RoleAppError.caused(f"the service :{service.id} failed to stop", error)
                )
                _log.error(
                    "Role failed to stop", extra={"role": service.id, "error": error_text(error)}
                )
            except BaseException as interruption:
                failures.add(interruption)
            else:
                _log.info("Role stopped", extra={"role": service.id})


@dataclass(frozen=True, slots=True, init=False)
class RoleAppMain:
    """
    An application of roles: its modules, and what every launch of it has in common.

    `module` holds the components and the roles. `name` and `version` are shown in the log and
    in the help. `default_activation` gives the choices on the axes that the command line leaves
    open; a choice given with ``-u`` replaces the default on its axis. `required_roles` are
    launched in every run, after the roles of the command line; a role that the command line
    names as well is launched once, with the arguments from there. `options` declares further
    options of the application itself: they precede the first role on the command line, and
    components read them from the parsed command line, `cli.RoleAppArgs`.

    An application is a value: launching it does not change it, and it may be launched again.

    A launch configures the root logger of the process while it runs, see
    `izumi.distage.roles.logs`; this is its one global effect.

    Raises `DefinitionError` for an option of the application that has a name of an option of
    the launcher.
    """

    module: Module
    name: str | None
    version: str | None
    default_activation: Activation
    required_roles: tuple[cli.RoleArgs, ...]
    options: cli.ParserDef

    def __init__(
        self,
        *modules: Module | ModuleBuilder,
        name: str | None = None,
        version: str | None = None,
        default_activation: Activation | None = None,
        required_roles: Sequence[cli.RoleArgs] = (),
        options: cli.ParserDef = cli.ParserDef.EMPTY,
    ) -> None:
        activation = Activation.empty() if default_activation is None else default_activation
        object.__setattr__(self, "module", Module.of(*modules))
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "version", version)
        object.__setattr__(self, "default_activation", activation)
        object.__setattr__(self, "required_roles", tuple(required_roles))
        object.__setattr__(self, "options", options)
        try:
            self._all_options()
        except cli.ParserDefinitionError as error:
            raise DefinitionError(
                [f"the options of the application are declared wrongly: {error}"],
                origin=Origin.of_caller(),
                key=None,
            ) from error

    # ---- what a launch and a check have in common ----

    def _all_options(self) -> cli.ParserDef:
        """The options of the launcher followed by those of the application."""
        return cli.ParserDef(*LAUNCHER_OPTIONS.enumerate(), *self.options.enumerate())

    def _schema(self, available: Sequence[RoleBinding]) -> cli.ParserSchema:
        """The description of the command line of the application, for the help."""
        program = _DEFAULT_PROGRAM if self.name is None else self.name
        if self.name is None:
            title = _DEFAULT_TITLE
        else:
            title = self.name if self.version is None else f"{self.name} {self.version}"
        doc = (
            f"{title}\n\nGeneral commandline format:\n\n"
            f"  * {program} [launcher options] [:role-name [role options] -- <role-args>]"
        )
        notes = f"Notes:\n\n  * Example:\n\n    {program} :help :my-role -- my-role-arg :role2"
        axes = self.module.axes()
        if axes:
            notes += "\n\nAvailable functionality choices:\n"
            for axis in axes:
                choices = ", ".join(choice.choice_name for choice in axis)
                notes += f"\n  - {axis.axis_name()}: {choices}"
        return cli.ParserSchema(
            cli.GlobalArgsSchema(parser=self._all_options(), doc=doc, notes=notes),
            tuple(role.descriptor.schema() for role in available),
        )

    def _planned_module(
        self,
        args: cli.RoleAppArgs,
        info: RolesInfo,
        variants: Sequence[RoleVariant],
        output: RoleOutput,
        shutdown: ShutdownInitiator,
    ) -> Module:
        """The module that is planned: what the launcher provides, overridden by the application."""
        parts = _Parts(
            args=args,
            info=info,
            axes=self.module.axes(),
            app=AppInfo(self.name, self.version),
            output=output,
            shutdown=shutdown,
            schema=self._schema(info.available),
        )
        return _launcher_module(parts, variants).overridden_by(self.module)

    # ---- launching ----

    def _prepare(self, argv: Sequence[str], config: _RunConfig) -> _Prepared:
        """Decide what a launch does, without constructing anything."""
        try:
            parsed = cli.parse(argv)
        except cli.DuplicatedRolesError as error:
            raise RoleAppError(f"{error}\n\n{cli.EXAMPLE}") from error
        global_parameters = parsed.global_parameters
        try:
            self._all_options().check(global_parameters, free_args_allowed=False)
        except cli.UsageError as error:
            raise RoleAppError(
                f"the arguments before the first role: {error}\n\n{_TRY_HELP}"
            ) from error
        level = global_parameters.find_value(OPTION_LOG_LEVEL)
        format = global_parameters.find_value(OPTION_LOG_FORMAT)

        available, variants = discover(self.module)
        args = cli.RoleAppArgs(global_parameters, _with_required(parsed.roles, self.required_roles))
        by_id = {role.descriptor.id: role for role in available}
        unknown = [role.role for role in args.roles if role.role not in by_id]
        if unknown:
            raise RoleAppError(f"unknown roles: {', '.join(unknown)}\n\n{role_list(available)}")
        if not args.roles:
            raise RoleAppError(
                "no roles selected to launch, please select roles with the syntax `:roleName` "
                f"on the command line\n\n{role_list(available)}"
            )
        info = RolesInfo(available, tuple(by_id[role.role] for role in args.roles))
        for role, given in zip(info.required, args.roles, strict=True):
            try:
                role.descriptor.options.check(
                    given.role_parameters, free_args_allowed=role.descriptor.free_args
                )
            except cli.UsageError as error:
                raise RoleAppError(
                    f"the arguments of the role :{role.descriptor.id}: {error}\n\n{_TRY_HELP}"
                ) from error

        chosen = [value.value for value in global_parameters.find_values(OPTION_USE)]
        choices = parse_choices(chosen, self.module.axes())
        shutdown = LaunchShutdown()
        output = RoleOutput(config.stdout, _shows_colors(config.stdout))
        return _Prepared(
            args=args,
            level=DEFAULT_LEVEL if level is None else parse_level(level.value),
            format=LogFormat.TEXT if format is None else parse_format(format.value),
            info=info,
            activation=self.default_activation.with_choices(*choices),
            module=self._planned_module(args, info, variants, output, shutdown),
            shutdown=shutdown,
        )

    async def _launch(self, argv: Sequence[str], config: _RunConfig) -> None:
        prepared = self._prepare(argv, config)
        requests = _Requests(asyncio.Event(), None, False)
        loop = asyncio.get_running_loop()
        launch = _Launch(AppInfo(self.name, self.version), prepared, config, requests)
        with launch_logging(config.stderr, prepared.level, prepared.format):
            prepared.shutdown.listen(lambda: loop.call_soon_threadsafe(requests.wake.set))
            try:
                if config.signals:
                    with _signals(requests):
                        await launch.run()
                else:
                    await launch.run()
            finally:
                prepared.shutdown.end()

    async def run_async(
        self,
        argv: Sequence[str],
        *,
        stdout: TextIO | None = None,
        stderr: TextIO | None = None,
        exit_immediately: bool = False,
    ) -> None:
        """
        Launch the roles that the command line names. `argv` is the command line without the
        program name.

        The roles and everything they need are planned as a whole, under the default activation
        with the choices of ``-u``, and constructed. Then the tasks run, one after another, in the
        order of the command line, and after them the services are started in that order; the
        required roles follow those of the command line. If there are services, the launch waits
        until the task that runs it is cancelled or a component asks for the end through the
        `ShutdownInitiator`. Then it stops the services in the reverse order of their start, each
        whatever the others do, and releases what was acquired, in the reverse order too. With
        `exit_immediately` it does not wait: the services are stopped as soon as all of them have
        started, which is for tests of the startup and the shutdown.

        A role may be plain or ``async def``, and so may what stops a service: the launch runs in
        the event loop of the caller and awaits what is asynchronous. The event loop runs once
        before every role, so that a cancellation is delivered between two roles that never wait.

        Roles print to `stdout`, through the component `RoleOutput`, and the log goes to `stderr`;
        they default to ``sys.stdout`` and ``sys.stderr`` as they are at the call. The log of the
        launcher is that of the logger ``izumi.distage.roles``. For the duration of the launch the
        root logger has one handler, which writes to `stderr` at the level of ``-ll`` in the
        format of ``-lf``, in place of the handlers it has; they and its level are restored when
        the launch ends.

        Raises `RoleAppError` for a command line that is refused, before anything is constructed:
        an unknown or repeated role, no role at all, an option that nobody declared, a malformed
        option, an unknown axis, choice, log level or log format. Raises `DefinitionError` for two
        roles with one id. Raises `PlanningError` when the roles cannot be planned and
        `ProvisioningError` when a constructor fails.

        Afterwards a failure ends the launch as follows; what was started before it is stopped
        and released first, and the exception of a role is the ``__cause__``:

        - a task fails: no further task runs and no service starts;
          ``RoleAppError("the task :name failed: ...")``;
        - a service fails to start: no further service starts;
          ``RoleAppError("the service :name failed to start: ...")``;
        - a service fails to stop: ``RoleAppError("the service :name failed to stop: ...")``, for
          every such service;
        - a release fails: the `ReleaseError` of the locator;
        - `ShutdownInitiator.initiate` was given a cause, at any time before the launch ended:
          the cause.

        One failure is raised as it is; several failures of one launch are raised together as
        `RoleAppFailures`, the cause of a shutdown first.

        A cancellation of the task that runs the launch starts no further role, stops what runs,
        releases, and continues as `asyncio.CancelledError`; so does any other exception that is
        not an `Exception`, with a note for every failure that happened besides. The event loop
        runs once more before the stopping and before the releasing begin, so that a cancellation
        that a role requested without waiting is delivered before them. Stopping and releasing
        are not shielded: a cancellation that is requested later is delivered to whatever is
        awaited then, the remaining services are still stopped and the remaining releases still
        run.
        """
        config = _RunConfig(
            stdout=sys.stdout if stdout is None else stdout,
            stderr=sys.stderr if stderr is None else stderr,
            exit_immediately=exit_immediately,
            signals=False,
        )
        await self._launch(argv, config)

    def run(
        self,
        argv: Sequence[str],
        *,
        stdout: TextIO | None = None,
        stderr: TextIO | None = None,
        exit_immediately: bool = False,
    ) -> None:
        """
        Launch as `run_async` does, in an event loop of its own: ``asyncio.run`` of it. Inside a
        running event loop, await `run_async` instead.
        """
        asyncio.run(
            self.run_async(argv, stdout=stdout, stderr=stderr, exit_immediately=exit_immediately)
        )

    def main(self, argv: Sequence[str] | None = None) -> None:
        """
        Launch as the main function of a program: with the command line of the process, unless
        `argv` gives another, with the standard streams, and in an event loop of its own. Call it
        on the main thread.

        SIGINT and SIGTERM ask the application to stop; a second signal has its default effect.
        A signal while the services start or run is the normal end: no further service starts,
        those that run are stopped, everything is released. A signal before the tasks are done
        fails the launch: no further task starts. A signal is noticed when the event loop has
        handled it, which it does while a role waits; roles that never wait are not interrupted.

        Where the event loop cannot handle signals, as on Windows, the interrupt of the keyboard
        cancels the launch: while the launch waits that is the request to stop, and earlier it
        ends the program as `KeyboardInterrupt`, after what was started was stopped and released.

        Returns when the launch succeeded. When it failed, whatever the failure, prints the error
        to the standard error and raises ``SystemExit(1)``.
        """
        config = _RunConfig(
            stdout=sys.stdout, stderr=sys.stderr, exit_immediately=False, signals=True
        )
        try:
            asyncio.run(self._launch(sys.argv[1:] if argv is None else argv, config))
        except Exception as error:
            print(failure_text(error), file=sys.stderr)
            raise SystemExit(_FAILURE_STATUS) from error

    # ---- checking ----

    def check(
        self,
        *,
        roles: str = "*",
        exclude_activations: str = "",
        provided: Sequence[type[object] | DIKey[object]] = (),
        budget: int | None = None,
        allow_unused: bool = False,
    ) -> Report:
        """
        Verify, without constructing anything, that the roles of the application can be
        assembled under every activation: every combination of choices on its axes, except those
        that are excluded. It is meant for a test::

            def test_wiring() -> None:
                app.check().raise_if_failed()

        `roles` selects the roles: ``*`` or nothing for all, ``role1 role2`` for these,
        ``* -role1 -role2`` for all but these. `exclude_activations` names combinations of choices
        that the application does not support: the combinations are separated by ``|`` and the
        choices of one combination by spaces, as in ``repo:dummy mode:test | scene:managed``; a
        combination of several choices forbids them together, not each of them. `provided`,
        `budget` and `allow_unused` are those of `Injector.verify`.

        The selected roles are checked together, as the roots of one verification of the module
        that a launch plans; see `Injector.verify` for what the report says. The default
        activation and the required roles play no part: every activation is checked.

        Raises `DefinitionError` for a selection or an exclusion that cannot be understood, and
        for two roles with one id.
        """
        available, variants = discover(self.module)
        selected = select_roles(roles, available)
        exclusions = parse_exclusions(exclude_activations, self.module.axes())
        # what a launch would provide, with nothing in it
        module = self._planned_module(
            cli.RoleAppArgs(cli.EntrypointArgs.EMPTY, ()),
            RolesInfo(available, selected),
            variants,
            RoleOutput(io.StringIO(), False),
            LaunchShutdown(),
        )
        roots = Roots.target(*(role.key for role in selected))
        return Injector().verify(
            PlannerInput([module], roots),
            exclude=exclusions,
            provided=provided,
            budget=budget,
            allow_unused=allow_unused,
        )
