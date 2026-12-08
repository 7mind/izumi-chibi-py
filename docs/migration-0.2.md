# Migrating from 0.1.8 to 0.2.0

Version 0.2.0 keeps the vocabulary of 0.1.x (`ModuleDef`, `make`, `many`, `named`, `tagged`,
`using`, `aliased`, `Injector`, `PlannerInput`, `Roots`, `Activation`, `Locator`, `Plan`,
`Lifecycle`, `Factory`, `Subcontext`, `Id`) and replaces the machinery behind it. Nothing of the
old machinery is kept for compatibility: there are no aliases for removed names. This file lists
every removed, renamed and changed public name with its replacement, and every changed behaviour.

Blocks headed "0.1.8" are not run. Blocks headed "0.2.0" are executed by the tests of this
repository, after this common beginning:

```python
import enum
import logging
from collections.abc import Iterator
from typing import Annotated

from izumi.distage import (
    Activation,
    Axis,
    DefinitionError,
    DIKey,
    Factory,
    Functoid,
    Id,
    Injector,
    Lifecycle,
    Module,
    ModuleDef,
    PlannerInput,
    PlanningError,
    Roots,
    StandardAxis,
    Subcontext,
)


class Database:
    def __init__(self, url: str = "memory") -> None:
        self.url = url


class Postgres(Database):
    pass


class Service:
    def __init__(self, database: Database) -> None:
        self.database = database


class Plugin:
    def __init__(self, name: str) -> None:
        self.name = name


injector = Injector()
```

## Imports and packaging

The names of the core are imported from `izumi.distage`, those of the role launcher from
`izumi.distage.roles`, and those of the command line from `izumi.distage.cli`. The modules
`izumi.distage.model`, `izumi.distage.activation`, `izumi.distage.tag` and the other modules of
0.1.8 are gone.

<!-- fragment -->
```python
# 0.1.8
from izumi.distage import ModuleDef, Injector, PlannerInput
from izumi.distage.model import DIKey
from izumi.distage.activation import Activation, StandardAxis
```

<!-- fragment -->
```python
# 0.2.0
from izumi.distage import Activation, DIKey, Injector, ModuleDef, PlannerInput, StandardAxis
```

| 0.1.8 | 0.2.0 |
| --- | --- |
| runtime dependency on beartype; `BeartypeCallHintViolation` for a wrong argument | no runtime dependency and no runtime type checks; the package ships `py.typed`, and mypy or pyright check the calls of the DSL |
| the sdist held whatever was in the checkout | the sdist holds what `pyproject.toml` lists: the sources, the tests, the documents, the examples and the mutant runner |
| `demo/*.py` | `examples/quickstart.py`, `examples/shop/` |

## Keys

There is one key class, `DIKey`: a type form and an optional name.

| 0.1.8 | 0.2.0 |
| --- | --- |
| `InstanceKey(T, "name")`, `InstanceKey.of(T, "name")` | `DIKey.of(T, "name")` |
| `key.target_type` | `key.tpe` |
| `SetElementKey` | removed: an element is a binding of the key of its set, not a key |
| `InstanceKey(set[T])` for a set | `DIKey.of(set[T])`, as before |
| `str(key)` gives `Database replica` | `Database@replica`; a generic key keeps its arguments: `set[Plugin]` |
| any object was accepted as a type | `None`, `Any`, `object`, a union, a type variable and a string are refused with `DefinitionError` |

<!-- fragment -->
```python
# 0.1.8
from izumi.distage import InstanceKey

key = InstanceKey(Database, "replica")
database = locator.get(key)
```

<!-- continues -->
```python
# 0.2.0
module = ModuleDef()
module.make(Database).named("replica").using().value(Database("replica-1"))

with injector.produce(injector.plan(PlannerInput([module]))) as locator:
    key = DIKey.of(Database, "replica")
    assert locator.get(key) is locator.get(Database, "replica")
    print(key, "/", repr(key))
```

<!-- output -->
```text
Database@replica / DIKey(__main__.Database, 'replica')
```

## Axes, tags and activations

An axis is an enumeration; its members are its choices. `AxisChoiceDef` and `Tag` are removed.

