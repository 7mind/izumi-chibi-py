# Design decisions

What was decided, what was rejected and why. Deviations from the Scala implementation that concern
which binding is selected are listed in [activation-semantics.md](activation-semantics.md),
"Differences from upstream"; this file gives the reasons that are not about semantics, and the
limits of the port. Many decisions answer a defect of version 0.1.8; those name the test that pins
the corrected behaviour (`tests/planner/test_old_defects.py`, `tests/provision/test_old_defects.py`).

## The language

**Python 3.12 is the baseline, and there is no runtime dependency.** The generics are written with
the syntax of PEP 695. The tests run on 3.12, 3.13 and 3.14, and a warning fails a test: a
coroutine that nobody awaited and a resource that nobody released arrive as warnings.

**"Implements" is a matter of static types.** That an implementation fits its key is stated by the
signatures of the DSL: `make(tpe: type[T])` gives a `MakeDSL[T]`, whose `using().type` takes a
`type[T]`, `value` a `T` and `func` a `Callable[..., T]`. Nothing is checked with `isinstance` when
a component is made. Version 0.1.x applied a runtime type checker (beartype) to six of its classes
after the fact; it is gone, and with it the only dependency. Rejected: checking every component
against its key at run time, which cannot be done for protocols without `runtime_checkable`, for
parameterised generics or for `Callable[...]`, and would make the library disagree with the type
checker in exactly the cases that are hard.

**Keys, functoids and lifecycles are covariant, and say so.** `DIKey[T]`, `Functoid[T]` and
`Lifecycle[T]` declare their type parameter with an explicit covariant `TypeVar` instead of PEP 695
syntax. From Python 3.13 on a frozen dataclass has a synthesised `__replace__`, which makes type
checkers infer a PEP 695 parameter as invariant; a `Lifecycle[Postgres]` would then not be accepted
where a `Lifecycle[Repository]` is expected. mypy is run for Python 3.12 and for 3.14 because of
differences of this kind.

**mypy needs one setting.** mypy refuses an abstract class or a protocol where `type[T]` is
expected, and a key is often one. The project disables the error code `type-abstract`, and so
does a user who checks with mypy and uses such keys. The alternative, a second set of signatures that take `object`, would
give up the inference of `locator.get(Service)`.

## Definitions

**Mistakes are raised where they are made.** The methods of the DSL validate their arguments at
the call and raise `DefinitionError` with the position of the caller. Gore collects such mistakes and
returns them from `Validate` and `Plan`, because a Go module is a package-level value and a panic
there would take the program down before `main`. In Python an exception with a traceback that ends
at the user's line is what a reader expects, and a module that could be built with a faulty
definition inside would need every later phase to check for it.

**One builder, and values everywhere else.** Of the objects that describe an application,
`ModuleDef` is the only one that changes. `Module`, `Binding`, `DIKey`, `Activation`, `Roots`,
`PlannerInput`, `Plan`, `Step`, `Functoid`, `Lifecycle`, issues and reports are frozen
dataclasses; bindings, plans, issues and reports take snapshots of the containers they are given. Version 0.1.8 declared its builder frozen and mutated
it through `object.__setattr__`.

**A definition is registered when it is started.** `module.make(Service)` without an
implementation is a mistake, and `freeze` reports it with its position. In 0.1.8 a definition
existed only once its last method had run, so an unfinished one vanished and the error was "root
key not found"; a subcontext was registered by the destructor of its builder. The objects that
`make`, `many`, `modify` and `make_subcontext` return are cursors on the definition they started,
not reusable templates: a call on a finished definition is an error.

**A binding is identified by its definition.** Scala distage treats a module as a set: two
bindings with the same key, implementation and tags are one. Whether two Python callables are "the
same implementation" cannot be decided in general, so the port follows Gore: `Binding` compares by
identity. Including one definition several times, directly or through other modules, gives one
binding; two definitions that look alike are two, and for one key without tags they conflict.

**Axes are enums.** An axis is a subclass of `Axis`, its members are its choices. That gives a
closed list, which the verifier needs (a choice that no binding mentions is still a
configuration), identity by class, and completion and type checking for free. Choices of two axes
are different even when their names are equal: 0.1.8 compared choices by their text, so a binding
tagged `Mode.Prod` was dropped under `Repo.Dummy` because `Repo` also has a member `Prod`
(`test_a4_a_tag_is_judged_against_its_own_axis`). An axis must not mix in a data type
(`class Region(str, Axis)`): its members would compare equal to plain values and to members of
other axes. Two different axis classes with one name in one planning problem are refused, because
messages and the command line of the role launcher name axes by text.

