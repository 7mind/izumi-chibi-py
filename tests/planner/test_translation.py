"""How definitions are translated for the solver: one directed test for each rule."""

import logging
from typing import Annotated

import pytest

from izumi.distage import (
    Activation,
    Binding,
    BindingKind,
    Factory,
    Functoid,
    Id,
    Injector,
    IssueKind,
    Module,
    ModuleDef,
    Origin,
    Plan,
    PlannerInput,
    PlanningError,
    Roots,
    StepKind,
    Subcontext,
)
from izumi.distage._planner import nothing_outside, plan_for
from izumi.distage.bindings import FactoryImpl
from izumi.distage.plan import Call, Source
from tests.planner.support import (
    Outside,
    Repo,
    World,
    here,
    input_of,
    issues_of,
    key,
    keys_string,
    planned,
    ran,
    s,
    step_kinds,
)

EMPTY = Activation.empty()
LOGGER = key(logging.Logger)


def sources(call: Call | None) -> dict[str, Source]:
    """The source of every argument of a call, by the name of its parameter."""
    assert call is not None
    return {argument.param.name: argument.source for argument in call.arguments}


def definition_of(plan: Plan, of: object, name: str | None = None) -> Call:
    step = plan.step(key(of, name))
    assert step is not None and step.definition is not None, f"no definition of {of}:\n{plan}"
    return step.definition


class Database:
    pass


class Cache:
    pass


class Metrics:
    pass


# ---- rule 1: roots ----


def test_everything_makes_every_key_of_the_module_an_optional_root() -> None:
    module = ModuleDef()
    module.make(Database).tagged(Repo.Prod).using().type(Database)
    module.make(Cache).using().type(Cache)
    module.many(Metrics)
    module.modify(Cache).by(lambda cache: cache)
    everything = PlannerInput([module], Roots.everything())

    prod = Injector().plan(everything.with_activation(Activation(Repo.Prod)))
    assert step_kinds(prod) == "make Database|make Cache|set set[Metrics]"
    assert prod.roots == (key(Database), key(Cache), key(set[Metrics]))
    # a key whose bindings the activation all contradicts is absent, and that is no error
    dummy = Injector().plan(everything.with_activation(Activation(Repo.Dummy)))
    assert step_kinds(dummy) == "make Cache|set set[Metrics]"
    assert dummy.roots == (key(Cache), key(set[Metrics]))
    assert dummy.step(key(Database)) is None
    # PlannerInput plans everything unless it is given roots
    assert str(Injector().plan(PlannerInput([module]))) == str(Injector().plan(everything))
    # as a required root the same key is missing
    (missing,) = issues_of(module, Activation(Repo.Dummy), Database)
    assert missing.kind is IssueKind.MISSING_BINDING


def test_a_conflict_fails_also_with_everything_as_the_roots() -> None:
    module = ModuleDef()
    module.make(Database).tagged(Repo.Prod).using().type(Database)
    module.make(Database).tagged(Repo.Dummy).using().type(Database)
    module.make(Cache).using().type(Cache)
    with pytest.raises(PlanningError) as raised:
        Injector().plan(PlannerInput([module], Roots.everything()))
    (conflict,) = raised.value.issues
    assert conflict.kind is IssueKind.CONFLICTING_BINDINGS and conflict.key == key(Database)
    # the error names the roots that were asked for
    assert raised.value.roots == (key(Database), key(Cache))
    # what an optional root needs is required of it: a missing dependency is still a failure
    requiring = ModuleDef()
    requiring.make(Cache).using().func(cache_of)
    with pytest.raises(PlanningError) as raised:
        Injector().plan(PlannerInput([requiring]))
    (missing,) = raised.value.issues
    assert missing.kind is IssueKind.MISSING_BINDING and missing.key == key(Database)
    assert keys_string(missing.path) == "Cache > Database"


def cache_of(database: Database) -> Cache:
    raise ran(database)