| 0.1.8 | 0.2.0 |
| --- | --- |
| `class Region(Axis)` with `AxisChoiceDef("Eu")` instances as attributes | `class Region(Axis)` with members: `Eu = enum.auto()` |
| `Activation({StandardAxis.Mode: StandardAxis.Mode.Prod})` | `Activation(StandardAxis.Mode.Prod)` |
| `Activation((axis, choice), ...)`, `Activation(Mode=choice)` | `Activation(choice, ...)` |
| `activation.choices`: a `dict` from axis to choice | a `frozenset` of choices |
| `activation.get_choice(axis)` | `activation.choice_of(axis)` |
| `activation.has_choice_for(axis)` | `axis in activation.axes()` |
| `activation.is_compatible_with_tags(tags)` | removed: only the solver compares tags with activations |
| `Tag("name")`, the declared parameter type of `tagged` | removed; `tagged` takes choices of axes |
| `.tagged(a).tagged(b)` | the same, or `.tagged(a, b)` |
| a tag that is no choice was dropped silently | `DefinitionError` at the call |
| an activation with a value that is no choice of an axis was accepted | `ActivationError`, also for two choices of one axis |
| `Activation(Mode=choice)`; an unknown keyword was ignored | `Activation(...)` takes choices only, by position: any keyword argument is a `TypeError` of Python |
| choices were compared by their text: `Mode.Prod` was taken for a choice of `Repo` | choices of different axes are different |

<!-- fragment -->
```python
# 0.1.8
from izumi.distage.activation import Activation, Axis, AxisChoiceDef

class Region(Axis):
    Eu = AxisChoiceDef("Eu")
    Us = AxisChoiceDef("Us")

activation = Activation({Region: Region.Eu, StandardAxis.Mode: StandardAxis.Mode.Prod})
```

<!-- continues -->
```python
# 0.2.0
class Region(Axis):
    Eu = enum.auto()
    Us = enum.auto()


activation = Activation(Region.Eu, StandardAxis.Mode.Prod)
print(activation, "/", activation.choice_of(Region), "/", StandardAxis.Repo in activation.axes())
```

<!-- output -->
```text
mode:prod, region:eu / region:eu / False
```

## The DSL

The methods of the DSL are all in snake case.

| 0.1.8 | 0.2.0 |
| --- | --- |
| `using().fromResource(lifecycle)` | `using().from_resource(lifecycle)` |
| `makeSubcontext(T)`, `.withSubmodule(m)`, `.localDependency(K)` | `make_subcontext(T)`, `.with_submodule(m)`, `.local_dependency(K)` |
| `with module.makeSubcontext(T) as sub:`; the binding was registered when the builder was destroyed | no context manager: a definition is registered when it is started |
| `makeRole(R)` | `RoleModuleDef.make_role(R)`; see "Roles" |
| `many(T).add(x)` | `many(T).add_value(x)` |
| `aliased(InstanceKey(U, "n"))` | `aliased(U, "n")`, or `aliased(DIKey.of(U, "n"))` |
| `many(T).ref(InstanceKey(U))`, `.weak(InstanceKey(U))` | `.ref(U)`, `.weak(U)`; a name or a `DIKey` as for `aliased` |
| `module.bindings` | `module.freeze().bindings` |
| `module.add_binding`, `add_lookup_operation`, `get_next_set_element_counter` | removed: bindings are made by the DSL only |
| a definition without `using()...` did not exist | `freeze` raises `DefinitionError` that names it and its position |
| `many(T)` without elements bound nothing | declares an empty set |
| `make(T)` and `many(T)` for one key: accepted | `DefinitionError` when the module is frozen or composed |

New in 0.2.0: `tagged` on an element of a set; `named` on a set; `modify(T).by(fn)`;
`using().ref(U)`; `using().functoid(f)` and `add_functoid(f)`; `annotated(...)`; `include(m)`;
`freeze()`; the immutable `Module` with `Module.of`, `+` and `overridden_by`.

<!-- fragment -->
```python
# 0.1.8
module.many(Plugin).add(Plugin("audit"))
module.make(Postgres).aliased(InstanceKey(Database, "primary")).using().type(Postgres)
module.make(Service)  # forgotten: no error
```

<!-- continues -->
```python
# 0.2.0
module = ModuleDef()
module.many(Plugin).add_value(Plugin("audit")).add_value(Plugin("trace")).tagged(StandardAxis.Mode.Test)
module.make(Postgres).aliased(Database, "primary").using().type(Postgres)
module.make(Service)  # forgotten
try:
    module.freeze()
except DefinitionError as error:
    print(error)
```

<!-- output -->
```text
example.py:66: binding of Service: no implementation: finish the definition with a method of using()
```