**Overrides are by key.** `overridden_by` replaces every `make` binding and every set declaration
of a key, whatever its tags, as upstream does; elements and modifications accumulate. A single
binding that overrides a set leaves the elements of the set behind, which is reported as a
definition error and not resolved silently.

**A set is a `set`.** The component of `many(T)` is a built-in `set[T]`, as in 0.1.x and upstream.
Its members must be hashable; an unhashable member fails provisioning with an error that names the
set and the element. Elements are bindings of the key of the set, not keys of their own: in 0.1.8
every module numbered its elements from zero under public named keys, so the elements that two
modules added to one set overwrote each other (`test_g2_elements_from_two_modules_are_all_in_the_set`).

**One key class.** `DIKey` is the type form and an optional name. `InstanceKey` and
`SetElementKey` of 0.1.x are gone: a set is the key of `set[T]`, a factory the key of `Factory[X]`,
a subcontext the key of `Subcontext[T]`. The aliases of `typing` and the types they stand for
are one key (`typing.List[X]` and `list[X]`), and what cannot be a key is refused with the reason: `None`, `Any`, `object`, a
union, a type variable, a string.

## Functoids

**Dependencies are declared, not asked for.** A functoid is a callable with the list of what it
needs. The library passes no provider a locator, and there is no `flat_map`: what a computation needs must
not depend on a value that exists only at provisioning.

**No parameter is skipped silently.** A parameter without an annotation, with one that cannot be
resolved, or with one that is not a key is a `DefinitionError` at the definition; only `*args` and
`**kwargs` are left out, as is what a `functools.partial` has bound. 0.1.8 dropped
such parameters, so a class in a module with `from __future__ import annotations` got no
dependencies at all and failed with a `TypeError` when it was constructed.

**One rule for optional parameters.** A parameter is optional when its type is `X | None`,
`Optional[X]`, or when it has a default; the key is that of `X` on every supported Python. In 0.1.8
`X | None` and `Optional[X]` gave different keys, which ones depended on the interpreter, and
constructors and `Locator.run` disagreed about defaults
(`test_b8c_there_is_one_rule_for_parameters_with_defaults`).

**Arguments are passed by name.** Every parameter that can be passed by name is; only
positional-only parameters are passed by position. 0.1.8 built a positional argument list and
shifted the arguments when an optional parameter was skipped
(`test_b8b_run_passes_each_argument_to_its_parameter`).

**Async is known from declarations.** A callable is asynchronous when it is declared with
`async def`. `Plan.is_async` can therefore be computed without running anything, and the
synchronous producer refuses such a plan before it acquires anything. A plain function that
returns a coroutine is an error when it is called, and so is a release function that returns an
awaitable: the core awaits nothing by guess and drops no coroutine. In 0.1.8 the synchronous
producer handed out the coroutine object as the component
(`test_c4_the_synchronous_producer_refuses_asynchronous_providers`).

**A logger belongs to its consumer.** An unnamed `logging.Logger` parameter for whose key no
binding is available is not a dependency: its argument is `logging.getLogger(functoid.name)`, the
qualified name of the class or function that receives it. The decision is made when the plan is
made and shows in the plan. In 0.1.8 `Locator.get(Logger)` named the logger after its first caller
by inspecting the stack and cached it under the key
(`test_c10_an_injected_logger_belongs_to_its_consumer`).

## Planning

**The semantics live in one place, on integers.** `izumi.distage._solver` has no Python types and
no callables. That made it possible to replay the answers of the Scala implementation, recorded
once by Gore, as ordinary tests, and it lets the planner and the verifier share the one function
that selects bindings. 0.1.8 had no such place: selection was a filter, then a count of tags, then
the order of declaration, decided along the path that reached a key first, and never an error.

**An unbound key is a planning error.** Upstream turns it into an import that fails at
provisioning. The injector knows its parent locator, so the planner can tell an import from a
mistake. `verify` takes `provided` for keys that will come from outside.

**`Roots.everything()` is the default, and its roots are optional.** `PlannerInput([module])`
makes every key of the module a root, as in 0.1.x. Under an activation some keys have no binding left;
with required roots every module with a binding per choice of an axis would fail under every
activation. So the roots of "everything" are optional: a key that the activation leaves without a
binding is absent, a key that something requires is still missing, and a conflict is still a
failure. Rejected: skipping keys that fail for any reason, which would hide conflicts.