def test_everything_takes_the_keys_of_the_module_itself_only() -> None:
    run = ModuleDef()
    run.make(int).using().value(1)
    run.make(str).using().value("never a root")
    module = ModuleDef()
    module.make_subcontext(int).with_submodule(run)
    plan = Injector().plan(PlannerInput([module]))
    (step,) = plan.steps
    assert plan.roots == (key(Subcontext[int]),)
    assert step.subplan is not None and step_kinds(step.subplan) == "make int"
    # without roots there is nothing to do
    assert Injector().plan(PlannerInput([module], Roots.empty())).steps == ()
    assert str(Injector().plan(PlannerInput([module], Roots.empty()))) == (
        "plan for (nothing) under the activation (empty)"
    )


# ---- rule 2: optional parameters ----


class Report:
    def __init__(
        self,
        database: Database,
        cache: Cache | None,
        metrics: Metrics | None = None,
        *,
        retries: int = 3,
    ) -> None:
        self.parts = (database, cache, metrics, retries)


def test_an_optional_parameter_is_present_or_absent() -> None:
    module = ModuleDef()
    module.make(Report).using().type(Report)
    module.make(Database).using().type(Database)
    module.make(Cache).tagged(Repo.Prod).using().type(Cache)
    module.make(int).using().value(5)

    prod = planned(module, Activation(Repo.Prod), Report)
    assert step_kinds(prod) == "make Database|make Cache|make int|make Report"
    assert sources(definition_of(prod, Report)) == {
        "database": Source.COMPONENT,
        "cache": Source.COMPONENT,
        "metrics": Source.ABSENT,
        "retries": Source.COMPONENT,
    }
    step = prod.step(key(Report))
    assert step is not None and step.dependencies == (key(Database), key(Cache), key(int))

    # the binding of the cache is contradicted: the parameter goes without it
    dummy = planned(module, Activation(Repo.Dummy), Report)
    assert step_kinds(dummy) == "make Database|make int|make Report"
    assert sources(definition_of(dummy, Report))["cache"] is Source.ABSENT
    step = dummy.step(key(Report))
    assert step is not None and step.dependencies == (key(Database), key(int))
    # every parameter has its argument, in the order of the parameters
    assert [argument.param.name for argument in definition_of(dummy, Report).arguments] == [
        "database",
        "cache",
        "metrics",
        "retries",
    ]


def needs_a_cache(cache: Cache) -> str:
    raise ran(cache)


def test_a_key_that_is_optional_here_and_required_there_is_missing() -> None:
    module = ModuleDef()
    module.make(Report).using().type(Report)
    module.make(Database).using().type(Database)
    module.make(str).using().func(needs_a_cache)
    (missing,) = issues_of(module, EMPTY, Report, str)
    assert missing.kind is IssueKind.MISSING_BINDING and missing.key == key(Cache)
    # the path is the one that requires the key, and so is the binding that needs it
    assert keys_string(missing.path) == "str > Cache"
    assert [binding.key for binding in missing.bindings] == [key(str)]
    # a conflict on a key that is only optionally needed is a failure all the same
    module = ModuleDef()
    module.make(Report).using().type(Report)
    module.make(Database).using().type(Database)
    module.make(Cache).using().type(Cache)
    module.make(Cache).using().type(Cache)
    (conflict,) = issues_of(module, EMPTY, Report)
    assert conflict.kind is IssueKind.CONFLICTING_BINDINGS and conflict.key == key(Cache)


# ---- rules 3 and 4: availability and automatic loggers ----


class Audited:
    def __init__(self, log: logging.Logger, database: Database) -> None:
        self.log = log
        self.database = database


def a_logger() -> logging.Logger:
    raise ran()


def audited_module() -> ModuleDef:
    module = ModuleDef()
    module.make(Audited).using().type(Audited)
    module.make(Database).using().type(Database)
    return module


