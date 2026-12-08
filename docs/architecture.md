# Architecture

## Phases

```text
Module + Roots + Activation        (a PlannerInput)
            |
            v
         Planner            translate -> _solver.solve -> Plan             _planner.py
            |
            v
           Plan             immutable, inspectable, reusable               plan.py
            |
            v
       Provisioner          execute, synchronously or in an event loop     _provision.py
            |
            v
   Locator + releases       read-only after produce, close releases        locator.py
```

Verification is a second consumer of the same description:

```text
Module + Roots + exclusions -> translate -> _solver.verify -> Report       verify.py
```

What holds, and where it is checked (the names are test functions under `tests/`):

| Property | Enforced by | Checked by |
| --- | --- | --- |
| A module describes a family of graphs and is immutable | `Module` and `Binding` are frozen dataclasses of tuples and frozensets; every composition builds a new module | `test_a_module_is_immutable`, `test_composition_follows_its_laws_and_never_changes_its_operands` |
| A mistake in a definition is raised where it is made | the methods of the DSL validate their arguments at the call and raise `DefinitionError` with the position of the caller | `test_a_refused_call_names_the_binding_and_the_line_of_the_caller`, `test_freeze_reports_every_unfinished_definition_with_its_position` |
| Planning and verification run no provider | of a provider they read only `Functoid.params` | `test_planning_and_verification_run_no_provider`, `test_the_planner_matches_upstream_on_every_recorded_case` (counts provider calls) |
| One place decides which binding makes a key | the planner and the verifier hand tags and activations to `_solver` as numbers and do not judge them | the corpus is replayed against the solver and through the DSL with the same result |
| Only what the roots need is planned and made | the solver walks from the roots | `test_a_plan_selects_by_activation_and_prunes`, `test_b1_a_defect_of_an_unreached_binding_does_not_fail_planning` |
| Dependencies are known before anything runs | the library passes a provider its declared arguments and no locator | by construction of `Functoid.call` |
| Conditions are data | tags are members of `Axis` subclasses, not predicates | `test_tagged_accepts_only_choices_and_one_choice_per_axis` |
| The same input gives the same plan in processes with different hash seeds | where the planner reads a `frozenset`, it sorts first | `test_a11_the_same_input_gives_the_same_plan_in_every_process`, `test_plans_are_deterministic_and_are_values` |
| A plan can be executed many times; each execution runs the providers again | `execute` fills a new locator | `test_a_plan_is_executed_into_a_locator_and_every_execution_makes_its_own_components`, `test_one_plan_is_executed_and_one_locator_is_read_from_many_threads` |
| What was acquired is released, in reverse order, also after a failure | a release is recorded as soon as its provider returns | `test_a_failure_at_every_operation_releases_exactly_what_was_acquired` |
| The synchronous and the asynchronous producer do the same | both run one coroutine, `execute` | every test of `tests/provision/` that takes the `world` fixture runs in both |

## Modules of the package

```text
izumi.distage                     the public names of the core (__init__.py)
  keys.py                         DIKey, Id, normalisation of type forms; DistageError, DefinitionError
  axis.py                         Axis, StandardAxis, Activation; ActivationError
  origin.py                       Origin: the position of a definition
  functoid.py                     Functoid, Param, Passing; reading the signatures of callables
  lifecycle.py                    Lifecycle, Acquired
  bindings.py                     Binding, BindingKind, the implementation types, Module
  errors.py                       Issue, IssueKind and the other exceptions of the core; re-exports the three above
  dsl.py                          ModuleDef and its cursors: MakeDSL, UsingDSL, SetDSL, ModifyDSL, SubcontextDSL
  roots.py planner_input.py       Roots, PlannerInput
  plan.py                         Plan, Step, StepKind, Call, Argument, Source
  _planner.py                     module -> solver problem -> plan or issues
  verify.py                       Report, Failure, VerificationError
  _provision.py                   the execution of a plan into a locator
  locator.py                      Locator, the release of what was acquired
  factory.py subcontext.py        Factory, Subcontext: what a plan makes of those bindings
  injector.py                     Injector: plan, verify, produce, produce_async, produce_run, produce_run_async
  _solver/                        the semantics, on integers: Problem, solve, verify
  cli/                            the command line of a role application
    parser.py args.py             parse, RoleAppArgs, EntrypointArgs
    arg_def.py parser_def.py      arg, flag, ParserDef and its check, the schemas of the help
    format.py                     make_docs: the help text
  roles/                          several entrypoints in one program
    role.py                       RoleTask, RoleService, RoleDescriptor, RoleTag, RoleModuleDef
    info.py                       discovery of the roles of a module; what a launch knows
    launcher.py                   RoleAppMain: run_async, run, main, check; what the launcher provides
    activation.py logs.py         the choices of -u; the log of -ll and -lf
    shutdown.py errors.py         ShutdownInitiator; RoleAppError, RoleAppFailures
    bundled.py check.py           :help, :all-tasks, :all-roles; the syntax of check
tests/conformance                 the recorded answers of Scala distage and of its command-line parser
tools/mutate                      the mutant runner and the list of mutants
examples/quickstart.py            the program that README.md quotes
examples/shop                     an application with three axes, also as a role application
```