## Selection of bindings

0.1.8 filtered the bindings of a key by the activation, then preferred more tags, then the order
of declaration, and never reported a conflict. 0.2.0 applies the rule of Scala distage
([activation-semantics.md](activation-semantics.md)) and fails planning where the choice is not
determined.

| Module | 0.1.8 | 0.2.0 |
| --- | --- | --- |
| two untagged bindings of a key | the last one wins | `PlanningError`: conflicting bindings |
| bindings for both choices of an axis, no choice in the activation | the first one wins | conflicting bindings |
| an untagged binding beside a tagged one, axis not chosen | the tagged one | conflicting bindings; with the axis chosen, the tagged one or the default |
| `{a, b}` beside `{c}`, all three chosen | more tags win | conflicting bindings |
| the same module planned twice | could select different bindings, by the order of constructor parameters and of a set of roots | the same plan in every process |
| a binding tagged `mode:test` is selected and depends on a key with bindings per choice of `mode`, which the activation does not choose | the tags of the selected binding acted as choices for what it reached: the `mode:test` variant of the dependency | every key is selected against the activation alone: conflicting bindings |
| a missing dependency of a binding that no root needs | planning failed | not looked at |

<!-- fragment -->
```python
# 0.1.8: the tagged binding was selected although the activation made no choice
module.make(Database).using().type(Database)
module.make(Database).tagged(StandardAxis.Repo.Prod).using().type(Postgres)
database = injector.produce(injector.plan(PlannerInput([module]))).get(DIKey.of(Database))
```

<!-- continues -->
```python
# 0.2.0
module = ModuleDef()
module.make(Database).using().type(Database)
module.make(Database).tagged(StandardAxis.Repo.Prod).using().type(Postgres)
try:
    injector.plan(PlannerInput([module], Roots.target(Database)))
except PlanningError as error:
    print(error.issues[0].kind)
for repo in StandardAxis.Repo:
    plan = injector.plan(PlannerInput([module], Roots.target(Database), Activation(repo)))
    with injector.produce(plan) as locator:
        print(repo, type(locator.get(Database)).__name__)
```

<!-- output -->
```text
conflicting bindings
repo:prod Postgres
repo:dummy Database
```

The last row of the table is a hazard for modules that worked under 0.1.8. There, selecting a
tagged binding implied its tags for everything it depended on, along the path that reached a key
first, so an activation could leave out a choice that some selected binding "implied". Now the
bindings of every key are judged against the activation and nothing else
(`test_a5b_the_selection_does_not_depend_on_the_order_of_parameters`): a choice that used to be
implied must be given in the activation, and `Injector.verify` finds the activations that need it.

A test that relied on the last binding winning replaces the binding explicitly:

<!-- continues -->
```python
# 0.2.0
fakes = ModuleDef()
fakes.make(Database).using().value(Database("fake"))
for_test = Module.of(module).overridden_by(fakes)
with injector.produce(injector.plan(PlannerInput([for_test]))) as locator:
    print(locator.get(Database).url)
```

<!-- output -->
```text
fake
```

## Parameters of constructors and functions

| 0.1.8 | 0.2.0 |
| --- | --- |
| a parameter without an annotation, or with one that could not be resolved, was skipped; the constructor failed with `TypeError` at `produce` | `DefinitionError` at the definition, naming the callable and the parameter |
| in a module with `from __future__ import annotations` every dependency was dropped | string annotations are resolved |
| a parameter with a default was never injected by a constructor, and was injected by `Locator.run` | optional everywhere: it receives the component of its key if the plan has one, otherwise its default |
| `X \| None` and `Optional[X]` gave different keys, depending on the Python version | both are an optional dependency on the key of `X` |
| arguments were passed by position | by name, except positional-only parameters |
| keyword-only parameters failed at `produce` | supported |

The third row changes what a component receives without any error: a parameter such as
`url: str = "memory"` now receives the unnamed `str` of the module if the module binds one.

<!-- continues -->
```python
# 0.2.0
module = ModuleDef()
module.make(Database).using().type(Database)
with injector.produce(injector.plan(PlannerInput([module]))) as locator:
    print(locator.get(Database).url)  # nothing binds str: the default

module.make(str).using().value("postgres://shop")
with injector.produce(injector.plan(PlannerInput([module]))) as locator:
    print(locator.get(Database).url)  # 0.1.8 passed the default here as well
```