def test_a_logger_that_nothing_provides_is_not_a_dependency() -> None:
    plan = planned(audited_module(), EMPTY, Audited)
    assert step_kinds(plan) == "make Database|make Audited"
    assert sources(definition_of(plan, Audited)) == {
        "log": Source.LOGGER,
        "database": Source.COMPONENT,
    }
    step = plan.step(key(Audited))
    assert step is not None and step.dependencies == (key(Database),)
    # a logger is not a component unless something makes it one
    (missing,) = issues_of(audited_module(), EMPTY, logging.Logger)
    assert missing.kind is IssueKind.MISSING_BINDING and missing.key == LOGGER


def test_a_logger_that_the_module_binds_is_an_ordinary_dependency() -> None:
    module = audited_module()
    module.make(logging.Logger).tagged(World.Real).using().func(a_logger)
    plan = planned(module, Activation(World.Real), Audited)
    assert step_kinds(plan) == "make Database|make Logger|make Audited"
    assert sources(definition_of(plan, Audited))["log"] is Source.COMPONENT
    step = plan.step(key(Audited))
    assert step is not None and step.dependencies == (LOGGER, key(Database))
    # the binding exists, whatever its tags: when the activation contradicts it, the logger is
    # missing and no automatic one stands in
    (missing,) = issues_of(module, Activation(World.Mock), Audited)
    assert missing.kind is IssueKind.MISSING_BINDING and missing.key == LOGGER
    assert keys_string(missing.path) == "Audited > Logger"


def test_a_logger_that_the_parent_has_is_imported() -> None:
    plan = planned(audited_module(), EMPTY, Audited, injector=Injector(Outside(logging.Logger)))
    assert step_kinds(plan) == "import Logger|make Database|make Audited"
    assert sources(definition_of(plan, Audited))["log"] is Source.COMPONENT


def test_a_logger_inside_a_subcontext() -> None:
    run = ModuleDef()
    run.make(Audited).using().type(Audited)
    run.make(Database).using().type(Database)

    def subplan_of(module: ModuleDef, injector: Injector | None = None) -> Plan:
        step = planned(module, EMPTY, Subcontext[Audited], injector=injector).steps[-1]
        assert step.subplan is not None
        return step.subplan

    # nothing provides a logger: automatic
    unbound = ModuleDef()
    unbound.make_subcontext(Audited).with_submodule(run)
    plan = subplan_of(unbound)
    assert step_kinds(plan) == "make Database|make Audited"
    assert sources(definition_of(plan, Audited))["log"] is Source.LOGGER
    # the enclosing scope binds a logger: the run takes it from there
    enclosing = ModuleDef()
    enclosing.make_subcontext(Audited).with_submodule(run)
    enclosing.make(logging.Logger).using().func(a_logger)
    plan = subplan_of(enclosing)
    assert step_kinds(plan) == "import Logger|make Database|make Audited"
    assert sources(definition_of(plan, Audited))["log"] is Source.COMPONENT
    # the parent locator has one: it reaches the run through the enclosing plan
    outer = planned(unbound, EMPTY, Subcontext[Audited], injector=Injector(Outside(logging.Logger)))
    assert step_kinds(outer) == "import Logger|make Subcontext[Audited]"
    assert outer.steps[-1].dependencies == (LOGGER,)
    # the logger is a local dependency of the subcontext
    local = ModuleDef()
    local.make_subcontext(Audited).with_submodule(run).local_dependency(logging.Logger)
    plan = subplan_of(local)
    assert step_kinds(plan) == "local Logger|make Database|make Audited"
    assert sources(definition_of(plan, Audited))["log"] is Source.COMPONENT


class NamedLog:
    def __init__(self, log: Annotated[logging.Logger, Id("audit")]) -> None:
        self.log = log


class MaybeLog:
    def __init__(self, log: logging.Logger | None = None) -> None:
        self.log = log