The package `cli` knows nothing of the core. The package `roles` uses the core through
`Injector` and through its values (`Binding`, `Module`, `Functoid`); it does not reach into
`_planner`, `_provision` or `_solver`. `Origin.of_caller` looks through the whole package, so that
a role declared with `make_role` has the position of its declaration in the application.

Imports form a directed acyclic graph: there are no imports inside functions and no
`TYPE_CHECKING` blocks. That is why `DistageError`
and `DefinitionError` are defined in `keys.py` and `ActivationError` in `axis.py` (keys and axes
raise them), why `Module` lives beside `Binding` (a subcontext binding holds a module and a module
holds bindings), and why a `Subcontext` is handed the function that executes plans instead of
importing it. `errors.py` is the place to import the exceptions of the core from, except `VerificationError`,
which is defined beside the report it carries.

`_solver` knows nothing about Python types, callables or modules. A problem has keys and axes
numbered from zero, bindings with a kind (define, mutate, element, weak element), tags and
dependencies that are required or optional, roots that are required or optional, and three
properties per key: whether it is a set, whether the surroundings provide it, and which key stands
in for it when nothing binds it. `_planner.py` translates a module into such a problem and
translates the answer back. The recorded answers of the Scala implementation are replayed against
the solver directly and through the public API.

One function, `resolve` in `_solver/solve.py`, holds the rule that selects the bindings of a key
under an activation. Planning calls it with the activation as it is; verification calls it in a
mode in which an undecided condition is not decided but reported as the axis to split on.

## From a definition to a component

1. A method of `ModuleDef` (`make`, `many`, `modify`, `make_subcontext`) registers a definition
   and returns a cursor on it; the methods of the cursor change that definition and validate at
   once. `Origin.of_caller()` records the nearest frame outside the package as the position.
2. `freeze` builds one `Binding` per finished definition, and one per element and per alias, and
   refuses unfinished definitions. A binding is identified by its definition: `Binding` compares by
   identity, and freezing twice without a change gives the same objects.
3. `Module.of`, `+` and `overridden_by` build new tuples of those bindings and validate what only
   shows across definitions: a key bound both as a single component and as a set, a modification
   of a set.
4. `translate` numbers the keys, the axes and the bindings. The module of a subcontext becomes a
   **scope**: its keys are numbered separately, and a key that it does not bind falls back to the
   same key of the enclosing scope. Here the meaning of Python definitions is expressed in terms
   of the solver: an optional parameter is an optional dependency, an automatic logger and an
   assisted parameter of a factory are no dependencies, the first parameter of a modification is
   the component itself, a weak reference is a weak element.
5. `solve` walks from the roots: for every key it selects a definition, the modifications that
   apply and, for a set, the elements; it follows their dependencies; it records every failure and
   goes on with the keys that other bindings reach.
6. `Translation.plan` orders the reached keys of a scope (dependencies first, then the order of
   definition; imports before everything) and builds one `Step` per key. Every `Call` of a step
   says for each parameter where its argument comes from: a component, nothing, the logger of the
   consumer, the caller of a factory, or the component being modified. The step of a subcontext
   holds the plan of a run.
7. `execute` runs the steps into a new `Locator`. What a provider acquired is recorded as soon as
   the provider returns, so that whatever fails afterwards releases it.

## Functoids

A `Functoid` is a tuple of `Param`, a name and a function over arguments by parameter name. A
`Param` has the name of the parameter, its key, how it is passed (by position, by name, or not at
all for a dependency that only orders construction), whether it is optional and the default of
the callable. `Functoid.of` reads `inspect.signature` and the annotations of a function, a lambda,
a bound method, a class (through `__init__`, or `__new__`, or the `__call__` of its metaclass), a
`functools.partial` of those, or an object with `__call__`. Annotations are resolved with
`typing.get_type_hints`, so string annotations and `from __future__ import annotations` work on
Python 3.12 to 3.14. When some annotation of a callable cannot be evaluated, the parameters are
resolved one by one, so that the error names the parameter at fault and an annotation that belongs
to no parameter, such as that of the result, does not matter.

`Functoid.call` takes the arguments that are present and applies one rule for an absent optional
parameter: nothing is passed when it is passed by name and has a default, `None` when it has no
default, and the default itself when it is positional-only.

A `Lifecycle` is one functoid, `acquire`, whose result is an `Acquired`: the value and what
releases it, synchronously or asynchronously. Every constructor of `Lifecycle` (`make`,
`from_context_manager`, `from_generator`, ...) maps a functoid of the user's function to that
shape.

## Sync and async

