# Roles and the launcher

The package `izumi.distage.roles` runs an application that has several entrypoints and lets every
launch choose which of them to run. The package `izumi.distage.cli` parses the command line that
makes the choice. Together they are the counterpart of the role launcher of distage-framework
(`RoleAppMain`), ported from the launcher of [Gore](https://github.com/7mind/gore); the
differences from both are listed at the end.

This file says what a launch does. The reasons behind the design are in
[design-decisions.md](design-decisions.md).

## Roles

A role is a component that is started from the command line. There are two kinds.

<!-- fragment -->
```python
class RoleTask(abc.ABC):
    """A role that does its work and ends: a migration, a report."""

    descriptor: ClassVar[RoleDescriptor]

    @abc.abstractmethod
    def start(self, args: cli.EntrypointArgs) -> None | Awaitable[None]: ...


class RoleService(abc.ABC):
    """A role that keeps running until the application is stopped: a server, a consumer."""

    descriptor: ClassVar[RoleDescriptor]

    @abc.abstractmethod
    def start(self, args: cli.EntrypointArgs) -> Stop | None | Awaitable[Stop | None]: ...


type Stop = Callable[[], None] | Callable[[], Awaitable[None]]
```

`start` may be a plain method or `async def`. The `start` of a service returns once the service
runs; what takes long belongs in a task of the event loop or in a thread. What it returns stops
the service, is plain or `async def` too, and may be `None` when there is nothing to stop.

A role names itself with the class attribute `descriptor`, and is declared in a module, next to
the components it uses. This is the application that the rest of this file launches:

```python
import enum
import io
from collections.abc import Iterator

from izumi.distage import Activation, Axis, Lifecycle, cli
from izumi.distage.roles import (
    BUNDLED_ROLES,
    RoleAppMain,
    RoleDescriptor,
    RoleModuleDef,
    RoleOutput,
    RoleService,
    RoleTask,
    ShutdownInitiator,
    Stop,
)


class Repo(Axis):
    Prod = enum.auto()
    Dummy = enum.auto()


class Database:
    """A component that both roles use."""

    def __init__(self, name: str) -> None:
        self.name = name


def connect(output: RoleOutput) -> Iterator[Database]:
    print("connect to postgres", file=output.stream)
    yield Database("postgres")
    print("disconnect from postgres", file=output.stream)


class Migrate(RoleTask):
    """A task: it does its work and ends."""

    descriptor = RoleDescriptor("migrate", doc="bring the schema to a version", free_args=True)

    def __init__(self, database: Database, output: RoleOutput) -> None:
        self.database = database
        self.output = output

    def start(self, args: cli.EntrypointArgs) -> None:
        if not args.free_args:
            raise ValueError("no version given")
        version = " ".join(args.free_args)
        print(f"migrate {self.database.name} to version {version}", file=self.output.stream)


LISTEN = cli.arg("listen", "the address to listen on", "<host:port>", short="l")


class Api(RoleService):
    """A service: it runs until the application is stopped."""

    descriptor = RoleDescriptor("api", doc="serve the API", options=cli.ParserDef(LISTEN))

    def __init__(self, database: Database, output: RoleOutput) -> None:
        self.database = database
        self.output = output

    async def start(self, args: cli.EntrypointArgs) -> Stop:
        address = args.find_value(LISTEN)
        where = "the default address" if address is None else address.value
        print(f"serve {self.database.name} on {where}", file=self.output.stream)
        return self.stop

    async def stop(self) -> None:
        print("stop serving", file=self.output.stream)


module = RoleModuleDef()
module.make_role(Migrate)
module.make_role(Api)
module.make(Database).tagged(Repo.Prod).using().from_resource(Lifecycle.from_generator(connect))
module.make(Database).tagged(Repo.Dummy).using().value(Database("memory"))
module.include(BUNDLED_ROLES)  # :help, :all-tasks, :all-roles

app = RoleAppMain(module, name="shop", default_activation=Activation(Repo.Dummy))


def launch(*argv: str) -> None:
    """Launch as a test does: no log, and no waiting for a signal."""
    try:
        app.run(argv, stderr=io.StringIO(), exit_immediately=True)
    except Exception as error:
        print(f"{type(error).__name__}: {str(error).splitlines()[0]}")


# In a program this is `app.main()`, and the command line is
#     shop -u repo:prod :migrate 42 :api --listen=:8080
launch("-u", "repo:prod", ":migrate", "42", ":api", "--listen=:8080")
```

<!-- output -->
```text
connect to postgres
migrate postgres to version 42
serve postgres on :8080
stop serving
disconnect from postgres
```

`RoleModuleDef` is a `ModuleDef` with one more method. `make_role(cls)` binds the class to its
constructor and marks the binding with a `RoleTag`, an annotation that planning ignores and the
launcher reads. A role that needs tags, a name or another constructor is declared with the
ordinary DSL, and `RoleTag.of(cls)` is the mark:

<!-- fragment -->
```python
module.make(Api).annotated(RoleTag.of(Api)).tagged(Repo.Prod).using().func(make_api)
```

The launcher finds the roles of an application by reading its module; nothing is registered
elsewhere.

- A role is identified by the `id` of its descriptor. Two components under one id, and a binding
  that is marked as a role twice, are mistakes that every launch and every check reports as a
  `DefinitionError`.
- A role may be bound under several conditions, like any component. It is then one role, and the
  activation decides which binding makes it.
- A binding that overrides the binding of a role with `overridden_by` replaces it as a whole. If
  the new binding carries no `RoleTag`, the component is no longer a role.
- `make_role` and `RoleTag.of` raise `DefinitionError` for a class that is not a subclass of
  exactly one of `RoleTask` and `RoleService` or has no `descriptor`, and `RoleDescriptor` for an
  id that the command line could not name: an empty one, one that starts with a colon or one
  with white space.

## The command line

```text
program [options of the application] :role [options of the role] [-- free arguments] :role ...
```

| Token | Meaning |
| --- | --- |
| `:name` | starts the section of the role `name`; before the first one come the options of the application |
| `--name=value`, `-name value` | an option with a value |
| `--name`, `-name` | a flag |
| `--` | what follows, up to the next `:name`, are free arguments |
| anything else | a free argument, or the value of the option before it |

The grammar and the parser are those of upstream: 34,425 command lines are parsed as the released
Scala parser parses them (`tests/conformance/clicorpus/`). Two consequences of the grammar deserve
to be known: `:name` starts a role even after `--`, and a flag that is followed by a plain word
takes the word as its value, so a flag before free arguments needs `--` after it.

The launcher has three options:

| Option | Meaning |
| --- | --- |
| `-u axis:choice`, `--use=axis:choice` | selects a choice on an axis of the application; repeatable |
| `-ll level`, `--log-level-root=level` | the level of the log: `trace`, `debug`, `info` (the default), `warn`, `error`, `critical` |
| `-lf format`, `--log-format=format` | the format of the log: `text` (the default) or `json` |

An axis is named by `Axis.axis_name()` and a choice by `choice_name`: by default the names of the
class and of the member in lower case. The command line is compared with them in lower case on
both sides. The values of `-ll` and `-lf` are matched whatever their case, and `warning` is
accepted for `warn`.

An application adds options of its own with `RoleAppMain(..., options=cli.ParserDef(...))`, and a
role declares its options and whether it takes free arguments in its descriptor. An option is
declared with `cli.arg(name, doc, value_doc, short=...)` or, without a value, with
`cli.flag(name, doc, short=...)`, and the definition that declares an option also reads it:
`args.find_value(LISTEN)`, `args.find_values(...)`, `args.has_flag(...)`. A role receives its own
arguments; the options of the application are in the component `cli.RoleAppArgs`, as
`global_parameters`.

A command line is refused, before anything is constructed, when

- it names a role twice, or a role that the application does not have;
- it names no role, and the application requires none;
- it has an option that nobody declared, a value for a flag, an option without its value, or free
  arguments for a role that takes none;
- a choice of `-u` is malformed, names an unknown axis or an unknown choice, or contradicts another
  choice on the same axis;
- the level or the format of the log is unknown.

The error is a `RoleAppError`. Its message names the role or the option concerned, and for an
unknown role or choice it lists those there are. Here the first line of each message is printed:

<!-- continues -->
```python
launch(":migrate", "42", ":backup")
launch(":api", "--port=80")
launch("-u", "repo:staging", ":api")
```

<!-- output -->
```text
RoleAppError: unknown roles: backup
RoleAppError: the arguments of the role :api: unknown option "port"
RoleAppError: unknown choice "staging" of the axis "repo" (choices: prod, dummy)
```

## What a launch does

`RoleAppMain.run_async(argv)` does the following, in this order; `run(argv)` is `asyncio.run` of
it, and `main()` is described below.

1. It parses the command line and checks it as described above. The roles that
   `required_roles` lists are added after those of the command line; a role that the command
   line names too is launched once, with the arguments from there.
2. It builds the activation: `default_activation`, with every choice of `-u` replacing the
   default on its axis.
3. It plans the roles of the launch as the roots of one plan, under that activation. What several
   roles need exists once; what none of them needs is not planned and not constructed. A plan that
   cannot be made ends the launch with the `PlanningError`, which lists every defect that planning
   found.
4. It constructs the components of the plan, the roles among them, with
   `Injector.produce_async`: plain and asynchronous providers and resources both work.
5. It runs the tasks, one after another, in the order of the command line.
6. It starts the services, in the order of the command line. A launch without services ends here.
7. It waits until the task that runs the launch is cancelled, a signal arrives (`main` only), or
   a component asks for the end through the `ShutdownInitiator`.
8. It stops the services in the reverse order of their start, each whatever the others do.
9. It releases what was acquired, in the reverse order of acquisition (`Locator.aclose`).

Tasks come before services whatever the order on the command line:

<!-- continues -->
```python
launch(":api", ":migrate", "7")  # under the default activation, repo:dummy
```

<!-- output -->
```text
migrate memory to version 7
serve memory on the default address
stop serving
```

A launch runs in one event loop. A `start` or a stop function is called, and what it returns is
awaited if it is awaitable: that is how plain methods and `async def` ones are both roles. The
event loop gets one turn before every role, so that a cancellation is delivered also between
roles that never wait.

What happens when something fails:

| Failure | What the launcher does | The launch raises |
| --- | --- | --- |
| A constructor fails (step 4) | attempts the release of what was acquired | `ProvisioningError`, with the key and the binding |
| A task fails (step 5) | runs no further task, starts no service, releases | `RoleAppError`: `the task :name failed: ...` |
| A service fails to start (step 6) | starts no further service, stops those that run, releases | `RoleAppError`: `the service :name failed to start: ...` |
| A service fails to stop (step 8) | stops the others all the same, releases | `RoleAppError`: `the service :name failed to stop: ...`, for every such service |
| A release fails (step 9) | runs the other releases all the same | the `ReleaseError` of the locator |
| `initiate(cause)` with a cause | steps 8 and 9 | the cause |

The exception of a role is the `__cause__` of the `RoleAppError`. One failure is raised as it is;
several failures of one launch are raised together as `RoleAppFailures`, an `ExceptionGroup`, with
the cause of a shutdown first.

<!-- continues -->
```python
launch("-u", "repo:prod", ":migrate", ":api")
```

<!-- output -->
```text
connect to postgres
disconnect from postgres
RoleAppError: the task :migrate failed: ValueError: no version given
```

### Cancellation

- A cancellation of the task that runs the launch starts no further role, stops the services that
  run, releases, and continues as `asyncio.CancelledError`. Any other exception that is not an
  `Exception`, such as a `KeyboardInterrupt` raised by a role, is treated the same way and
  continues as itself, with a note for every failure that happened besides.
- The event loop gets one more turn before the stopping and before the releasing begin, so that a
  cancellation which a role requested without waiting is delivered before them and not to the
  first stop function or release that waits.
- Stopping and releasing are not shielded. A cancellation that arrives while a stop function or
  an asynchronous release is awaited is delivered to that function. If it lets the cancellation
  escape, the remaining services are still stopped, the remaining releases are still attempted,
  and the cancellation continues afterwards; a function that swallows the cancellation has ended
  it.

### As a program

`RoleAppMain.main()` is the launch of a program: the command line is that of the process, roles
print to the standard output and the log goes to the standard error. It returns when the launch
succeeded; when it failed, it prints the error to the standard error and raises `SystemExit(1)`.
Call it on the main thread.

- SIGINT and SIGTERM ask the application to stop. The first signal is the request; a second one
  has its default effect.
- A signal while the services start or run is the normal end: no further service starts, those
  that run are stopped, everything is released, and the status is 0.
- The launcher looks for a signal before each task. If one has arrived, no further task starts
  and the launch fails with `interrupted before the task :name: received SIGTERM`. A signal that
  arrives during the last task therefore does not fail the launch: that task is not interrupted,
  no service is started, and the launch ends normally, with status 0.
- A signal is noticed when the event loop has handled it, which it does while a role waits. A
  role that never gives the event loop a turn is not interrupted.
- Where the event loop cannot handle signals, as on Windows, the interrupt of the keyboard cancels
  the launch: while the launch waits that is the request to stop, and earlier it ends the program
  as `KeyboardInterrupt`, after what was started was stopped and released.

`run` and `run_async` leave the signals alone: their caller decides what ends the launch.

### Ending from the inside

A component that receives the `ShutdownInitiator` ends the application with `initiate()`: the
launcher stops waiting, stops the services and releases everything, as it does on a signal.

- `initiate(cause)` takes an `Exception` or nothing. With a cause the launch fails with it.
  Anything else is refused with `TypeError` at the call: what interrupts a program, as
  `KeyboardInterrupt` and a cancellation do, is raised and not given as a cause.
- Only the first call counts. Its cause is read when the launch ends, so a first call that comes
  while the application is being stopped for another reason, from a stop function or a release
  for instance, still fails the launch with its cause; a call after the launch has ended does
  nothing.
- The call does not wait, and it may come from any thread.
- A request that a task makes does not skip the services: they are started and then stopped at
  once.

<!-- continues -->
```python
STRICT = cli.flag("strict", "fail when the catalogue is empty")


class Import(RoleService):
    """A service that ends the application when its work is done."""

    descriptor = RoleDescriptor("import", doc="import the catalogue", options=cli.ParserDef(STRICT))

    def __init__(self, shutdown: ShutdownInitiator) -> None:
        self.shutdown = shutdown

    def start(self, args: cli.EntrypointArgs) -> None:
        print("import the catalogue")
        empty = RuntimeError("the catalogue is empty")
        self.shutdown.initiate(empty if args.has_flag(STRICT) else None)


importer = RoleModuleDef()
importer.make_role(Import)
importing = RoleAppMain(importer)

for argv in ([":import"], [":import", "-strict"]):
    try:
        importing.run(argv, stderr=io.StringIO())  # waits until the application ends itself
        print("ended normally")
    except RuntimeError as cause:
        print(f"ended with the cause: {cause}")
```

<!-- output -->
```text
import the catalogue
ended normally
import the catalogue
ended with the cause: the catalogue is empty
```

## What the launcher provides

The launcher adds these components to the module of the application. A binding of the application
for the same key replaces the launcher's.

| Key | Content |
| --- | --- |
| `cli.RoleAppArgs` | the parsed command line: the options of the application in `global_parameters`, and the roles of the launch with their arguments, the required ones included |
| `RolesInfo` | `available`, the roles of the application sorted by id, and `required`, those of this launch in the order in which they were asked for |
| `ActivationInfo` | the axes of the application with their choices |
| `AppInfo` | the name and the version of the application |
| `ShutdownInitiator` | ends the application from the inside |
| `RoleOutput` | `stream`, where roles print what they are asked for, the standard output in a program; and `colors`, whether it shows colors: a terminal, `NO_COLOR` unset or empty, `TERM` not `dumb` |
| `cli.ParserSchema` | the description of the command line that `:help` prints |

The launcher binds no `logging.Logger`. Components get their loggers by automatic injection, each
named after the class or function that receives it, and those loggers reach the log of the launch.

## The log

**A launch configures the root logger of the process for its duration. This is the one global
effect of `run` and `run_async`; `main` also handles SIGINT and SIGTERM while it runs.** While the
launch runs, the root logger has one handler, which writes to the standard error of the launch
(the `stderr` argument of `run`) at the level of `-ll` and in the format of `-lf`, in place of
the handlers it had. When the launch ends, however it ends, the handlers and
the level that the root logger had before are restored.

- The launcher itself logs through the logger `izumi.distage.roles`: what is about to start, the
  roles, the plan, every task and service, the request to stop.
- The text format is one line per record, `time LEVEL logger: message key=value ...`, where the
  pairs are the `extra` fields of the record. The JSON format is one object per line with `time`,
  `level`, `logger`, `message`, the extra fields, and `exception` with the traceback if there is
  one. What JSON cannot express is written as its `repr`, so that a line stays valid JSON.
- `trace` is the level 5, below `logging.DEBUG`.
- Launches that overlap in one process share the root logger: each has its handler there while it
  runs, and what the root logger had before the first of them is restored when the last one ends.
- An application that binds a `logging.Logger` of its own gets that one in its components; the
  launcher keeps logging through `izumi.distage.roles`.

<!-- continues -->
```python
log = io.StringIO()
app.run([":migrate", "42"], stderr=log)
for line in log.getvalue().splitlines():
    print(line.split(" ", 1)[1])  # without the time
```

<!-- output -->
```text
migrate memory to version 42
INFO izumi.distage.roles: Application is about to start application=shop
INFO izumi.distage.roles: Roles launching=[migrate] available="[all-roles, all-tasks, api, help, migrate]"
INFO izumi.distage.roles: Planning finished activation=repo:dummy steps=3
INFO izumi.distage.roles: Going to run tasks tasks=1
INFO izumi.distage.roles: Task is about to start task=migrate
INFO izumi.distage.roles: Task finished task=migrate
INFO izumi.distage.roles: No services to run, exiting...
INFO izumi.distage.roles: Application finished
```

## Bundled roles

The module `BUNDLED_ROLES` holds three roles for an application to include.

| Role | What it does |
| --- | --- |
| `:help` | prints the options of the launcher and of the application, every role with its options, and the axes with their choices |
| `:all-tasks` | runs the tasks of the application that are bound under the activation of the launch, in the order of their declaration |
| `:all-roles` | starts the services of the application that are bound under the activation of the launch, in the order of their declaration, and stops them in reverse |

`:all-tasks` and `:all-roles` hand their own arguments to every role they run, without comparing
them with what the role declares. As they declare no options themselves, only free arguments can be
handed on. A role that the command line names as well runs twice. The bundled roles are not among
the roles that `:all-tasks` and `:all-roles` run.

Which roles those are follows the activation, as the members of any set do: a role whose binding
the activation contradicts is left out, and a role with several conditional bindings runs once.
A role that is bound under a condition on an axis for which the launch has no choice keeps
`:all-tasks` or `:all-roles` from being planned, with `condition on an unset axis`: give the
choice with `-u` or in the default activation.

Once `:all-roles` has begun, it starts every one of those services: a request to stop the
application, by a signal or through the `ShutdownInitiator`, that arrives while they start takes
effect when all of them have started. A cancellation of the launch does end the start, and the services that run by
then are stopped.

<!-- continues -->
```python
launch(":all-tasks", "9")
launch(":all-roles")
```

<!-- output -->
```text
migrate memory to version 9
serve memory on the default address
stop serving
```

## Checking the wiring

`RoleAppMain.check` verifies in a test that the roles can be assembled under every activation. It
constructs nothing and starts nothing.

<!-- continues -->
```python
def test_wiring() -> None:
    app.check().raise_if_failed()


test_wiring()
report = app.check(
    roles="* -help",  # all roles but one
    exclude_activations="repo:dummy",  # an assembly that is not supported
)
print(report)
```

<!-- output -->
```text
verification passed: every permitted activation gives a plan (9 pairs of a key and a partial activation examined)
```

| Argument | Syntax |
| --- | --- |
| `roles` | `*` or empty: all roles. `role1 role2`: these; here a role may be written with its colon, `:role1`. `* -role1 -role2`: all but these; here the names are written without a colon. |
| `exclude_activations` | combinations separated by `\|`; the choices of one combination, written `axis:choice`, separated by spaces. A combination of several choices forbids them together, not each of them. |
| `provided`, `budget`, `allow_unused` | those of `Injector.verify` |

The selected roles are the roots of one verification of the module that a launch plans, with the
meaning and the report of `Injector.verify`: every distinct failure with a counterexample, and the
bindings that no permitted activation selects. A selection or an exclusion that cannot be
understood raises `DefinitionError`, and so does a selection that leaves no role. The default
activation and the required roles play no part: every activation is checked.

The syntax of the two texts is that of upstream's `PlanCheckConfig`.

## Testing a role application

`run` takes the command line as a sequence and the streams as arguments, so a test launches the
application as a user does:

<!-- continues -->
```python
out, log = io.StringIO(), io.StringIO()
app.run(
    ["-u", "repo:dummy", ":migrate", "3", ":api"],
    stdout=out,  # what roles print through RoleOutput
    stderr=log,  # the log of the launch
    exit_immediately=True,  # stop the services as soon as all of them have started
)
print(out.getvalue().splitlines())
print("Planning finished" in log.getvalue())
```

<!-- output -->
```text
['migrate memory to version 3', 'serve memory on the default address', 'stop serving']
True
```

Without `exit_immediately` a launch with services returns when it is cancelled or when a component
ends it. Inside a running event loop, await `run_async` instead of calling `run`. A `RoleAppMain`
is an immutable value: launching it does not change it, it may be launched again and several times
at once, and a test builds a variant of it from other modules, for example with `overridden_by`.

A role that should be testable this way prints to the stream of the component `RoleOutput`, as
`Migrate` and `Api` above do, and not to `sys.stdout`.

## Differences from upstream

| | Upstream | Here | Why |
| --- | --- | --- | --- |
| Where roles come from | plugins found by scanning the classpath | the modules that the application passes to `RoleAppMain` | an explicit module is what the rest of the library works with |
| Declaring a role | `makeRole[T]`, with the descriptor in the companion object | `make_role(T)`, with the descriptor as a class attribute; `RoleTag` for the general case | the closest Python has to a companion |
| A service | a resource in the effect type of the application | `start` returns a stop function, plain or `async def` | there are no effect types; one event loop per launch |
| Configuration | `-c`, a configuration per role, `:configwriter` | none; an application declares options of its own | configuration binding is not ported |
| Undeclared options, unaccepted free arguments | ignored (listed as to do in `ParserSchema.scala`) | errors | a mistyped option should not pass silently |
| Unknown log level or format | falls back to the default | error | the same reason |
| Unknown axis or choice of `-u` | error, unless a system property says to ignore it | error | no switch was asked for |
| Logging | logstage | the standard `logging`: one handler on the root logger for the duration of the launch, `trace` as level 5 | the loggers of Python are one tree for the process |
| Standard axes | `Mode`, `Repo`, `World`, `Scene`, with production defaults | `StandardAxis` offers three of them, without defaults; `default_activation` | the axes of an application are its own |
| Ending from the inside | an initiator without arguments | `initiate(cause)`, and a cause makes the launch fail | a component that gives up needs a way to say why |
| Customising the launcher | overriding the bindings it is built from | the arguments of `RoleAppMain`, and bindings of the application that replace what the launcher provides | the launcher is small enough to be a value |
| The wiring check | `PlanCheck`, with the semantics of the upstream verifier | `RoleAppMain.check`, with the exact verification of this library | see [activation-semantics.md](activation-semantics.md) |

The same as upstream: the grammar of the command line and its parse results, the layout of the help
text, the three options of the launcher, the bundled roles and their names, tasks before services,
each in the order of the command line, the reverse order of stopping, and the exit status 1 after
a failure.

## Differences from Gore

| | Gore | Here | Why |
| --- | --- | --- | --- |
| Descriptor | given to `MakeTask` or `MakeService` | a class attribute; `RoleTag` for the general case | 0.1.x and upstream tie the descriptor to the class |
| `Start` | takes a context | takes no context; cancellation is that of `asyncio` | the idiom of Python |
| Async | none | `start` and stop functions may be `async def`; one event loop per launch | services in Python are mostly `asyncio` |
| Logger | binds a `*slog.Logger` | configures a handler on the root logger for the launch; components get loggers by automatic injection | the loggers of Python are a global tree |
| Invalid check configuration | an invalid report | `DefinitionError` | exceptions |
| Several failures | joined errors | `RoleAppFailures`, an `ExceptionGroup` | the idiom of Python |
| Options of a launch | `WithOutput`, `ExitImmediately` | the arguments `stdout`, `stderr`, `exit_immediately` of `run` | keyword arguments |

## Limits

- The launcher could not be compared with the Scala implementation by recording, as the parser
  was: upstream needs an effect type, configuration and its logger to run. The tests follow those
  of Gore's launcher, which transcribe the tests of upstream's `RoleAppTest` that are in scope.
- There are no configuration files.
- An option cannot be declared as required or as repeatable: a role reads the first value with
  `find_value` or all of them with `find_values`.
- `:all-tasks` and `:all-roles` do not check the arguments they hand on.
- A launch changes the root logger of the process while it runs.
- Signals are handled only by `main`, and only where the event loop can handle them; a role that
  never gives the event loop a turn delays the reaction to a signal and to a cancellation.