**Cycles are errors.** Upstream resolves them with runtime proxies. A cycle among constructors is
usually a design mistake that a factory or a subcontext expresses better.

**The order of construction is defined.** Every step comes after its dependencies; among the steps
that could come next, the one that the module defines first. Elements of a set and modifications
are applied in the order of their definition. Where the planner reads a `frozenset`, the tags of a
binding for instance, it sorts first, so the plan and its text are the same in processes with
different hash seeds; 0.1.8 iterated over a set of roots and gave two different object graphs for
one program (`test_a11_the_same_input_gives_the_same_plan_in_every_process`).

**No recursion over keys.** Python allows a thousand frames by default. The walk of the solver,
the ordering of a plan and the search for cycles use explicit stacks. Three tests hold the port to
it under the default limit, each with its own length of chain: the solver plans and verifies
20,000 keys
(`test_a_chain_of_20000_keys_is_planned_and_verified_within_the_default_recursion_limit`); the
planner plans 5,000 components through the DSL, renders the plan and reports a missing binding at
the end of the chain (`test_b21_a_long_chain_is_planned_without_deep_recursion`); and provisioning
produces and releases 3,000 components
(`test_a_long_chain_is_produced_and_released_without_deep_recursion`). Recursion is used where its
depth is the nesting of subcontexts, which bounds that nesting at about a thousand levels.

## Verification

**Exact, and not by enumeration.** The method is Gore's: forward reachability with an antichain of
partial activations per key ([activation-semantics.md](activation-semantics.md), "Method"). Gore's
`docs/design-decisions.md` records the alternatives that were prototyped and measured. A module
can be built that forces exponentially many incomparable partial activations; the budget turns
that into an incomplete report, never into a success.

**The oracle stays in the tests.** Planning under every permitted activation is the definition of
the property. The verifier is compared with it on 20,000 random problems per run, with a fixed
seed, and the count can be raised for a longer run through an environment variable
(`tests/solver/test_verify.py`).

**Unused bindings fail verification, narrowly.** A binding fails verification if it is never
selected although it could be: its key is needed under some permitted activation, and its tags hold
under some permitted activation. A binding whose tags the exclusions forbid is not reported,
because excluding a choice to verify the rest would otherwise flag every binding of that choice. A
binding named in a failure is not listed a second time. `allow_unused=True` turns the check into a
listing.

**One failure, one counterexample, a count.** A defect that shows in many regions of the activation
space is reported once, with the first region, a complete activation to reproduce it, and the
number of regions. Reporting every region can be exponentially long.

**The activation of the input restricts.** `verify` takes the same `PlannerInput` as `plan`. Its
activation is not ignored and is not "the one activation to check": it permits the complete
activations that agree with it, so `Activation(Mode.Prod)` verifies production under every choice
of the other axes.

**A budget is positive.** `budget=None` is the default of the solver; zero or a negative number is
refused with `ValueError`, because a verification that may examine nothing can only answer
"incomplete".

## Provisioning

**Sequential.** Steps run one after another, on the calling thread or in the calling task.
Parallel provisioning was not in scope and would need a policy for the order of releases.

**One walk for both worlds.** The execution of a plan is one coroutine. The asynchronous entry
points await it; the synchronous ones drive it to its end without an event loop, which is possible
because it awaits only what is declared asynchronous and a synchronous execution refuses that
beforehand. Rejected: two implementations, which 0.1.8 had (`LocatorImpl` and `AsyncLocator`) and
which must be kept in step by hand; and a generator that yields what must be awaited, with two
drivers, which gives the same guarantee but makes every call of a provider a `yield` with a
protocol of its own.

**A locator owns what was acquired.** `produce` returns a locator that is closed by its user:
`close`, `aclose`, `with`, `async with`. In 0.1.8 a locator had no `close`; only `run` released,
and two runs on one locator released twice.

**An exception of a provider is a `ProvisioningError`.** By the time it is raised, the release of
everything that was acquired has been attempted; the error carries the key and the binding, is
raised `from` the cause, and holds in `cleanup` what failed to be released. A `BaseException` that
is not an `Exception` (a cancellation, a keyboard interrupt) is not converted: the releases are
attempted and it continues as what it is. An exception
of the function given to `produce_run`, `Locator.run` or a run of a subcontext is not converted
either: that function is the application, not a provider.