There is one implementation of the walk over a plan, `execute` in `_provision.py`, and it is a
coroutine. `produce_async` awaits it. `produce` runs the same coroutine to its end on the calling
thread without an event loop (`locator.complete`): a coroutine runs like a function until it
awaits something that is not ready, and the walk awaits only what is declared asynchronous, which
a synchronous execution refuses before it acquires anything. Closing a locator, running a
subcontext and what follows a failure are written once in the same way. In the core a function is
asynchronous when it is declared with `async def`; a return value is inspected only to refuse a
coroutine, or an awaitable from a release function, that a function not declared so returns. The
role launcher differs: it awaits whatever awaitable the `start` of a role or a stop function
returns.

## Errors

Every exception derives from `DistageError`. Those of the core are importable from
`izumi.distage`, those of a launch from `izumi.distage.roles`.

| Error | When | Carries |
| --- | --- | --- |
| `DefinitionError` | a call of the DSL, `freeze`, composition of modules, `DIKey.of`, `Functoid.of`; `plan` and `verify` for two axes with one name | `problems`, and the `origin` and the `key` of the definition |
| `ActivationError` (a `DefinitionError`) | `Activation(...)` | the same |
| `PlanningError` | `plan`, `produce_run` | `activation`, `roots`, and every `Issue`: kind, key, path from a root, bindings concerned |
| `VerificationError` | `Report.raise_if_failed` | the `report` |
| `ProvisioningError` | `produce`, `produce_async`, the runs of a subcontext | `key`, `binding`, `cleanup`; raised from the failure of the provider |
| `ReleaseError` (an `ExceptionGroup`) | `close`, `aclose`, leaving `with` | the failures of the release functions, each with a note that names its key |
| `MissingInstanceError` (a `LookupError`) | `Locator.get`, `Locator.run` | `key` |
| `LocatorClosedError` | use of a closed locator | |
| `FactoryArgumentError` | `Factory.create` | the message names the parameters |
| `SubcontextError` | `Subcontext.provide`, the start of a run | the message names the local dependencies |
| `RoleAppError` | a launch: a command line that is refused, a role that failed | the exception of the role as `__cause__` |
| `RoleAppFailures` (an `ExceptionGroup` and a `RoleAppError`) | a launch with several failures | the failures |
| `DistageError` itself | a synchronous call that meets something asynchronous; a generator resource that does not yield exactly once | |

An exception of the function given to `produce_run`, `Locator.run` or a run of a subcontext is not
converted: that function is the application, not a provider. A `BaseException` that is not an
`Exception` (a cancellation, a keyboard interrupt) is never converted either: everything is
released and it continues unchanged.

## Concurrency

Modules, plans and injectors are immutable and can be shared between threads. A locator does not
change after it was returned; reading it needs no lock. `close` holds a lock for the whole walk
over the releases: every release function belongs to exactly one caller, a `close` from another
thread returns when the releases of the first are done, and a release function that closes its
own locator returns at once. A second `aclose()` while the first is in progress returns at once
and does not wait. Provisioning itself is sequential:
the steps of a plan run one after another, on the calling thread or in the calling task. A
subcontext and a factory may be used from several threads; every run has a locator of its own.

## Tests

| Kind | What | Where |
| --- | --- | --- |
| Recorded corpus | 56,459 answers of distage-core 1.2.25, replayed without a JVM | `tests/conformance/test_replay.py`, `tests/planner/test_corpus.py` |
| Recorded command lines | 34,425 parses and the help of 6 schemas of the Scala parser | `tests/conformance/clicorpus/` |
| Transcribed upstream tests | `AxisTest`, `PlanVerifierTest`, `SubcontextTest`, through the tests of Gore | `tests/solver/`, `tests/planner/test_plans.py`, `tests/planner/test_subcontexts.py`, `tests/provision/test_subcontexts.py` |
| Oracle | the verifier against planning under every permitted activation, on random problems | `tests/solver/test_verify.py`, `tests/solver/oracle.py` |
| Reference | planning against planning written as fixed points | `tests/solver/reference.py`, `tests/solver/test_extensions.py` |
| Failure injection | a failure at every provider call of random plans | `tests/provision/test_failure_injection.py` |
| Role launcher | the tests of Gore's launcher, failures and cancellation at every stage with plain and `async def` roles, and a program stopped by signals | `tests/roles/` |
| Properties | composition, value semantics, determinism, preservation under completion | `tests/definition/test_module.py`, `tests/planner/test_plans.py`, `tests/solver/test_solve.py` |
| The defects of 0.1.8 | a regression test per reproduced defect, named after its identifier in the review | `tests/*/test_old_defects.py` |
| Static types | what the DSL must infer and must refuse | `tests/**/typing_cases.py` |
| Mutants | a fixed list of single changes that the tests must notice | `tools/mutate`, `uv run python scripts.py mutants` |
| Documents | the Python blocks of README.md and docs/ that are not marked as fragments, the examples and their outputs | `tests/docs/` |
