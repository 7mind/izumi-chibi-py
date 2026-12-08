# Chibi Izumi: distage for Python

[![CI](https://github.com/7mind/izumi-chibi-py/actions/workflows/ci.yml/badge.svg)](https://github.com/7mind/izumi-chibi-py/actions/workflows/ci.yml)
[![PyPI version](https://badge.fury.io/py/chibi-izumi.svg)](https://badge.fury.io/py/chibi-izumi)
[![codecov](https://codecov.io/gh/7mind/izumi-chibi-py/graph/badge.svg)](https://codecov.io/gh/7mind/izumi-chibi-py)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

A dependency injection library in which one module describes every way to assemble an
application, and all of them can be checked before anything is constructed. It is a Python port of
the core of [distage](https://izumi.7mind.io/distage/), the dependency injection library of the
Scala project [Izumi](https://github.com/7mind/izumi), and of its role launcher, which makes one
program of several entrypoints and lets every launch choose among them.

**Status:** version 0.2.0 is a rewrite of the core. It keeps the vocabulary of 0.1.x and is not
compatible with it: [docs/migration-0.2.md](docs/migration-0.2.md) lists what was removed,
renamed and changed, names and behaviour. The API can still change before 1.0. The rewrite was
written with AI coding agents; what stands behind it are the checks listed under
[How it was checked](#how-it-was-checked), not years of use in production. It needs Python 3.12 or
later and has no runtime dependency.

Sibling projects: [izumi-chibi-ts](https://github.com/7mind/izumi-chibi-ts) (TypeScript),
[Gore](https://github.com/7mind/gore) (Go) and [DICS](https://github.com/PlayQ/dics) (C#).

## The idea in one file

An application is mostly the same in production and in tests; a few parts differ. Here the
repository is either Postgres or an in-memory fake. Both variants are in one module, and the module
is checked as a whole. This is [`examples/quickstart.py`](examples/quickstart.py):

<!-- quotes examples/quickstart.py -->
```python
"""
The idea of distage in one file: an application that can be assembled in two ways, a check of
both, and a run of each.
"""

import enum
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Protocol

from izumi.distage import Activation, Axis, Injector, Lifecycle, ModuleDef, PlannerInput, Roots

# The application. Its classes and functions do not refer to the library.


class Repository(Protocol):
    def describe(self) -> str: ...


@dataclass(frozen=True)
class Config:
    dsn: str


@dataclass(frozen=True)
class Postgres:
    dsn: str

    def describe(self) -> str:
        return f"postgres at {self.dsn}"


class InMemory:
    def describe(self) -> str:
        return "memory"


def connect(config: Config) -> Iterator[Postgres]:
    """Give the repository, and take it back when it is no longer used."""
    print("connect to", config.dsn)
    yield Postgres(config.dsn)
    print("disconnect from", config.dsn)


class Service:
    def __init__(self, repo: Repository) -> None:
        self.repo = repo

    def serve(self) -> None:
        print("serving from", self.repo.describe())


# The ways to assemble it: one axis with two choices, and a binding of the repository for each.


class Repo(Axis):
    Prod = enum.auto()
    Dummy = enum.auto()


app = ModuleDef()
app.make(Repository).tagged(Repo.Prod).using().from_resource(Lifecycle.from_generator(connect))
app.make(Repository).tagged(Repo.Dummy).using().type(InMemory)
app.make(Service).using().type(Service)


def serve(service: Service) -> None:
    service.serve()


def main() -> None:
    injector = Injector()
    service = Roots.target(Service)

    # The module has a mistake that shows only in production: nothing binds Config. Verification
    # finds it without connecting to anything.
    print(injector.verify(PlannerInput([app], service)))

    settings = ModuleDef()
    settings.make(Config).using().value(Config(dsn="postgres://shop"))
    print(injector.verify(PlannerInput([app, settings], service)))

    # produce_run plans the roots and what the function needs, constructs it, calls the function
    # and releases everything. The in-memory assembly never touches Config or Postgres.
    for repo in (Repo.Dummy, Repo.Prod):
        injector.produce_run(PlannerInput([app, settings], service, Activation(repo)), serve)


if __name__ == "__main__":
    main()
```

`python examples/quickstart.py` prints:

<!-- quotes examples/quickstart.txt -->
```text
verification failed: 1 failure, 0 unused bindings

missing binding: Config
    path: Service -> Repository -> Config
    needed by:
        make Repository {repo:prod} := resource __main__.connect(Config) (examples/quickstart.py:62)
    under: repo:prod
    counterexample: repo:prod
verification passed: every permitted activation gives a plan (5 pairs of a key and a partial activation examined)
serving from memory
connect to postgres://shop
serving from postgres at postgres://shop
disconnect from postgres://shop
```

What happened:

- `verify` found that the production variant cannot be assembled. It names the missing component,
  the chain of dependencies that leads to it, the binding that needs it and an activation that
  reproduces the failure. `connect` was not called to find this out.
- `produce_run` with `repo:dummy` made two components, the in-memory repository and the service.
  The `Config`, a value that the program constructed itself when it wrote the module, is not part
  of that plan and is not used, and `connect` is not called: no `Postgres` is ever constructed.
- `produce_run` with `repo:prod` connected, served and disconnected: what a resource acquires is
  released when the run ends, in the reverse order of acquisition.

## Install

```sh
pip install chibi-izumi        # or: uv add chibi-izumi
```

The distribution is named `chibi-izumi` and the package `izumi.distage`:

<!-- fragment -->
```python
from izumi.distage import Injector, ModuleDef, PlannerInput
```

## Concepts

| Concept | Meaning | In code |
| --- | --- | --- |
| Key | A component: its type and, optionally, a name | `DIKey.of(T)`, `DIKey.of(T, "name")`, `Annotated[T, Id("name")]` |
| Functoid | A callable together with the list of what it needs | `Functoid.of`, `map`, `annotate_arg`, `add_dependency` |
| Binding | How the component of a key is made, and under which choices | `make`, `many`, `modify`, `make_subcontext` |
| Module | An immutable collection of bindings | `ModuleDef` (the builder), `Module`, `overridden_by` |
| Axis | A dimension in which assemblies differ, with a closed list of choices | `class Repo(Axis)` |
| Activation | A choice on some or all axes | `Activation(Repo.Prod)` |
| Roots | The components that a plan is made for | `Roots.target(Service)`, `Roots.everything()` |
| Plan | Which bindings make the roots, and in which order | `Injector.plan` |
| Locator | The components that executing a plan produced | `Injector.produce`, `get`, `close` |
| Report | Whether every activation gives a plan | `Injector.verify` |

A plan is computed from declarations alone. The library hands a provider nothing through which it
could ask for a component while it runs, so what a constructor needs is known before it is called.
That is what makes it possible to plan, to leave out what the roots do not need, and to verify.

## Definitions

A module is written with a `ModuleDef`. The classes of an application need no decorator and no
base class: a constructor declares what it needs with the annotations of its parameters.

```python
import enum
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Protocol

from izumi.distage import Axis, Lifecycle, ModuleDef


class Repo(Axis):
    Prod = enum.auto()
    Dummy = enum.auto()


@dataclass(frozen=True)
class Config:
    url: str


class Pool:
    def __init__(self, config: Config) -> None:
        self.url = config.url


def open_pool(config: Config) -> Iterator[Pool]:
    yield Pool(config)  # what follows the yield releases the pool


class Users(Protocol):
    def names(self) -> list[str]: ...


class PostgresUsers:
    def __init__(self, pool: Pool) -> None:
        self.pool = pool

    def names(self) -> list[str]:
        return [f"a user from {self.pool.url}"]


class MemoryUsers:
    def names(self) -> list[str]:
        return ["alice"]


def default_config() -> Config:
    return Config(url="postgres://shop")


module = ModuleDef()
module.make(Config).using().func(default_config)  # a function; its parameters are injected
module.make(Pool).using().from_resource(Lifecycle.from_generator(open_pool))  # acquired and released
module.make(PostgresUsers).using().type(PostgresUsers)  # a class: its constructor is called
module.make(MemoryUsers).using().value(MemoryUsers())  # a value that exists already
module.make(Users).tagged(Repo.Prod).using().ref(PostgresUsers)  # under a choice: another key's component
module.make(Users).tagged(Repo.Dummy).using().ref(MemoryUsers)
module.make(Users).named("audit").using().type(MemoryUsers)  # a second component of one type

print(module.freeze())
```

A module prints as its bindings, each with the position of its definition:

<!-- output -->
```text
make Config := __main__.default_config() (example.py:50)
make Pool := resource __main__.open_pool(Config) (example.py:51)
make PostgresUsers := __main__.PostgresUsers(Pool) (example.py:52)
make MemoryUsers := value (example.py:53)
make Users {repo:prod} := ref PostgresUsers (example.py:54)
make Users {repo:dummy} := ref MemoryUsers (example.py:55)
make Users@audit := __main__.MemoryUsers() (example.py:56)
```

The forms of the DSL:

| Form | Meaning |
| --- | --- |
| `make(T)` | starts the binding of the key of `T`; `make(Annotated[T, Id("n")])` is `make(T).named("n")` |
| `.named("n")` | the key has a name: a second component of one type |
| `.tagged(Repo.Prod, ...)` | the binding is conditional on these choices: an activation with another choice on one of their axes drops it; see "Which binding is selected" |
| `.aliased(U)`, `.aliased(U, "n")` | the same component is available under another key as well |
| `.annotated(value, ...)` | attaches values that planning ignores and tools read from `Binding.annotations` |
| `.using().value(x)` | a value that exists already |
| `.using().type(C)` | the constructor of a class |
| `.using().func(f)` | a function, plain or `async def` |
| `.using().functoid(f)` | a `Functoid` |
| `.using().from_resource(r)` | a `Lifecycle`: acquired, and released when the locator is closed |
| `.using().ref(U)`, `.ref(U, "n")` | the component of another key |
| `.using().factory_type(C)`, `.factory_func(f)` | for a key `Factory[X]`: assisted injection |
| `many(T)` | declares the set `set[T]`; alone it declares an empty set |
| `.add_value(x)`, `.add_type(C)`, `.add_func(f)`, `.add_functoid(f)` | an element |
| `.ref(U)`, `.weak(U)` | the component of another key as an element; `weak` only if something else needs it |
| `.tagged(...)` after an element | that element is a member only under these choices |
| `.named("n")` before the first element | the set has a name |
| `modify(T).by(f)` | transforms the component of `T` after it was made; `.named`, `.tagged` apply |
| `make_subcontext(T).with_submodule(m)` | the key `Subcontext[T]`; `.local_dependency(K)`, `.named`, `.tagged` apply |
| `include(m)` | adds the bindings of another module at this position |
| `freeze()` | the immutable `Module` of what is defined so far |

`ModuleDef` is the only builder. `Module`, `Binding`, `DIKey`, `Activation`, `Roots`,
`PlannerInput` and `Plan` are immutable values. Modules compose with `Module.of(a, b)`,
`a + b` and `a.overridden_by(b)`, and wherever a module is expected a `ModuleDef` is accepted and
frozen at that call. A module is usually written as a subclass:

```python
from izumi.distage import ModuleDef


class Greeter:
    pass


class AppModule(ModuleDef):
    def __init__(self) -> None:
        super().__init__()
        self.make(Greeter).using().type(Greeter)


print(AppModule().freeze().keys())
```

<!-- output -->
```text
(DIKey(__main__.Greeter),)
```

A mistake in a definition raises `DefinitionError` at the call that makes it, with the position of
the caller: a tag that is no choice of an axis, a parameter without an annotation, a second choice
of one axis, a call on a finished definition. What can only be known later is raised when the
module is frozen or composed: a definition that was started and never finished, a key that is
bound both as a single component and as a set.

```python
import enum

from izumi.distage import Axis, DefinitionError, ModuleDef


class Mode(Axis):
    Prod = enum.auto()
    Test = enum.auto()


class Clock:
    pass


class Ticker:
    def __init__(self, clock, interval: float = 1.0) -> None:
        self.clock = clock


module = ModuleDef()
for define in (
    lambda: module.make(Clock).tagged("prod"),
    lambda: module.make(Ticker).using().type(Ticker),
    lambda: module.freeze(),
):
    try:
        define()
    except DefinitionError as error:
        print(error)
```

<!-- output -->
```text
example.py:22: binding of Clock: 'prod' is not a choice: a choice is a member of an axis
example.py:23: binding of Ticker: __main__.Ticker: the parameter 'clock' has no annotation, so it is not known which component it receives
2 problems
    example.py:22: binding of Clock: no implementation: finish the definition with a method of using()
    example.py:23: binding of Ticker: no implementation: finish the definition with a method of using()
```

### Which binding is selected

The bindings of a key whose tags contradict the activation are dropped: those with a tag on an
axis for which the activation has another choice. Then:

- if one binding is left, it is selected, also when one of its axes has no choice yet;
- if several are left, one of them is selected if the activation satisfies all its tags and its
  tags are a strict superset of the tags of every other one that is left. So an untagged binding
  is a default, and a more specific binding overrides a less specific one;
- if several are left and none is such, they conflict and planning fails. Two bindings with the
  same tags that are both left conflict, two untagged ones included;
- if none is left, the key is missing, and planning fails if something requires it.

```python
import enum

from izumi.distage import Activation, Axis, Injector, ModuleDef, PlannerInput, PlanningError


class Mode(Axis):
    Prod = enum.auto()
    Test = enum.auto()


class Clock:
    pass


class SystemClock(Clock):
    pass


class FixedClock(Clock):
    pass


module = ModuleDef()
module.make(Clock).using().type(SystemClock)  # a default
module.make(Clock).tagged(Mode.Test).using().type(FixedClock)  # more specific

injector = Injector()
for activation in (Activation(Mode.Prod), Activation(Mode.Test)):
    with injector.produce(injector.plan(PlannerInput([module], activation=activation))) as locator:
        print(f"{activation}: {type(locator.get(Clock)).__name__}")

try:
    injector.plan(PlannerInput([module]))  # the axis is left open: the plan would depend on it
except PlanningError as error:
    print(error)
```

<!-- output -->
```text
mode:prod: SystemClock
mode:test: FixedClock
planning failed under the activation (empty): 1 issue

conflicting bindings: Clock
    candidates:
        make Clock := __main__.SystemClock() (example.py:24)
        make Clock {mode:test} := __main__.FixedClock() (example.py:25)
```

Counting tags is not the rule, and neither is "filter, then expect one". The full rule, with the
cases that upstream tests use and the meaning of an activation that leaves an axis open, is in
[docs/activation-semantics.md](docs/activation-semantics.md).

An axis is a subclass of `Axis`, an `enum.Enum`: its members are its choices, the list is closed,
and choices of two axes are different even when their names are equal. `StandardAxis` has the
three axes that most applications share: `Mode` (`Prod`, `Test`), `Repo` (`Prod`, `Dummy`) and
`World` (`Real`, `Mock`).

### Sets and modifications

The elements of a set are bound one by one, each under its own condition, in any number of
modules; the component is a built-in `set`. A modification transforms a component after it was
made, wherever it was bound.

```python
import enum
from dataclasses import dataclass

from izumi.distage import Activation, Axis, Injector, ModuleDef, PlannerInput


class Repo(Axis):
    Prod = enum.auto()
    Dummy = enum.auto()


@dataclass(frozen=True)
class HealthCheck:
    name: str


@dataclass(frozen=True)
class Settings:
    timeout: float


def disk_check(settings: Settings) -> HealthCheck:
    return HealthCheck(f"disk within {settings.timeout} s")


core = ModuleDef()
core.make(Settings).using().value(Settings(timeout=1.0))
core.many(HealthCheck).add_value(HealthCheck("memory")).add_func(disk_check).tagged(Repo.Prod)
core.modify(Settings).by(lambda settings: Settings(settings.timeout * 2))

plugin = ModuleDef()
plugin.many(HealthCheck).add_value(HealthCheck("queue"))  # another module adds to the same set


def report(checks: set[HealthCheck]) -> None:
    print(sorted(check.name for check in checks))


injector = Injector()
for repo in Repo:
    injector.produce_run(PlannerInput([core, plugin], activation=Activation(repo)), report)
```

<!-- output -->
```text
['disk within 2.0 s', 'memory', 'queue']
['memory', 'queue']
```

- A set has no order. An application that needs one sorts the members, or carries a rank in them.
- `weak` adds the component of another key as an element only if something else in the plan needs
  that component; a weak reference alone does not make it needed.
- The first parameter of the function given to `by` receives the component as it is so far,
  whatever its annotation says; the other parameters are injected. Modifications apply in the
  order of their definition.
- An element or a modification that is tagged on an axis which the activation leaves open fails
  planning, if its key is needed: whether it takes part is not known.

### Named dependencies

A named dependency is declared in the type of the parameter. For that a constructor mentions one
name of this library, `Id`, and only where one type has several components.

```python
from typing import Annotated

from izumi.distage import DIKey, Id, Injector, ModuleDef, PlannerInput


class Replication:
    def __init__(
        self,
        primary: Annotated[str, Id("primary")],
        replica: Annotated[str, Id("replica")],
    ) -> None:
        self.route = f"{primary} -> {replica}"


module = ModuleDef()
module.make(str).named("primary").using().value("db-1")
module.make(Annotated[str, Id("replica")]).using().value("db-2")  # the same as named("replica")
module.make(Replication).using().type(Replication)

with Injector().produce(Injector().plan(PlannerInput([module]))) as locator:
    print(locator.get(Replication).route)
    print(locator.get(str, "primary"), locator.get(DIKey.of(str, "replica")))
```

<!-- output -->
```text
db-1 -> db-2
db-1 db-2
```

A constructor that cannot be changed is given its names from outside, with
`Functoid.of(Replication).annotate_arg("primary", "primary")`; see [Functoids](#functoids).

### Optional dependencies

A parameter of type `X | None`, or one with a default, is optional. It receives the component of
its key when the plan has one, because a binding of the key is selected under the activation or a
parent locator has the component, and otherwise nothing: its default, or `None`. A key that is missing does not make planning fail when every dependency on it
is optional; a conflict among the bindings of the key is still a failure, and so is a failure of
what the selected binding needs in turn.

```python
import enum

from izumi.distage import Activation, Axis, Injector, ModuleDef, PlannerInput


class Mode(Axis):
    Prod = enum.auto()
    Test = enum.auto()


class Tracer:
    pass


class Service:
    def __init__(self, tracer: Tracer | None, retries: int = 3) -> None:
        self.tracer = tracer
        self.retries = retries


module = ModuleDef()
module.make(Tracer).tagged(Mode.Prod).using().type(Tracer)
module.make(Service).using().type(Service)


def show(service: Service) -> None:
    print(type(service.tracer).__name__, service.retries)


for mode in Mode:
    Injector().produce_run(PlannerInput([module], activation=Activation(mode)), show)
```

<!-- output -->
```text
Tracer 3
NoneType 3
```

### Functoids

A functoid is a callable together with the list of what it needs. `using().type` and
`using().func` make one from a class or a function by reading the signature: a parameter is a
dependency on the key of its annotation (automatic loggers and the assisted parameters of
factories, below, are the exceptions); `*args` and `**kwargs` are ignored; positional-only
parameters are passed by position and all others by name. String annotations and
`from __future__ import annotations` work. A parameter without an annotation, or with one that
cannot be resolved or is not a key, is a `DefinitionError` at the definition: no other parameter
is skipped silently.

Functoids are values and compose; a composition declares everything its parts need:

```python
from izumi.distage import DIKey, Functoid


class Banner:
    def __init__(self, text: str) -> None:
        self.text = text


class Migrations:
    pass


def describe(banner: Banner, title: str) -> str:
    return f"{len(banner.text)} characters for the {title}"


summary = (
    Functoid.of(describe)
    .annotate_arg("title", "title")  # the parameter depends on the str named "title"
    .map(str.upper)  # the result is transformed
    .add_dependency(DIKey.of(Migrations))  # constructed before, and not passed
)
print(summary)
```

<!-- output -->
```text
__main__.describe(Banner, str@title, +Migrations)
```

The combinators are `Functoid.of`, `Functoid.pure`, `map`, `map_async`, `annotate_arg` and
`add_dependency`. There is no `flat_map`: what a computation needs must not depend on a value that
exists only when it runs.

### Resources

A resource is a component that is acquired and released. It is bound with
`using().from_resource(...)` to a `Lifecycle`, which is made from a pair of functions, from a
context manager or from a generator function that yields once. The parameters of the acquiring
function are injected.

```python
import contextlib
from collections.abc import Iterator

from izumi.distage import Injector, Lifecycle, ModuleDef, PlannerInput


class Connection:
    pass


class Cache:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection

    def __enter__(self) -> "Cache":
        print("warm the cache")
        return self

    def __exit__(self, *failure: object) -> None:
        print("drop the cache")


class Session:
    def __init__(self, cache: Cache) -> None:
        self.cache = cache


def connect() -> Connection:
    print("connect")
    return Connection()


def disconnect(connection: Connection) -> None:
    print("disconnect")


@contextlib.contextmanager
def session(cache: Cache) -> Iterator[Session]:
    print("open a session")
    yield Session(cache)
    print("close the session")


module = ModuleDef()
module.make(Connection).using().from_resource(Lifecycle.make(connect, disconnect))
module.make(Cache).using().from_resource(Lifecycle.from_context_manager(Cache))
module.make(Session).using().from_resource(Lifecycle.from_context_manager(session))

injector = Injector()
plan = injector.plan(PlannerInput([module]))
with injector.produce(plan) as locator:
    print("use", type(locator.get(Session)).__name__)
```

<!-- output -->
```text
connect
warm the cache
open a session
use Session
close the session
drop the cache
disconnect
```

- A locator owns what its components acquired. `close()`, or leaving the `with` block, releases
  everything in the reverse order of acquisition. Every release is attempted, whatever the others
  raise; the exceptions of those that failed are raised together afterwards as one `ReleaseError`,
  an `ExceptionGroup`. What escapes a release and is no `Exception`, as a `KeyboardInterrupt` or a
  cancellation, is not a failure of the release: the remaining releases are still attempted, then
  it propagates as itself, with the failures of the others as notes.
- A context manager is entered to acquire and left with `__exit__(None, None, None)` to release,
  and a generator is resumed after its `yield`. Neither sees, nor can suppress, the exception that
  ended the use of the locator; the same holds for the asynchronous forms.
- When a constructor fails halfway through a plan, what was acquired before it is released, in
  reverse order, and a `ProvisioningError` with the key and the binding is raised from the failure.
- `Lifecycle.from_generator(fn)` takes a generator function that yields the component once, as the
  quickstart does; `Lifecycle.pure(value)` and `Lifecycle.from_factory(fn)` have nothing to release.
- Closing again does nothing. A `close()` from another thread waits until the releases of the
  first are done; a release function that closes its own locator returns at once.
- A locator that is garbage-collected without having been closed releases nothing and emits a
  `ResourceWarning` if it holds something.

### Async

A provider, a resource and a function that runs against a locator may be declared with
`async def`. A plan with such a step is executed in an event loop with `produce_async`, and its
locator is closed with `aclose` or `async with`. Steps run one after another.

```python
import asyncio
from collections.abc import AsyncIterator

from izumi.distage import DistageError, Injector, Lifecycle, ModuleDef, PlannerInput


class Connection:
    async def fetch(self) -> str:
        return "42"


async def connect() -> AsyncIterator[Connection]:
    print("connect")
    yield Connection()
    print("disconnect")


class Answers:
    def __init__(self, connection: Connection) -> None:  # a plain class among async components
        self.connection = connection


module = ModuleDef()
module.make(Connection).using().from_resource(Lifecycle.from_generator(connect))
module.make(Answers).using().type(Answers)


async def answer(answers: Answers) -> str:
    return await answers.connection.fetch()


async def main() -> None:
    injector = Injector()
    print(await injector.produce_run_async(PlannerInput([module]), answer))

    plan = injector.plan(PlannerInput([module]))
    async with await injector.produce_async(plan) as locator:
        print(await locator.run_async(answer))

    try:
        injector.produce(plan)
    except DistageError as error:
        print(error)


asyncio.run(main())
```

<!-- output -->
```text
connect
disconnect
42
connect
42
disconnect
the plan needs an event loop: making Connection is asynchronous. Execute it with produce_async(), or with the asynchronous form of the run
```

- What is asynchronous is known from declarations: a function is asynchronous when it is declared
  with `async def`. A plain function that returns a coroutine is refused when it is called, and
  the synchronous `produce`, `produce_run`, `run`, `close` and `Factory.create` refuse what needs
  an event loop before anything runs, instead of handing out a coroutine that nobody awaits.
- A cancellation of the task that awaits `produce_async` releases what was acquired and
  continues. A cancellation that arrives while an asynchronous release is awaited is delivered to
  that release function. If it lets the cancellation escape, the remaining releases are still
  attempted and the cancellation continues afterwards; if it swallows the cancellation, that ends
  it, as anywhere in `asyncio`. Nothing is shielded and nothing is retried.
- A second `aclose()` while the first is in progress returns at once; it does not wait.
- A resource from an async generator must be released in the event loop that acquired it.

### Subcontexts

A subcontext makes its component anew for every run, from a module of its own and from values the
caller passes, and releases what the run acquired when the run ends. A typical use is one request:

```python
from izumi.distage import Injector, ModuleDef, PlannerInput, Subcontext


class Request:
    def __init__(self, id: str) -> None:
        self.id = id


class Orders:  # shared by all requests
    def __init__(self) -> None:
        self.placed: list[str] = []


class OrderHandler:  # made for every request
    def __init__(self, request: Request, orders: Orders) -> None:
        self.request = request
        self.orders = orders

    def handle(self) -> str:
        self.orders.placed.append(self.request.id)
        return f"placed {self.request.id} as order {len(self.orders.placed)}"


class Server:
    def __init__(self, handlers: Subcontext[OrderHandler]) -> None:
        self.handlers = handlers

    def serve(self, request: Request) -> str:
        with self.handlers.provide(Request, request).produce() as handler:
            return handler.handle()


requests = ModuleDef()  # what is bound here is made for every request
requests.make(OrderHandler).using().type(OrderHandler)

app = ModuleDef()
app.make(Orders).using().type(Orders)
app.make_subcontext(OrderHandler).with_submodule(requests).local_dependency(Request)
app.make(Server).using().type(Server)

injector = Injector()
plan = injector.plan(PlannerInput([app]))
print(plan)
with injector.produce(plan) as locator:
    server = locator.get(Server)
    print(server.serve(Request("r-1")))
    print(server.serve(Request("r-2")))
```

<!-- output -->
```text
plan for Orders, Subcontext[OrderHandler], Server under the activation (empty)
  make Orders := __main__.Orders() (example.py:37)
  make Subcontext[OrderHandler] := subcontext of OrderHandler (local: Request) (example.py:38)
    each run, for OrderHandler:
      local Request
      import Orders
      make OrderHandler := __main__.OrderHandler(Request, Orders) (example.py:34)
  make Server := __main__.Server(Subcontext[OrderHandler]) (example.py:39)
placed r-1 as order 1
placed r-2 as order 2
```

What the module of a subcontext does not bind comes from the application and is shared by all
runs. The module is planned and verified together with the application, under the same
activation, so a missing binding inside a subcontext is found before the first request. A local
dependency is supplied by the caller of every run with `provide` and never falls back to the
application. A binding of the same key inside the module of the subcontext takes precedence over
the caller's value, and a value that the plan of the run does not use is not used.
`produce_run(fn)` is the short form of the `with` block, and `produce_async` and
`produce_run_async` are for runs that need an event loop. The module of a subcontext may bind
subcontexts of its own; nesting deeper than about a thousand levels is not supported.

### Factories

A factory makes a new object on every call. The parameters of the constructor whose keys the
module binds are injected once, when the factory is made; the others come from the caller:

```python
from izumi.distage import Factory, Injector, ModuleDef, PlannerInput


class Greeter:
    def greet(self, name: str) -> str:
        return f"hello, {name}"


class Letter:
    def __init__(self, greeter: Greeter, recipient: str, urgent: bool = False) -> None:
        self.text = greeter.greet(recipient) + ("!" if urgent else "")


module = ModuleDef()
module.make(Greeter).using().type(Greeter)
module.make(Factory[Letter]).using().factory_type(Letter)

with Injector().produce(Injector().plan(PlannerInput([module]))) as locator:
    letters = locator.get(Factory[Letter])
    print(letters.create("alice").text)
    print(letters.create(recipient="bob", urgent=True).text)
```

<!-- output -->
```text
hello, alice
hello, bob!
```

Which parameters are injected and which are assisted is decided from the declarations, whatever
their tags: a parameter is injected when the module has a binding of its key at all, or a parent
locator has a component of it, and assisted otherwise. So the signature of `create` is the same under every
activation, and the injected dependencies are in the plan like those of any binding. A key that
an enclosing subcontext declares as a local dependency counts as bound. If the
activation contradicts every binding of an injected parameter, the parameter is a missing
dependency, or absent if it is optional; it does not become an argument of `create`. An unnamed
`logging.Logger` follows the rule of automatic loggers first, and a dependency added with
`add_dependency` is never assisted.

Too many, unknown, repeated or missing arguments of `create` raise `FactoryArgumentError`. What a
factory makes belongs to its caller: the locator neither shares nor releases it. `create_async`
awaits a constructor declared with `async def`.

### Automatic loggers

A parameter of a provider that is an unnamed `logging.Logger` receives `logging.getLogger(...)`
named after the callable that receives it, if nothing binds a logger: the logger of a class that
is bound as an interface is named after the class.

Whether that happens is decided from the declarations, whatever their tags. Any binding of the
unnamed `logging.Logger` in the module, or a logger in the parent locator, turns every such
parameter into an ordinary dependency under every activation; a binding that the activation
contradicts then makes it a missing dependency, not an automatic logger. A named logger
(`Annotated[logging.Logger, Id("audit")]`) is always an ordinary dependency. The function given to
`produce_run` follows the same rule; `Locator.run` has no plan to consult and decides by the
components that exist: the logger of the locator if it has one, else the logger of the function.

```python
import logging
from typing import Protocol

from izumi.distage import Injector, ModuleDef, PlannerInput


class Repository(Protocol):
    log: logging.Logger


class PostgresRepository:
    def __init__(self, log: logging.Logger) -> None:
        self.log = log


module = ModuleDef()
module.make(Repository).using().type(PostgresRepository)

with Injector().produce(Injector().plan(PlannerInput([module]))) as locator:
    print(locator.get(Repository).log.name)
```

<!-- output -->
```text
__main__.PostgresRepository
```

### Replacing bindings in tests

```python
from izumi.distage import Injector, Module, ModuleDef, PlannerInput


class PaymentGateway:
    def charge(self, amount: int) -> str:
        return f"charged {amount} for real"


class FakeGateway(PaymentGateway):
    def charge(self, amount: int) -> str:
        return f"pretended to charge {amount}"


class Checkout:
    def __init__(self, gateway: PaymentGateway) -> None:
        self.gateway = gateway


app = ModuleDef()
app.make(PaymentGateway).using().type(PaymentGateway)
app.make(Checkout).using().type(Checkout)

fakes = ModuleDef()
fakes.make(PaymentGateway).using().type(FakeGateway)

for_test = Module.of(app).overridden_by(fakes)


def pay(checkout: Checkout) -> None:
    print(checkout.gateway.charge(100))


Injector().produce_run(PlannerInput([for_test]), pay)
```

<!-- output -->
```text
pretended to charge 100
```

An override replaces every `make` binding of the key, whatever its tags, and the declaration of a
set. Elements of sets and modifications accumulate. Without `overridden_by`, the two bindings of `PaymentGateway` would
conflict: one binding does not replace another silently.

## Planning, running, verifying

```python
import enum

from izumi.distage import Activation, Axis, Injector, ModuleDef, PlannerInput, Roots


class Repo(Axis):
    Prod = enum.auto()
    Dummy = enum.auto()


class Config:
    pass


class Users:
    pass


class PostgresUsers(Users):
    def __init__(self, config: Config) -> None:
        self.config = config


class Server:
    def __init__(self, users: Users) -> None:
        self.users = users


class Unused:
    def __init__(self, nothing_binds_this: bytes) -> None:
        pass


module = ModuleDef()
module.make(Users).tagged(Repo.Prod).using().type(PostgresUsers)
module.make(Users).tagged(Repo.Dummy).using().type(Users)
module.make(Server).using().type(Server)
module.make(Unused).using().type(Unused)

injector = Injector()
planner_input = PlannerInput([module], Roots.target(Server), Activation(Repo.Dummy))
plan = injector.plan(planner_input)
print(plan)  # the steps, in order, with the positions of the definitions

locator = injector.produce(plan)  # every execution of a plan runs the constructors again
try:
    server = locator.get(Server)
    print(type(server.users).__name__, locator.has(Config))
finally:
    locator.close()


def serve(server: Server) -> str:  # or all of it at once
    return type(server.users).__name__


print(injector.produce_run(planner_input, serve))
```

<!-- output -->
```text
plan for Server under the activation repo:dummy
  make Users := __main__.Users() {repo:dummy} (example.py:36)
  make Server := __main__.Server(Users) (example.py:37)
Users False
Users
```

- **Roots.** `Roots.target(...)` names what the plan must make. Without roots a `PlannerInput`
  means `Roots.everything()`: every key of the module is a root as far as the activation leaves it
  a binding. `produce_run` adds the parameters of its function to the roots.
- **Only what the roots need.** `Unused` above cannot be constructed, and neither can
  `PostgresUsers`, whose `Config` nothing binds. The plan for `Server` under `repo:dummy` needs
  neither, so it is not affected. `plan.to_dot()` renders the plan as a Graphviz graph.
- **Every defect at once.** A `PlanningError` lists every failure that planning finds, not the
  first: missing bindings with the path from a root, conflicts with the bindings concerned,
  conditions on an axis that the activation leaves open, modifications of a key that nothing
  makes, and dependency cycles.
- **Parent locators.** `Injector.inherit(locator)` plans and produces on top of an existing
  locator: a key that the module does not bind is imported from it. The locators produced under a
  parent, and the runs of its subcontexts, must be closed before the parent. Nothing enforces the
  order: a child can still read what a closed parent made, so a parent that is closed first hands
  out released resources.

<!-- continues -->
```python
server = PlannerInput([module], Roots.target(Server))
print(injector.verify(server))

# Config comes from outside, for example from a parent locator
print(injector.verify(server, provided=[Config]).ok)
# or: production is not assembled from this module at all
print(injector.verify(server, exclude=[(Repo.Prod,)]).ok)
```

<!-- output -->
```text
verification failed: 1 failure, 0 unused bindings

missing binding: Config
    path: Server -> Users -> Config
    needed by:
        make Users {repo:prod} := __main__.PostgresUsers(Config) (example.py:35)
    under: repo:prod
    counterexample: repo:prod
True
True
```

`verify` decides whether planning the roots succeeds under every complete activation that is not
excluded. When it runs to the end, its failures are exact: they are the failures that planning
under each of those activations would give, found without enumerating them. `Report.ok` asks for
more than the absence of failures: it is also false when bindings are unused and that is not
allowed, and when the budget was exhausted. A report lists

- every distinct failure, as planning reports it, with the partial activation that causes it and a
  complete activation to reproduce it;
- the bindings that could apply and are never selected. They fail verification unless
  `allow_unused=True` is given;
- whether the work stopped at its `budget`. An incomplete report is not a success. The budget
  counts pairs of a key and a partial activation; one that is not positive is refused with
  `ValueError`.

`report.raise_if_failed()` raises `VerificationError`; one line in a test keeps an assembly that
nobody ran lately from breaking unnoticed. The activation of the input restricts what is verified:
`PlannerInput([module], roots, Activation(Mode.Prod))` verifies the activations that have
`mode:prod`.

## Roles

An application often has several entrypoints: a server, a migration, a one-off report. The
package `izumi.distage.roles` puts them into one program and lets every launch choose which of
them to run, as the role launcher of distage-framework does. A role is a component that is started
from the command line: a task does its work and ends, a service runs until the application is
stopped.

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


# The roles are declared next to the components they use.
module = RoleModuleDef()
module.make_role(Migrate)
module.make_role(Api)
module.make(Database).tagged(Repo.Prod).using().from_resource(Lifecycle.from_generator(connect))
module.make(Database).tagged(Repo.Dummy).using().value(Database("memory"))
module.include(BUNDLED_ROLES)  # :help, :all-tasks, :all-roles

shop = RoleAppMain(module, name="shop", default_activation=Activation(Repo.Dummy))

# One launch runs the roles that its command line names. In a program this is
#
#     if __name__ == "__main__":
#         shop.main()
#
# and the command line is
#
#     shop -u repo:prod :migrate 42 :api --listen=:8080
shop.run(
    ["-u", "repo:prod", ":migrate", "42", ":api", "--listen=:8080"],
    stderr=io.StringIO(),  # leave the log of the launcher out
    exit_immediately=True,  # do not wait for a signal
)
```

<!-- output -->
```text
connect to postgres
migrate postgres to version 42
serve postgres on :8080
stop serving
disconnect from postgres
```

- **One plan for the launch.** The roles named on the command line are the roots of one plan. The
  database above is connected once for both roles, and a launch of `:migrate` alone constructs
  nothing of the API.
- **Order.** Tasks run first, in the order of the command line; then the services start. On SIGINT
  or SIGTERM (under `main`), on a cancellation of the launch, or when a component asks for it
  through the `ShutdownInitiator`, the services are stopped in reverse and everything acquired is
  released. The same happens when a task or a service fails, and the launch raises the failure;
  `main` prints it and exits with status 1.
- **Plain or async.** `start` and what stops a service may be plain or `async def`. A launch runs
  in one event loop; `run_async` is the launch for a caller that has one already.
- **The command line.** Options of the application come first, then a section per role:
  `shop [options] :role [options] [-- free arguments] :role ...`. The launcher understands
  `-u axis:choice` (repeatable), `-ll level` and `-lf text|json` for the log. An application
  declares further options with `RoleAppMain(..., options=...)`, a role in its descriptor. An
  option that nobody declared is an error, as are free arguments for a role that takes none, an
  unknown role and an unknown choice.
- **The log.** A launch configures the root logger of the process for its duration: one handler
  that writes to the standard error, at the level of `-ll`. That is the one global effect of `run`
  and `run_async`, and it is undone when the launch ends; `main` also handles SIGINT and SIGTERM
  while it runs. Components log through loggers that are injected automatically.
- **Bundled roles.** `BUNDLED_ROLES` adds `:help`, which prints the options, the roles and the
  axes, and `:all-tasks` and `:all-roles`.
- **Checked in a test.** `RoleAppMain.check` verifies that the roles can be assembled under every
  activation that is not excluded, without starting anything. It can leave roles out
  (`roles="* -experimental"`) and exclude combinations of choices that the application does not
  support (`exclude_activations="repo:dummy world:real"`).

<!-- continues -->
```python
def test_wiring() -> None:
    shop.check().raise_if_failed()


test_wiring()
```

The package `izumi.distage.cli` is the parser of that command line. It parses 34,425 recorded
command lines as the parser of the Scala launcher does, and renders the help of the 6 recorded
schemas byte for byte as the Scala formatter does.
[docs/roles.md](docs/roles.md) describes a launch step by step, what happens on every kind of
failure and of cancellation, and the differences from upstream and from Gore; the main ones are
that roles come from the module instead of from scanned plugins, that there are no configuration
files, and that undeclared options are errors.

## Static typing

The package is typed (`py.typed`) and passes `mypy --strict`, with the one setting described
below, and pyright in strict mode. The DSL carries the types of an application through to the
checker:

<!-- fragment -->
```python
service = locator.get(Service)              # a Service
replica = locator.get(Database, "replica")  # a Database
checks = locator.get(set[HealthCheck])      # a set[HealthCheck]
letter = locator.get(Factory[Letter]).create("alice")  # a Letter

module.make(Database).using().type(PostgresDatabase)  # refused unless a PostgresDatabase is a Database
module.make(Config).using().value("not a config")     # refused
module.make(Database).using().func(connect)           # refused unless connect returns a Database
```

That an implementation fits its key is the business of these signatures alone. Nothing is checked
with `isinstance` when a component is made, and the library has no runtime type checker.

Two things need to be known:

- **mypy and abstract keys.** mypy refuses an abstract class or a protocol where `type[T]` is
  expected (`Only concrete class can be given where "type[Repository]" is expected`), and keys are
  often exactly that. A project that checks with mypy sets

  ```toml
  [tool.mypy]
  disable_error_code = ["type-abstract"]
  ```

  pyright needs nothing.
- **Type forms that are not classes.** `Annotated[Database, Id("replica")]` and
  `Callable[[int], str]` work as keys at run time, but a checker does not accept them as `type[T]`.
  Write the first as `DIKey.of(Database, "replica")`, or `make(Database).named("replica")` and
  `locator.get(Database, "replica")`; a `Callable[...]` key needs a `typing.cast`.

## What is guaranteed

- Planning and verification call no constructor and acquire nothing.
- Only what the roots need is planned and constructed. A missing dependency, a conflict or a cycle
  among bindings that the roots do not reach does not fail planning. Mistakes in the definitions
  themselves are raised where they are made.
- The same input gives the same plan, with the same text and the same order of construction, in
  processes with different hash seeds. Components are constructed after their dependencies and,
  among those that could come next, in the order of definition.
- What was acquired is released in the reverse order of acquisition: when a locator is closed,
  when a constructor fails halfway, and when the task is cancelled or interrupted. Every release
  is attempted, whatever the others raise.
- Modules, plans and injectors are immutable and may be shared between threads. The components of
  a locator do not change once it is returned; closing it is the one change.
- There is no recursion whose depth grows with the number of keys. Under Python's default
  recursion limit the tests plan and verify a chain of 20,000 keys in the solver, plan one of
  5,000 through the DSL, and produce and release one of 3,000 components.

## Relation to Scala distage and to the sibling ports

The phases, the names and the rule that selects bindings are those of distage. The rule, the
solver that holds it and the two recorded corpora that pin it come from
[Gore](https://github.com/7mind/gore), the Go port, at its commit `742f5dd`. The rule was not
ported from the documentation: Gore recorded the answers of the released `distage-core` 1.2.25 on
4,000 generated modules, and they are replayed here as ordinary tests. Of 56,459 cases, 52,885
agree and 3,574 differ in the one way listed first below; among those cases there is no other
difference.

Deliberate differences from Scala distage:

1. A set element or a modification with a condition on an axis that the activation leaves open
   fails planning only if its key is needed. Upstream refuses the whole module.
2. A key that nothing binds and something requires is a planning error, unless a parent locator
   has it. Upstream plans it as an import.
3. Verification is exact about planning failures and works on declared axes: the choices of an
   axis are the members of its enum, whether or not a binding mentions them.
4. A binding is identified by its definition: two definitions that look alike are two bindings.
5. Dependency cycles are errors. There are no proxies.
6. Modifications apply in the order of their definition.
7. Effect types are replaced by `async def` and one event loop.

The role launcher and its command-line parser are ported from distage-framework, through Gore;
see [Roles](#roles) above and [docs/roles.md](docs/roles.md) for their differences.

Deliberate differences from Gore:

| | Gore | Here |
| --- | --- | --- |
| Axes | declared with `DefineAxis`, identified by name | subclasses of `Axis`, an `enum.Enum`, identified by class |
| Optional dependencies | none | a parameter with a default or of type `X \| None` |
| Weak references in sets | not ported | `many(T).weak(K)` |
| Loggers | bound by the application | an unnamed `logging.Logger` that nothing binds is injected automatically |
| Default roots | the roots are always given | `Roots.everything()` is the default of `PlannerInput` |
| Async | none | async providers and resources through `produce_async` |
| Failures | error values | exceptions |
| Named dependencies | `AnnotateArg`, or a struct with tags | `Annotated[T, Id("name")]`, or `annotate_arg` |
| Roles | `MakeTask` and `MakeService` with a descriptor; `Start` takes a context | classes with a `descriptor` attribute; `start` and stop functions may be `async def` |

Not ported: resolution of cycles by proxies, auto-sets, locator privacy, integration checks,
by-name parameters, automatic implementations of abstract classes, configuration binding, plugins
found by scanning, and the testkit.

[docs/design-decisions.md](docs/design-decisions.md) gives the reasons and the rejected
alternatives, [docs/upstream-reference.md](docs/upstream-reference.md) the upstream revisions.

## Comparison with other Python DI libraries

This comparison is completely subjective.

| Library | Non-invasive | Staged DI | Config Axes | Subcontexts | Async | Lifecycle | Factory | Type Safety |
|---------|--------------|-----------|-------------|-------------|-------|-----------|---------|-------------|
| **chibi-izumi** | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| [dishka](https://github.com/reagento/dishka) | ✅ | ✅ | ❌ | ❌ | ✅ | ✅ | ✅ | ✅ |
| [dependency-injector](https://github.com/ets-labs/python-dependency-injector) | ⚠️ | ❌ | ⚠️ | ❌ | ✅ | ✅ | ✅ | ✅ |
| [injector](https://github.com/alecthomas/injector) | ✅ | ❌ | ❌ | ❌ | ⚠️ | ⚠️ | ✅ | ✅ |
| [inject](https://github.com/ivankorobkov/python-inject) | ⚠️ | ❌ | ❌ | ❌ | ❌ | ❌ | ⚠️ | ⚠️ |
| [punq](https://github.com/bobthemighty/punq) | ✅ | ❌ | ❌ | ❌ | ❌ | ⚠️ | ✅ | ✅ |
| [lagom](https://github.com/meadsteve/lagom) | ✅ | ❌ | ❌ | ❌ | ✅ | ⚠️ | ✅ | ✅ |
| [wireup](https://github.com/maldoinc/wireup) | ✅ | ❌ | ❌ | ❌ | ✅ | ⚠️ | ✅ | ✅ |

**Legend:** ✅ full support, ⚠️ partial or limited, ❌ not supported.

Most other libraries focus on single-pass injection and use scopes and overrides instead of
explicit configuration axes.

## How it was checked

| What | How | Where |
| --- | --- | --- |
| Selection of bindings | 56,459 recorded answers of Scala distage, replayed against the solver and through the DSL: 52,885 identical, 3,574 different in the one deliberate way, 0 otherwise | `tests/conformance/test_replay.py`, `tests/planner/test_corpus.py` |
| Verification | Compared with planning under every permitted activation on 20,000 random problems per run, with cycles, exclusions, provided keys, optional dependencies and weak elements | `tests/solver/test_verify.py` |
| Releases | A failure injected at every provider call of random plans, as an exception and as an interrupt, synchronously and in an event loop; the test requires at least 600 plans and 3,000 injected failures | `tests/provision/test_failure_injection.py` |
| Subcontexts | The tests of upstream `SubcontextTest` that do not concern effect types, transcribed | `tests/planner/test_subcontexts.py`, `tests/provision/test_subcontexts.py` |
| Command-line parser | 34,425 recorded answers of the Scala parser, and the help it renders for 6 schemas, byte for byte | `tests/conformance/clicorpus/` |
| Role launcher | The tests of Gore's launcher, which transcribe those of upstream `RoleAppTest` that are in scope; every row of the table of failures with plain and with `async def` roles; a cancellation before the launch starts, while a component is made, while a task runs, between two roles, while a service starts, while the services run, and during the stops and the releases; and two programs run as processes that are stopped by SIGINT and by SIGTERM | `tests/roles/`, `tests/docs/test_shop_launcher.py` |
| The defects of 0.1.8 | Regression tests of the correct behaviour for the defects that the review of 0.1.8 reproduced, each named after the identifier of its defect in the review (`test_a1_...`, `test_h2_...`): 61 test functions, counted with `grep -c "^def test_" tests/*/test_old_defects.py` | `tests/definition/test_old_defects.py`, `tests/planner/test_old_defects.py`, `tests/provision/test_old_defects.py`, `tests/roles/test_old_defects.py` |
| Determinism | One module planned in processes with different hash seeds | `tests/planner/test_old_defects.py` |
| Static types | Files of assignments that type-check only if the DSL infers what it should, under mypy for Python 3.12 and 3.14 and under pyright on each supported interpreter | `tests/**/typing_cases.py` |
| Interpreters | The whole suite on Python 3.12, 3.13 and 3.14; a warning fails a test | `uv run python scripts.py matrix` |
| The tests themselves | A fixed list of 602 single changes to the library, each of which the tests must notice | `uv run python scripts.py mutants` |
| These documents | 44 Python blocks of this file and of `docs/` are executed, and the outputs they show are compared; the blocks marked as fragments are only compiled | `tests/docs/` |

`tests/docs/test_numbers.py` compares the numbers of six rows with what the tests hold: the
constants that the tests of the rows "Selection of bindings", "Verification", "Releases" and
"Command-line parser" assert, the number of test functions in the files of "The defects of
0.1.8", the length of the list of mutants, and the number of blocks that `tests/docs/` runs. The
other rows state no number.

No test asserts how many tests there are. On 8 December 2026, `uv run python scripts.py matrix`
ended with `1199 passed, 4 skipped` on Python 3.12 and on 3.13 and with `1202 passed, 1 skipped`
on 3.14, and `uv run python scripts.py mutants` with
`602 mutants: 602 killed, 0 survived, 0 invalid`.

## Performance

[`examples/benchmark.py`](examples/benchmark.py) measures planning, verification and provisioning
on generated modules in which three keys in ten have a binding per choice of some axis, and one
constructor call. This is [`examples/benchmark.txt`](examples/benchmark.txt), the output of one
run of `uv run python examples/benchmark.py > examples/benchmark.txt` on 8 December 2026, with
CPython 3.13.7 on one shared machine (Xeon Platinum 8468); each time is the best of the
repetitions within that run:

<!-- quotes examples/benchmark.txt -->
```text
Python 3.13.7 (CPython), linux
   100 keys, 4 axes of 2 choices (16 activations): plan 1.9 ms, verify 2.0 ms (89 pairs examined), produce and close 87.3 us (30 components)
 1,000 keys, 8 axes of 3 choices (6,561 activations): plan 29.1 ms, verify 161.7 ms (20,469 pairs examined), produce and close 2.4 ms (776 components)
10,000 keys, 12 axes of 3 choices (531,441 activations): plan 441.9 ms, verify 1.48 s (153,587 pairs examined), produce and close 32.8 ms (8,017 components)
one constructor call: 900 ns through its functoid, 151 ns direct
```

One run on one machine shows orders of magnitude, nothing more. The file is not produced by the
tests: the test of the documents only keeps this quotation equal to it.

The cost of verification depends on the module, not on the number of activations. A module can be
built that makes it exponential in the number of axes; `budget` turns that into an incomplete
report. A plan is made once per call of `plan`, and a provider runs once per execution of a plan;
a subcontext is planned with the application, and a run of it only executes its plan.

## Examples

- [`examples/quickstart.py`](examples/quickstart.py): the program quoted above.
- [`examples/shop`](examples/shop): an application with three axes (repository, outside world, who
  manages the data directory), a set, a modification, a factory, a subcontext per request and
  resources. Its tests in `tests/docs/test_shop.py` assemble it for production, for an integration
  test and for a unit test, verify every assembly, and show a broken variant with its
  counterexample.
  It is also a role application ([`launcher.py`](examples/shop/launcher.py)) with a service, two
  tasks and options of its own; `tests/docs/test_shop_launcher.py` launches it and runs it as a
  program that a signal stops.
- [`examples/benchmark.py`](examples/benchmark.py): the measurements of the section above, with
  the output of one run in [`examples/benchmark.txt`](examples/benchmark.txt).

```sh
python -m examples.shop :help
python -m examples.shop :seed alice:100 bob:200              # place two orders and end
python -m examples.shop :api --listen=127.0.0.1:8080         # serve until interrupted
python -m examples.shop -u repo:prod :seed alice:100 :api    # seed, then serve from the same repository
python -m examples.shop -u world:real --payments-url=http://127.0.0.1:9000 :health  # needs a payment service there
```

## Development

The project uses [uv](https://docs.astral.sh/uv/); `nix develop` provides it.

```sh
uv sync
uv run python scripts.py check      # tests, ruff, mypy for Python 3.12 and 3.14, pyright
uv run python scripts.py matrix     # the tests and pyright on Python 3.12, 3.13 and 3.14
uv run python scripts.py mutants    # every listed change to the library must fail a test
uv run python scripts.py dist       # build the distributions and check what they hold
```

`test`, `lint` and `typecheck` run the parts of `check` on their own.

| Document | Content |
| --- | --- |
| [docs/activation-semantics.md](docs/activation-semantics.md) | The specification: selection, sets, weak references, optional dependencies, reachability, roots, subcontexts, verification, differences from upstream |
| [docs/roles.md](docs/roles.md) | Roles and the launcher: the command line, what a launch does, failures, cancellation, the log, the wiring check, differences from upstream and from Gore |
| [docs/architecture.md](docs/architecture.md) | Phases, modules of the package, the path from a definition to a component |
| [docs/design-decisions.md](docs/design-decisions.md) | Decisions, rejected alternatives, limits |
| [docs/upstream-reference.md](docs/upstream-reference.md) | Upstream revisions, the origin of the recorded corpora, licences |
| [docs/migration-0.2.md](docs/migration-0.2.md) | From 0.1.8 to 0.2.0: every removed, renamed and changed name and behaviour |

## Limits

- Provisioning is sequential: components are constructed one after another, also in an event loop.
- Dependency cycles are rejected, not resolved.
- The recorded corpus covers bindings, set elements and modifications in small acyclic modules. It
  does not cover subcontexts, optional dependencies or weak references, which are checked by
  directed tests and, in the solver, by the oracle instead.
- Subcontexts nested deeper than about a thousand levels are not supported: the plan of a
  subcontext is built and rendered by recursion over the nesting.
- The role launcher reads no configuration files; an application declares options of its command
  line instead. A launch configures the root logger of the process while it runs.
- A type alias declared with `type` that has parameters (`type Pair[T] = ...`) cannot be applied in
  a key.
- A set is a built-in `set`: its members must be hashable, and it has no order.

## Licence

[MIT](LICENSE).