def test_only_an_unnamed_logger_is_automatic() -> None:
    module = ModuleDef()
    module.make(NamedLog).using().type(NamedLog)
    module.make(MaybeLog).using().type(MaybeLog)
    (missing,) = issues_of(module, EMPTY, NamedLog)
    assert missing.kind is IssueKind.MISSING_BINDING
    assert missing.key == key(logging.Logger, "audit")
    # an optional logger that nothing provides is automatic too, not absent
    plan = planned(module, EMPTY, MaybeLog)
    assert sources(definition_of(plan, MaybeLog)) == {"log": Source.LOGGER}


# ---- rule 5: factories ----


class Session:
    def __init__(
        self,
        database: Database,
        user: str,
        log: logging.Logger,
        cache: Cache | None = None,
        note: Annotated[str, Id("note")] | None = None,
    ) -> None:
        self.parts = (database, user, log, cache, note)


def session_module() -> ModuleDef:
    module = ModuleDef()
    module.make(Factory[Session]).using().factory_type(Session)
    module.make(Database).tagged(Repo.Prod).using().type(Database)
    module.make(Cache).tagged(World.Real).using().type(Cache)
    return module


def test_a_factory_injects_what_is_available_and_leaves_the_rest_to_its_caller() -> None:
    module = session_module()
    plan = planned(module, Activation(Repo.Prod, World.Real), Factory[Session])
    # a factory as the only root brings what it injects into the plan
    assert step_kinds(plan) == "make Database|make Cache|make Factory[Session]"
    assert sources(definition_of(plan, Factory[Session])) == {
        "database": Source.COMPONENT,
        "user": Source.ASSISTED,
        "log": Source.LOGGER,
        "cache": Source.COMPONENT,
        "note": Source.ASSISTED,
    }
    step = plan.step(key(Factory[Session]))
    assert step is not None and step.dependencies == (key(Database), key(Cache))
    # an optional injected parameter whose binding the activation contradicts is absent
    mock = planned(module, Activation(Repo.Prod, World.Mock), Factory[Session])
    assert step_kinds(mock) == "make Database|make Factory[Session]"
    assert sources(definition_of(mock, Factory[Session]))["cache"] is Source.ABSENT


def test_an_injected_parameter_of_a_factory_without_a_binding_is_missing_not_assisted() -> None:
    (missing,) = issues_of(session_module(), Activation(Repo.Dummy), Factory[Session])
    assert missing.kind is IssueKind.MISSING_BINDING and missing.key == key(Database)
    assert keys_string(missing.path) == "Factory[Session] > Database"
    assert [binding.key for binding in missing.bindings] == [key(Factory[Session])]


def test_what_a_factory_injects_follows_availability() -> None:
    # a bound logger is injected; what the parent has is injected; a string that is bound is too
    module = session_module()
    module.make(logging.Logger).using().func(a_logger)
    module.make(str).using().value("fixed user")
    plan = planned(
        module,
        Activation(Repo.Prod, World.Real),
        Factory[Session],
        injector=Injector(Outside(s("note"))),
    )
    assert sources(definition_of(plan, Factory[Session])) == {
        "database": Source.COMPONENT,
        "user": Source.COMPONENT,
        "log": Source.COMPONENT,
        "cache": Source.COMPONENT,
        "note": Source.COMPONENT,
    }
    assert plan.imports() == (s("note"),)


def make_session(user: str) -> Session:
    raise ran(user)


def test_an_added_dependency_of_a_factory_is_never_assisted() -> None:
    # a dependency that is not passed to the function cannot be given by a caller of the factory
    functoid = Functoid.of(make_session).add_dependency(key(Database))
    factory = Binding(
        key(Factory[Session]),
        BindingKind.MAKE,
        frozenset(),
        FactoryImpl(functoid, Session),
        Origin(__file__, here(0)),
        (),
    )
    (missing,) = issues_of(Module((factory,)), EMPTY, Factory[Session])
    assert missing.kind is IssueKind.MISSING_BINDING and missing.key == key(Database)
    with_database = ModuleDef()
    with_database.include(Module((factory,)))
    with_database.make(Database).using().type(Database)
    plan = planned(with_database, EMPTY, Factory[Session])
    assert sources(definition_of(plan, Factory[Session])) == {
        "user": Source.ASSISTED,
        "+Database": Source.COMPONENT,
    }