<!-- output -->
```text
memory
postgres://shop
```

## Functoids

| 0.1.8 | 0.2.0 |
| --- | --- |
| `value_functoid(x)` | `Functoid.pure(x)` |
| `class_functoid(C)`, `function_functoid(f)` | `Functoid.of(C)`, `Functoid.of(f)` |
| `set_element_functoid`, `lifecycle_functoid` | removed: elements and resources are kinds of binding |
| `functoid.keys()` | `functoid.dependencies()` |
| `functoid.sig()` | `functoid.params`: a tuple of `Param` |
| `functoid.is_async()` | the attribute `functoid.is_async` |
| `functoid.call(*args, **kwargs)` | `functoid.call(arguments)` with a mapping from parameter names to values |

New: `map`, `map_async`, `annotate_arg`, `add_dependency`, `name`, `origin`.

<!-- continues -->
```python
# 0.2.0
functoid = Functoid.of(Service)
print(functoid, functoid.dependencies(), functoid.is_async)
print(type(functoid.call({"database": Database()})).__name__)
```

<!-- output -->
```text
__main__.Service(Database) (DIKey(__main__.Database),) False
Service
```

## Planning and plans

| 0.1.8 | 0.2.0 |
| --- | --- |
| `Injector(parent_locator=locator)` | `Injector(locator)` or `Injector(parent=locator)`; `Injector.inherit(locator)` as before |
| `Injector.plan(keys, module)` | `Injector.plan(PlannerInput([module], Roots.target(*keys)))` |
| `Injector.plan_produce(input)` | `injector.produce(injector.plan(input))` |
| `Injector.create_locator_with_preresolved` | removed |
| `planner_input.modules`: a tuple of `ModuleDef` | `planner_input.module`: one immutable `Module`, frozen when the input is made |
| `Roots([key, ...])` | `Roots.target(key_or_type, ...)` |
| `Roots.target(*types)` | also takes keys: `Roots.target(DIKey.of(str, "url"))` |
| `roots.is_everything()` | the attribute `roots.is_everything` |
| `roots.keys`: a list | a tuple |
| `EverythingRoots`, `RootsFinder` | removed |
| a named key, a key of the parent locator or a set of references as a root: "Root key not found in graph" | all three are roots |
| `Plan.empty()`, `is_empty()`, `has_operation(key)`, `has_binding(key)` | `plan.steps`, `plan.step(key)` |
| `plan.keys()`: a set; `plan.get_execution_order()` | `plan.keys()`: a tuple in the order of execution |
| `DependencyGraph`, `ExecutableOp`, `Provide`, `CreateSet`, `CreateFactory` | removed; a plan is a tuple of `Step` with `StepKind`, and it prints itself (`str(plan)`, `plan.to_dot()`) |
| `CircularDependencyError`, `MissingBindingError` (in `izumi.distage.model.graph`), `ValueError` | `PlanningError`, which lists every `Issue` with its kind, key, path and bindings |
| planning stopped at the first defect | every defect that planning finds is reported |
| independent components were constructed in the reverse order of definition | in the order of definition |
| `RecursionError` for a chain of 1,500 keys whose dependents are defined first, or under an activation | no recursion over keys |

New: `Injector.verify(input, exclude=..., provided=..., budget=..., allow_unused=...)`, which
decides whether every permitted activation gives a plan and returns a `Report`.

<!-- fragment -->
```python
# 0.1.8
from izumi.distage.model.graph import CircularDependencyError, MissingBindingError

try:
    plan = injector.plan(PlannerInput([module]))
except (CircularDependencyError, MissingBindingError, ValueError):
    ...
```

<!-- continues -->
```python
# 0.2.0
module = ModuleDef()
module.make(Service).using().type(Service)
try:
    injector.plan(PlannerInput([module]))
except PlanningError as error:
    issue = error.issues[0]
    print(issue.kind, "/", issue.key, "/", " -> ".join(str(key) for key in issue.path))
```

<!-- output -->
```text
missing binding / Database / Service -> Database
```

`Roots.everything()` is still the default of `PlannerInput`. Its roots are optional: a key whose
bindings the activation all contradicts is left out of the plan and does not fail it.

## Locators and resources

There is one `Locator`. `AsyncLocator`, `LocatorEmpty` and `Locator.empty()` are removed.