**`close` attempts every release.** A release that fails does not stop the others; the exceptions
are raised together as one `ReleaseError`, an `ExceptionGroup`, each with a note that names its
key. What escapes a release function and is no `Exception` (a `KeyboardInterrupt`, a
cancellation) is an interruption of the program and not a failure of the release: the remaining
releases are still attempted, and then the interruption propagates in place of a `ReleaseError`,
with the failures of the other releases as notes. A second `close` does nothing. `close()` on a
locator that holds an asynchronous release raises before it releases anything and says to use
`aclose()`.

**Cancellation is not shielded.** A cancellation that arrives while an asynchronous release is
awaited is delivered to that release function. If the function lets it escape, the remaining
releases are still attempted and the cancellation continues afterwards; a function that swallows
it has ended it, as any coroutine can. Shielding the releases would make a hanging release
uncancellable, and retrying a cancelled release would run it twice.

**Nothing enforces the order in which a parent and its children are closed.** A locator produced
under a parent, and a run of a subcontext, must be closed before the parent. A child can still
read what a closed parent made, as in Gore, so closing in the wrong order hands out released
resources (`test_a_child_still_reads_what_a_closed_parent_made`). Starting something new under a
closed parent is refused.

**A forgotten locator warns and releases nothing.** A locator that is garbage-collected with
unreleased resources emits a `ResourceWarning`. A finalizer runs at an undefined time, on an
undefined thread and outside any event loop, so it cannot keep the order of releases or await an
asynchronous one.

## Subcontexts and factories

**A subcontext is a scope of the same plan.** Its module is translated into the same solver
problem. A key that it does not bind falls back to the enclosing module, and what is reached that
way is a dependency of the subcontext: constructed once, before it, and shared by all runs. So a
missing binding inside a subcontext is found when the application is planned, the bindings inside
follow the activation, and verification covers subcontexts without special cases. In 0.1.8 a
subcontext was planned at run time with an empty activation
(`test_f3_the_bindings_inside_a_subcontext_follow_the_activation`).

**Local dependencies never fall back.** A key declared as a local dependency is not looked for in
the enclosing module, even if that module binds it: without a binding in the module of the
subcontext it is supplied by the caller of every run. A binding of the key inside that module
takes precedence over the caller's value, like any binding of the scope. A local dependency that
the plan of a run needs and that is not given is refused before anything runs; one that the plan
does not need may be left out, as upstream allows, and a value given for it is not used. A value
is given for a
declared key with `provide(key, value)`, which returns a new subcontext; 0.1.8's `provide_value`
keyed a value by the class of the instance and accepted anything.

**A run owns what it made.** Every run executes the plan of the subcontext into a child locator
and closes it when the run ends (`test_f5_a_run_releases_its_resources`).

**The dependencies of a factory are planned.** A parameter of a factory's constructor is injected
if a binding of its key is available, whatever its tags, and assisted otherwise. The decision
belongs to planning and does not depend on the activation, so the signature of `create` is the
same in every assembly, and the injected dependencies are in the plan
(`test_e1a_a_factory_works_as_the_only_root`). Where the activation contradicts every binding of an
injected parameter, the parameter is a missing dependency, or absent if it is optional; it does
not turn into an argument of `create`. 0.1.8 resolved them when `create` was called. What
a factory makes belongs to its caller: the locator neither shares nor releases it.

## Roles and the command line

What a launch does is specified in [roles.md](roles.md); this section gives the reasons.

**Roles are bindings with an annotation.** A role is declared where its component is bound, and the
launcher finds roles by reading the module. For that a binding carries annotations: values that
planning ignores and tools read back (`annotated`, `Binding.annotations`). Upstream does the same
with a tag on the binding. Rejected: a registry of roles beside the module, which has to be kept
in step with it by hand, and which 0.1.8 approximated by searching the bindings for subclasses of
the role classes with an attribute `id`.

**The descriptor is a class attribute.** `RoleTask` and `RoleService` are abstract classes, and a
role names itself with `descriptor = RoleDescriptor(...)`, as it did with `id` in 0.1.x and as
upstream does in the companion object. `make_role(cls)` reads it; `RoleTag.of(cls)` is there for a
role that needs tags or another constructor. Gore gives the descriptor to the declaration instead,
because a Go type has no place for it.

**A service returns its stop function.** `start` returns when the service runs, with what stops
it. The launcher therefore knows when a service has started, can start the next one after it,
tell a failure to start from a later one, and stop the services one by one in reverse. Rejected:
a `run()` that blocks until cancelled. With it "has started" is not observable and the services
end in no order. A service written that way is adapted in a few lines: start a task, return a
function that cancels it and waits.