# ---- rule 6: modifications ----


def decorate(component: Database, cache: Cache, again: Database) -> Database:
    raise ran(component, cache, again)


def test_the_first_parameter_of_a_modification_is_the_component() -> None:
    module = ModuleDef()
    module.make(Database).using().type(Database)
    module.make(Cache).using().type(Cache)
    module.modify(Database).by(decorate)
    # whatever the annotation of the first parameter says
    module.modify(Database).by(lambda anything: anything)

    plan = planned(module, EMPTY, Database)
    assert step_kinds(plan) == "make Cache|make Database"
    step = plan.step(key(Database))
    assert step is not None and len(step.modifications) == 2
    # a dependency of a modification on the key it modifies is not an edge: the component is at
    # hand, and the key does not depend on itself
    assert sources(step.modifications[0]) == {
        "component": Source.SELF,
        "cache": Source.COMPONENT,
        "again": Source.SELF,
    }
    assert sources(step.modifications[1]) == {"anything": Source.SELF}
    assert step.dependencies == (key(Cache),)
    assert Injector().verify(input_of(module, Database)).ok


def cache_from(database: Database) -> Cache:
    raise ran(database)


def test_a_modification_that_needs_what_needs_its_key_is_a_cycle() -> None:
    module = ModuleDef()
    module.make(Database).using().type(Database)
    module.make(Cache).using().func(cache_from)
    module.modify(Database).by(decorate)
    (cycle,) = issues_of(module, EMPTY, Database)
    assert cycle.kind is IssueKind.DEPENDENCY_CYCLE
    assert keys_string(cycle.cycle) == "Database > Cache"
    assert [str(binding.kind) for binding in cycle.bindings] == ["modify", "make"]


# ---- rule 7: references and weak references ----


class Plugin:
    pass


class Audit(Plugin):
    pass


class Trace(Plugin):
    pass


def uses_trace(trace: Trace) -> str:
    raise ran(trace)


def plugins() -> ModuleDef:
    module = ModuleDef()
    module.make(Audit).using().type(Audit)
    module.make(Trace).using().type(Trace)
    module.make(Plugin).using().ref(Audit)
    module.many(Plugin).ref(Audit).weak(Trace).tagged(Repo.Prod)
    module.make(str).using().func(uses_trace)
    return module


def test_a_reference_is_a_dependency_on_its_target() -> None:
    plan = planned(plugins(), EMPTY, Plugin)
    assert step_kinds(plan) == "make Audit|make Plugin"
    step = plan.step(key(Plugin))
    assert step is not None and step.dependencies == (key(Audit),)
    assert step.definition is not None and step.definition.arguments == ()
    # an alias is a reference
    aliased = ModuleDef()
    aliased.make(Audit).aliased(Plugin).using().type(Audit)
    assert step_kinds(planned(aliased, EMPTY, Plugin)) == "make Audit|make Plugin"
    # a reference to a key that nothing makes
    dangling = ModuleDef()
    dangling.make(Plugin).using().ref(Audit)
    (missing,) = issues_of(dangling, EMPTY, Plugin)
    assert missing.kind is IssueKind.MISSING_BINDING and missing.key == key(Audit)