| 0.1.8 | 0.2.0 |
| --- | --- |
| `locator.get(DIKey.of(T))` | the same, or `locator.get(T)`, `locator.get(T, "name")`; the result is typed as `T` |
| `locator.plan()`, `locator.has_parent()` | the attribute `locator.plan`; `locator.parent is not None` |
| `locator.has_key(key)`, `has_key_locally(key)` | `locator.has(key)`; `key in locator.keys()` for what this locator made |
| `locator.is_empty()`, `get_instance_count()` | `len(locator.keys())` |
| `locator.get(DIKey.of(logging.Logger))` made a logger named after the caller | `MissingInstanceError` unless a logger is bound; see "Loggers" |
| a missing component: `ValueError` | `MissingInstanceError`, which is a `LookupError` |
| a locator had no `close`; `locator.run(fn)` released the resources, on every run again | the locator owns what was acquired: `close()`, `aclose()`, `with`, `async with`; `run` releases nothing |
| a failure while producing released nothing | what was acquired is released in reverse order, then `ProvisioningError` is raised from the failure |
| a failing release function was logged and dropped | every release is attempted, then the failures are raised together as one `ReleaseError` (an `ExceptionGroup`) |
| `injector.produce(plan)` on a plan with async providers gave coroutine objects as components | `DistageError` before anything runs; `produce_async` executes such a plan |
| `await injector.produce_async(plan)` gave an `AsyncLocator` | a `Locator` |
| `await async_locator.run(fn)` | `await locator.run_async(fn)` |
| `await async_locator.close()` | `await locator.aclose()` |
| `injector.produce_run(input, fn)` | the same; `await injector.produce_run_async(input, fn)` is new |

A program that produced a locator and never closed it now leaks until it closes the locator, and
is told so: a locator that is garbage-collected with unreleased resources emits a
`ResourceWarning`.

<!-- fragment -->
```python
# 0.1.8: the connection was released when run returned, and again after a second run
locator = injector.produce(injector.plan(PlannerInput([module])))
locator.run(use)
```

<!-- continues -->
```python
# 0.2.0
def connect() -> Iterator[Database]:
    print("connect")
    yield Database("postgres://shop")
    print("disconnect")


def use(database: Database) -> None:
    print("use", database.url)


module = ModuleDef()
module.make(Database).using().from_resource(Lifecycle.from_generator(connect))

with injector.produce(injector.plan(PlannerInput([module]))) as locator:
    locator.run(use)
    locator.run(use)

injector.produce_run(PlannerInput([module]), use)  # or: plan, produce, run and close at once
```

<!-- output -->
```text
connect
use postgres://shop
use postgres://shop
disconnect
connect
use postgres://shop
disconnect
```

## Lifecycle

| 0.1.8 | 0.2.0 |
| --- | --- |
| `Lifecycle.fromFactory(fn)` | `Lifecycle.from_factory(fn)` |
| `lifecycle.is_acquire_async()` | `lifecycle.acquire.is_async`: acquiring is asynchronous |
| `lifecycle.is_release_async()` | no query for the release alone; `lifecycle.is_async` is true when acquiring or releasing is asynchronous |
| `Lifecycle.make(acquire, release)`, `Lifecycle.pure(value)` | as before; a `release` that cannot take the component as its one argument is a `DefinitionError` |
| async functions were detected and awaited by the async locator only | a function is asynchronous when it is declared with `async def`. A provider or an acquiring function that is not and returns a coroutine fails when it is called; a release function that is not and returns an awaitable fails when the resource is released |

New: `Lifecycle.from_context_manager`, `Lifecycle.from_async_context_manager`,
`Lifecycle.from_generator`.

## Sets

| 0.1.8 | 0.2.0 |
| --- | --- |
| elements that two modules added to one set overwrote each other | all are members |
| every element was also a public key: the key of `T` named `set-element-N` | an element is not a key |
| a weak reference was kept only if another set reference named the same key | kept if and only if something else in the plan needs the component |
| an unhashable element: a bare `TypeError` | `ProvisioningError` that names the set and the element |
| elements could not be tagged; sets could not be named | `many(T).named("n")`, `.add_value(x).tagged(choice)` |

<!-- continues -->
```python
# 0.2.0
first, second = ModuleDef(), ModuleDef()
first.many(Plugin).add_value(Plugin("audit"))
second.many(Plugin).add_value(Plugin("metrics"))
with injector.produce(injector.plan(PlannerInput([first, second]))) as locator:
    print(sorted(plugin.name for plugin in locator.get(set[Plugin])))
```