**One event loop per launch, and roles of either colour.** A launch is a coroutine
(`run_async`); `run` and `main` are `asyncio.run` of it. A `start` is called, and what it returns
is awaited if it is awaitable, so synchronous applications pay nothing for the loop and asynchronous
ones need no adapter. Components are produced with `produce_async` for the same reason.

**Stopping is not shielded, and the event loop gets a turn at the seams.** A cancellation that
arrives while a stop function or a release is awaited is delivered to it, and the others still
run, as the core rules for releases. So that a cancellation which is already pending does not land
in the first stop function, the launch lets the event loop run once before every role, and once
more before stopping and before releasing.

**The cause of a shutdown is an `Exception`, read at the end.** `ShutdownInitiator.initiate(cause)`
makes the launch fail with the cause. A `BaseException` that is not an `Exception` is refused at
the call: what interrupts a program is raised, and a stored `KeyboardInterrupt` that is raised
later from another place would be neither an interrupt nor a failure. The cause is read when the
launch ends, so that a component which gives up while the application is being stopped is still
heard.

**The launcher is a value.** `RoleAppMain` is an immutable dataclass with what applications set
(modules, name, default activation, required roles, options). What the launcher provides to the
application is bound in the module that is planned, where a binding of the application replaces
it through `overridden_by`. Version 0.1.8 had a mutable `RoleAppMain` with `add_module`.

**The launcher configures the root logger, and only for the launch.** Python's loggers are one
tree for the process, and components get loggers named after themselves by automatic injection;
the place from which a launch can route all of them to its standard error at its level is the
root. So a launch puts one handler there and restores what was there when it ends. This is the one
global effect of `run` and `run_async`; `main` also handles SIGINT and SIGTERM while it runs, and
puts the previous handlers back. Rejected: binding a `logging.Logger` as Gore binds its `*slog.Logger`,
which would replace the automatic loggers by one logger for everything; and leaving logging to the
application, which makes `-ll` and `-lf` promises that the launcher cannot keep.

**The command line is checked against what is declared.** An option that neither the launcher, the
application nor the role declares is an error, as are free arguments for a role that takes none.
Upstream ignores both and lists the check as work to do. A mistyped `--lisen=:80` that silently
leaves a server on its default port is the case this prevents.

**The parser is upstream's, including what looks odd.** `:name` starts a role even after `--`, and
a flag before a plain word takes the word as its value. Both are kept, and 34,425 recorded parses
hold the port to it. Changing them would make a command line mean something else here than under
the Scala launcher.

**`:all-roles` finishes what it began.** Once it starts the services of the application, a request
to stop takes effect when all of them have started, as in Gore: the role is one service to the
launcher, and a half-started set would have to be stopped from inside a `start` that has not
returned. A cancellation does end the start, and what runs by then is stopped.

**An unknown role is a failure.** 0.1.8 printed a message and went on, and the process exited
with status 0 (`test_h1_an_unknown_role_fails_the_launch`); it also planned and produced every role
on its own and released nothing
(`test_h2_the_roles_of_a_launch_share_their_components_and_release_them`).

## The documents and the tests

**The corpora are copied, not recorded again.** The recorded answers of Scala distage and of its
command-line parser are data of Gore; this repository holds unchanged copies, checks their SHA-256
and names Gore's commit. Recording needs a JVM, scala-cli and the driver, which live in Gore.

**A document is a test.** Every Python block of `README.md` and of `docs/` is executed, unless it
is marked as a fragment, which is only compiled; the outputs shown are compared, quoted files are compared with the files, and the number of blocks
that run and that do not is asserted per document, so a block cannot silently stop being run
(`tests/docs/`). The examples of the README of 0.1.8 were executed as well; they stated their
results in comments, which nothing compared.

**A fixed list of mutants.** `tools/mutate` holds single changes to the library, each of which a
named part of the tests must notice. A list, and not a mutation framework, keeps the run short and
every mutant a statement about the specification.

## Limits of the port

Not ported from distage: resolution of cycles by proxies; auto-sets; locator privacy; integration
checks; by-name parameters; automatic implementations of abstract classes (auto-traits and
auto-factories); effect types, in whose place `async def` and one event loop are supported;
configuration binding and the configuration files of the role launcher; plugins found by
scanning; and the testkit.