def test_a_weak_reference_is_a_member_when_something_else_needs_its_target() -> None:
    module = plugins()
    members = key(set[Plugin])
    # retained: the string needs the trace
    retained = planned(module, Activation(Repo.Prod), members, str)
    assert step_kinds(retained) == "make Audit|make Trace|set set[Plugin]|make str"
    step = retained.step(members)
    assert step is not None and step.dependencies == (key(Audit), key(Trace))
    assert [str(call.binding).split(" (")[0] for call in step.elements] == [
        "element set[Plugin] := ref Audit",
        "element set[Plugin] {repo:prod} := weak ref Trace",
    ]
    # dropped: nothing else needs the trace, so the plan does not make it and the set lacks it
    dropped = planned(module, Activation(Repo.Prod), members)
    assert step_kinds(dropped) == "make Audit|set set[Plugin]"
    step = dropped.step(members)
    assert step is not None and step.dependencies == (key(Audit),)
    assert len(step.elements) == 1 and "weak" not in str(step.elements[0].binding)
    # contradicted: not a member although the trace is made
    contradicted = planned(module, Activation(Repo.Dummy), members, str)
    step = contradicted.step(members)
    assert step is not None and len(step.elements) == 1
    # a weak reference on an axis without a choice: it is not known whether it takes part
    (unset,) = issues_of(module, EMPTY, members)
    assert unset.kind is IssueKind.UNSET_AXIS and unset.axis is Repo


def needs_plugins(collected: set[Plugin]) -> Trace:
    raise ran(collected)


def test_a_retained_weak_reference_can_close_a_cycle() -> None:
    module = ModuleDef()
    module.many(Plugin).weak(Trace)
    module.make(Trace).using().func(needs_plugins)
    (cycle,) = issues_of(module, EMPTY, Trace)
    assert cycle.kind is IssueKind.DEPENDENCY_CYCLE
    assert set(cycle.cycle) == {key(Trace), key(set[Plugin])}
    # the weak reference is one of the bindings of the circle
    assert sorted(str(binding.kind) for binding in cycle.bindings) == ["element", "make"]
    (failure,) = Injector().verify(input_of(module, Trace)).failures
    assert failure.issue == cycle


# ---- rule 8: subcontexts ----


class Handler:
    def __init__(self, database: Database, request: Annotated[str, Id("request")]) -> None:
        self.parts = (database, request)


def test_a_subcontext_falls_back_to_the_enclosing_scope_except_for_local_dependencies() -> None:
    run = ModuleDef()
    run.make(Handler).using().type(Handler)
    module = ModuleDef()
    module.make_subcontext(Handler).with_submodule(run).local_dependency(str, "request")
    module.make(Database).using().type(Database)
    # the module binds the key of the local dependency as well: a run never looks there
    module.make(str).named("request").using().value("of the module")
    root = key(Subcontext[Handler])

    plan = planned(module, EMPTY, root)
    assert step_kinds(plan) == "make Database|make Subcontext[Handler]"
    step = plan.step(root)
    assert step is not None and step.subplan is not None
    assert step.dependencies == (key(Database),)
    assert step_kinds(step.subplan) == "import Database|local str@request|make Handler"
    assert step.subplan.steps[1].kind is StepKind.LOCAL
    assert sources(definition_of(step.subplan, Handler)) == {
        "database": Source.COMPONENT,
        "request": Source.COMPONENT,
    }

    # a binding inside the subcontext wins over the enclosing scope and over a local dependency
    run.make(Database).using().type(Database)
    run.make(str).named("request").using().value("of the run")
    inside = ModuleDef()
    inside.make_subcontext(Handler).with_submodule(run).local_dependency(str, "request")
    inside.make(Database).using().type(Database)
    (step,) = planned(inside, EMPTY, root).steps
    assert step.subplan is not None and step.dependencies == ()
    assert step_kinds(step.subplan) == "make Database|make str@request|make Handler"


def test_what_a_run_needs_and_nothing_provides_is_missing_in_the_enclosing_plan() -> None:
    run = ModuleDef()
    run.make(Handler).using().type(Handler)
    module = ModuleDef()
    module.make_subcontext(Handler).with_submodule(run)
    issues = issues_of(module, EMPTY, Subcontext[Handler])
    assert [(issue.kind, str(issue.key)) for issue in issues] == [
        (IssueKind.MISSING_BINDING, "Database"),
        (IssueKind.MISSING_BINDING, "str@request"),
    ]
    assert keys_string(issues[0].path) == "Subcontext[Handler] > Handler > Database"
    # the parent locator provides for runs too
    plan = planned(
        module, EMPTY, Subcontext[Handler], injector=Injector(Outside(Database, s("request")))
    )
    assert step_kinds(plan) == "import Database|import str@request|make Subcontext[Handler]"
    # what a run produces must be made by its module or come from outside
    empty = ModuleDef()
    empty.make_subcontext(Handler).with_submodule(ModuleDef())
    (missing,) = issues_of(empty, EMPTY, Subcontext[Handler])
    assert missing.key == key(Handler)