<!-- output -->
```text
['audit', 'metrics']
```

## Factories

`Factory[X]`, `factory_type`, `factory_func`, `create` and `create_async` keep their names.

| 0.1.8 | 0.2.0 |
| --- | --- |
| the dependencies of the constructor were looked up when `create` was called, and were not in the plan | they are dependencies of the factory in the plan and are injected once, when the factory is made |
| a dependency that the locator lacked had to be passed to `create` | which parameters are assisted is decided from the declarations, whatever their tags: a parameter is assisted if no binding of its key is available at all, after the rule of automatic loggers, and a dependency added with `add_dependency` never is. A parameter whose bindings the activation all contradicts is a missing dependency (absent, if optional), not an argument of `create` |
| a named dependency was passed as `create(**{"api-key": value})`, by the name of its `Id` | assisted parameters are passed by position, in the order of the constructor, or by parameter name: `create(api_key=value)` |
| a wrong call failed inside the constructor | `FactoryArgumentError` that names the parameters, before the constructor runs |
| `create` on an async constructor returned a coroutine | `DistageError`; `await factory.create_async(...)` |

<!-- fragment -->
```python
# 0.1.8
session = factory.create("user123", **{"api-key": "secret1"})
```

<!-- continues -->
```python
# 0.2.0
class UserSession:
    def __init__(self, database: Database, user: str, api_key: Annotated[str, Id("api-key")]) -> None:
        self.text = f"{user} with {api_key} on {database.url}"


module = ModuleDef()
module.make(Database).using().type(Database)
module.make(Factory[UserSession]).using().factory_type(UserSession)
with injector.produce(injector.plan(PlannerInput([module]))) as locator:
    factory = locator.get(Factory[UserSession])
    print(factory.create("user123", api_key="secret1").text)
```

<!-- output -->
```text
user123 with secret1 on memory
```

## Subcontexts

| 0.1.8 | 0.2.0 |
| --- | --- |
| every subcontext had the key `Subcontext`; a second one replaced the first | the key is `Subcontext[T]`, and `Subcontext` is generic |
| `subcontext.provide(InstanceKey(K), value)` | `subcontext.provide(K, value)`, or with a `DIKey` |
| `subcontext.provide_value(value)`, keyed by the class of the value | removed: name the declared key with `provide` |
| any value was accepted | a key that is not declared as a local dependency, or that is given twice, is a `SubcontextError` |
| `subcontext.produce()` returned the component and released nothing | `with subcontext.produce() as component:`; the run is released when the block ends |
| `subcontext.produce_run(fn)` | as before, and it releases; `produce_async` and `produce_run_async` are new |
| the module of a subcontext was planned at every run, with an empty activation | it is planned and verified with the application, under its activation |
| a missing binding inside a subcontext showed at the first run | `PlanningError` when the application is planned |

<!-- fragment -->
```python
# 0.1.8
module.makeSubcontext(Service).withSubmodule(per_request).localDependency(Database)
subcontext = locator.get(DIKey.of(Subcontext))
service = subcontext.provide_value(Database("request-1")).produce()
```

<!-- continues -->
```python
# 0.2.0
per_request = ModuleDef()
per_request.make(Service).using().type(Service)

module = ModuleDef()
module.make_subcontext(Service).with_submodule(per_request).local_dependency(Database)
with injector.produce(injector.plan(PlannerInput([module]))) as locator:
    subcontext = locator.get(Subcontext[Service])
    with subcontext.provide(Database, Database("request-1")).produce() as service:
        print(service.database.url)
```

<!-- output -->
```text
request-1
```

## Loggers

| 0.1.8 | 0.2.0 |
| --- | --- |
| an injected logger was named after the key of the binding: `PostgresRepository` bound as `Repository` logged as `Repository` | named after the class or function that receives it: `package.module.PostgresRepository` |
| `locator.get(DIKey.of(logging.Logger))` returned a logger named after its first caller | `MissingInstanceError` unless the locator has a logger, because the module binds one |
| `locator.has` and `locator.has_key` disagreed about an unbound logger | `has`, `get` and `find` agree: there is none |

A logger is still injected without any binding, into constructors, functions, and the functions
given to `run` and `produce_run`:

<!-- continues -->
```python
# 0.2.0
class Audited:
    def __init__(self, log: logging.Logger) -> None:
        self.log = log


def audit(audited: Audited, log: logging.Logger) -> None:
    print(audited.log.name, "/", log.name)


module = ModuleDef()
module.make(Audited).using().type(Audited)
injector.produce_run(PlannerInput([module]), audit)
```