# ---- planning for a function ----


def application(
    audited: Audited,
    cache: Cache | None,
    log: logging.Logger,
    metrics: Metrics | None = None,
) -> str:
    raise ran(audited, cache, log, metrics)


def test_planning_for_a_function_adds_its_parameters_to_the_roots() -> None:
    module = audited_module()
    module.make(Cache).tagged(Repo.Prod).using().type(Cache)
    module.make(str).using().value("not needed")
    consumer = Functoid.of(application)
    nothing = PlannerInput([module], Roots.empty(), Activation(Repo.Prod))

    plan = plan_for(nothing, consumer, nothing_outside)
    assert step_kinds(plan) == "make Database|make Audited|make Cache"
    # an optional parameter is an optional root: absent, it is not a root of the plan
    assert plan.roots == (key(Audited), key(Cache))
    dummy = plan_for(nothing.with_activation(Activation(Repo.Dummy)), consumer, nothing_outside)
    assert step_kinds(dummy) == "make Database|make Audited" and dummy.roots == (key(Audited),)
    # the roots of the input stay, and a required parameter makes an optional root required
    with_roots = plan_for(nothing.with_roots(Roots.target(str)), consumer, nothing_outside)
    assert with_roots.roots == (key(str), key(Audited), key(Cache))
    everything = plan_for(nothing.with_roots(Roots.everything()), consumer, nothing_outside)
    assert set(everything.roots) == {key(Audited), key(Database), key(Cache), key(str)}

    # a logger that something provides is a root; one that nothing provides is not
    assert plan.step(LOGGER) is None
    provided = plan_for(nothing, consumer, Outside(logging.Logger).has)
    assert provided.imports() == (LOGGER,) and LOGGER in provided.roots

    # a required parameter without a binding fails planning, with the function's roots named
    def needs_metrics(metrics: Metrics) -> None:
        raise ran(metrics)

    with pytest.raises(PlanningError) as raised:
        plan_for(nothing, Functoid.of(needs_metrics), nothing_outside)
    assert raised.value.roots == (key(Metrics),)
    assert [issue.key for issue in raised.value.issues] == [key(Metrics)]


# ---- findings of the review ----


def base(number: int | None = None) -> str:
    raise ran(number)


def with_number(current: str, number: int) -> str:
    raise ran(current, number)


def test_a_missing_binding_names_the_bindings_that_require_it() -> None:
    # the definition can do without the number, the modification cannot
    module = ModuleDef()
    module.make(str).using().func(base)
    module.modify(str).by(with_number)
    (missing,) = issues_of(module, EMPTY, str)
    assert missing.kind is IssueKind.MISSING_BINDING and missing.key == key(int)
    assert [binding.kind for binding in missing.bindings] == [BindingKind.MODIFY]
    assert "needed by:\n        modify str := " in str(missing)
    (failure,) = Injector().verify(input_of(module, str)).failures
    assert failure.issue == missing


def optional_cycle(text: str | None = None) -> int:
    raise ran(text)


def required_cycle(number: int) -> str:
    raise ran(number)


def test_an_optional_edge_is_an_edge_of_a_cycle() -> None:
    module = ModuleDef()
    module.make(int).using().func(optional_cycle)
    module.make(str).using().func(required_cycle)
    (cycle,) = issues_of(module, EMPTY, str)
    assert cycle.kind is IssueKind.DEPENDENCY_CYCLE
    assert [binding.key for binding in cycle.bindings] == [key(str), key(int)]