<!-- output -->
```text
__main__.Audited / __main__.audit
```

## Roles

The role launcher is rewritten after the launcher of Gore and of distage-framework;
[roles.md](roles.md) describes it. The names are no longer exported from `izumi.distage`.

| 0.1.8 | 0.2.0 |
| --- | --- |
| `from izumi.distage import RoleAppMain, RoleTask, RoleService, RoleDescriptor, EntrypointArgs` | `from izumi.distage.roles import RoleAppMain, RoleDescriptor, RoleModuleDef, RoleService, RoleTask`; `from izumi.distage import cli` for `cli.EntrypointArgs` |
| `id = "hello"` as a class attribute | `descriptor = RoleDescriptor("hello")`, with the documentation, the options and `free_args` of the role |
| `RoleDescriptor`: an abstract class that nothing used | a value: `id`, `doc`, `notes`, `options`, `free_args` |
| `ModuleDef().makeRole(Hello)` | `RoleModuleDef().make_role(Hello)`; or `make(Hello).annotated(RoleTag.of(Hello))...` with the ordinary DSL |
| `RoleAppMain()`, `.add_module(m)`, `.with_activation(a)` | `RoleAppMain(m, ..., name=..., default_activation=a)`: an immutable value |
| `app.main()` | the same; `app.run(argv)` and `await app.run_async(argv)` raise instead of exiting, for tests and for callers with an event loop |
| `EntrypointArgs(role_id, raw_args)` | `cli.EntrypointArgs(raw, flags, values, free_args)`; `args.raw_args` is `args.free_args`, and declared options are read with `args.find_value(option)` and `args.has_flag(option)` |
| `parse_role_args`, `RoleInvocation` | `cli.parse`, `cli.RoleArgs` |
| the arguments of a role were whatever followed its name; what preceded the first role was ignored | the command line of distage: options of the application, then `:role [options] [-- free arguments]`; an option that nobody declared and free arguments for a role without `free_args=True` are errors |
| an activation could only be given in the program | `-u axis:choice` on the command line replaces the default on its axis |
| an unknown role printed a message and the program exited with status 0 | the launch fails with `RoleAppError`, lists the roles there are, and `main` exits with status 1 |
| no role on the command line printed a message, status 0 | an error, unless the application has `required_roles` |
| a plan and a locator per role; nothing was released | one plan for the launch: the roles share their components, tasks run before services, and everything is released at the end |
| `RoleTask` and `RoleService` behaved alike; the result of `start` was dropped | a task ends; a service's `start` returns what stops it, and the launch waits until it is stopped by a signal, a cancellation or the `ShutdownInitiator` |
| a role that raised ended the program with a traceback, without releasing | the launch stops what runs, releases, and fails with `the task :name failed: ...`; `main` prints that and exits with status 1 |
| logging was left to `logging.basicConfig` in the program | a launch configures the root logger for its duration (`-ll`, `-lf`) and restores it afterwards |

<!-- fragment -->
```python
# 0.1.8
class HelloTask(RoleTask):
    id = "hello"

    def start(self, args: EntrypointArgs) -> None:
        print(f"Hello, {args.raw_args[0] if args.raw_args else 'World'}!")

module = ModuleDef()
module.makeRole(HelloTask)
app = RoleAppMain()
app.add_module(module)
app.main()  # python app.py :hello Alice
```

<!-- continues -->
```python
# 0.2.0
import io

from izumi.distage import cli
from izumi.distage.roles import RoleAppError, RoleAppMain, RoleDescriptor, RoleModuleDef, RoleTask


class HelloTask(RoleTask):
    descriptor = RoleDescriptor("hello", doc="greet somebody", free_args=True)

    def start(self, args: cli.EntrypointArgs) -> None:
        print(f"Hello, {args.free_args[0] if args.free_args else 'World'}!")


roles = RoleModuleDef()
roles.make_role(HelloTask)
app = RoleAppMain(roles, name="app")
# app.main() in a program: python app.py :hello Alice
app.run([":hello", "Alice"], stderr=io.StringIO())
try:
    app.run([":goodbye"], stderr=io.StringIO())
except RoleAppError as error:
    print(str(error).splitlines()[0])
```

<!-- output -->
```text
Hello, Alice!
unknown roles: goodbye
```
