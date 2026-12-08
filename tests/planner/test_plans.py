"""Plans and planning failures: the tests of Gore's planner_test.go, through the public API."""

import dataclasses
import enum

import pytest

from izumi.distage import (
    Activation,
    Axis,
    DefinitionError,
    Functoid,
    Injector,
    IssueKind,
    ModuleDef,
    Plan,
    PlannerInput,
    PlanningError,
    Roots,
    StepKind,
)
from izumi.distage.bindings import BindingKind, ValueImpl
from izumi.distage.plan import Call
from izumi.distage.verify import Report
from tests.planner.support import (
    DSN,
    DummyRepo,
    Logger,
    Mode,
    Outside,
    PgRepo,
    Repo,
    Repository,
    Service,
    World,
    as_tuple,
    bind,
    here,
    issues_of,
    key,
    keys_string,
    needing,
    planned,
    ran,
    s,
    step_kinds,
    step_names,
    strings,
    tag_string,
)

EMPTY = Activation.empty()


def never_a_logger() -> Logger:
    raise ran()


def never_an_int(missing: float) -> int:
    raise ran(missing)


# ---- plans ----


# Go: TestPlanSelectsByActivationAndPrunes.
def test_a_plan_selects_by_activation_and_prunes() -> None:
    module = ModuleDef()
    module.make(Repository).tagged(Repo.Prod).using().type(PgRepo)
    module.make(Repository).tagged(Repo.Dummy).using().type(DummyRepo)
    module.make(DSN).using().value(DSN("dsn"))
    module.make(Logger).using().func(never_a_logger)
    module.make(Service).using().type(Service)
    # never reached: neither its missing dependency nor its conflict matter
    module.make(int).using().func(never_an_int)
    module.make(int).using().value(1)

    prod = planned(module, Activation(Repo.Prod), Service)
    assert step_kinds(prod) == "make DSN|make Repository|make Logger|make Service"
    repository = prod.step(key(Repository))
    assert repository is not None and repository.definition is not None
    assert tag_string(repository.definition.binding) == "repo:prod"
    assert repository.dependencies == (key(DSN),)
    assert prod.step(key(int)) is None, "an unreached key is in the plan"

    dummy = planned(module, Activation(Repo.Dummy), Service)
    assert dummy.step(key(DSN)) is None and len(dummy.steps) == 3, (
        f"the dependency of the other branch was not pruned:\n{dummy}"
    )
    assert str(prod.activation) == "repo:prod"
    assert prod.roots == (key(Service),)
    assert prod.imports() == ()
    assert prod.keys() == (key(DSN), key(Repository), key(Logger), key(Service))
    # no roots: nothing to do
    assert planned(module, EMPTY).steps == ()


# Go: TestActivationRuleExamples, transcribed from upstream AxisTest.
@pytest.mark.parametrize(
    ("bindings", "activation", "expected"),
    [
        # "choose between dependency implementations"
        ("two", Activation(Repo.Prod), "prod"),
        ("two", Activation(Repo.Dummy), "dummy"),
        ("two", EMPTY, "conflicting bindings"),
        # "remove the sole existing implementation if the opposite axis is the current choice"
        ("sole", Activation(Repo.Prod), "prod"),
        # the only candidate is taken while its axis is open
        ("sole", EMPTY, "prod"),
        ("sole", Activation(Repo.Dummy), "missing binding"),
        # "should choose more specific binding": the tagged binding is more specific
        ("default", Activation(Repo.Prod), "prod"),
        ("default", Activation(Repo.Dummy), "default"),
        # it is not known whether the tagged one applies
        ("default", EMPTY, "conflicting bindings"),
        # "#1221: choose set elements with expected axis", as plain bindings on two axes: the
        # superset of tags wins
        ("both", Activation(Repo.Prod, World.Mock), "prod+mock"),
        ("both", Activation(Repo.Prod, World.Real), "prod"),
        # the axis of the more specific one is open
        ("both", Activation(Repo.Prod), "conflicting bindings"),
        # neither includes the other
        ("cross", Activation(Repo.Prod, World.Mock), "conflicting bindings"),
        ("cross", Activation(Repo.Prod, World.Real), "prod"),
        ("cross", Activation(Repo.Dummy, World.Mock), "mock"),
        ("cross", Activation(Repo.Dummy, World.Real), "missing binding"),
        # an activation may choose on axes that the module does not use
        ("two", Activation(Repo.Prod, Mode.Test), "prod"),
    ],
)
def test_the_activation_rule_on_the_examples_of_upstream(
    bindings: str, activation: Activation, expected: str
) -> None:
    variants: dict[str, list[tuple[str, tuple[Axis, ...]]]] = {
        "two": [("prod", (Repo.Prod,)), ("dummy", (Repo.Dummy,))],
        "sole": [("prod", (Repo.Prod,))],
        "default": [("default", ()), ("prod", (Repo.Prod,))],
        "both": [
            ("prod", (Repo.Prod,)),
            ("prod+mock", (Repo.Prod, World.Mock)),
            ("dummy", (Repo.Dummy,)),
        ],
        "cross": [("prod", (Repo.Prod,)), ("mock", (World.Mock,))],
    }
    module = ModuleDef()
    for value, tags in variants[bindings]:
        module.make(str).named("k").tagged(*tags).using().value(value)
    try:
        plan = planned(module, activation, s("k"))
    except PlanningError as error:
        assert str(error.issues[0].kind) == expected
        return
    step = plan.step(s("k"))
    assert step is not None and step.definition is not None
    implementation = step.definition.binding.implementation
    assert isinstance(implementation, ValueImpl) and implementation.value == expected


# Go: TestStepsFollowDependenciesThenDeclarationOrder.
def test_steps_follow_dependencies_and_then_the_order_of_definition() -> None:
    # root needs e, d, c in that order; c needs b; only root needs a
    module = strings("a", "b", "c:b", "d", "e:d", "root:e,d,c,a")
    assert step_names(planned(module, EMPTY, s("root"))) == "a b c d e root"
    # a dependency defined later comes as late as it may
    late = strings("root:x,y", "y:z", "x", "z")
    assert step_names(planned(late, EMPTY, s("root"))) == "x z y root"
    # several roots, one plan; a root may depend on another
    assert step_names(planned(module, EMPTY, s("e"), s("c"), s("d"))) == "b c d e"


def modification(component: str) -> str:
    raise ran(component)


def consumer(collected: set[str], k: str) -> int:
    raise ran(collected, k)


# Go: TestSetsAndModificationsInPlans.
def test_sets_and_modifications_in_plans() -> None:
    module = ModuleDef()
    (
        module.many(str)
        .named("set")
        .add_functoid(needing("dep"))
        .add_value("b")
        .tagged(Repo.Prod)
        .add_value("c")
        .tagged(Repo.Dummy)
    )
    bind(module, "dep")
    bind(module, "k")
    module.modify(str).named("k").by(modification)
    with_extra = Functoid.of(modification).add_dependency(s("extra"))
    module.modify(str).named("k").tagged(Repo.Prod).by(with_extra)
    module.modify(str).named("k").tagged(Repo.Dummy).by(modification)
    bind(module, "extra")
    module.make(int).using().functoid(
        Functoid.of(consumer).annotate_arg("collected", "set").annotate_arg("k", "k")
    )
    module.many(str).named("empty")

    the_set = key(set[str], "set")
    empty = key(set[str], "empty")
    plan = planned(module, Activation(Repo.Prod), int, empty)
    collected = plan.step(the_set)
    assert collected is not None and collected.kind is StepKind.SET
    assert len(collected.elements) == 2
    assert tag_string(collected.elements[1].binding) == "repo:prod"
    assert collected.dependencies == (s("dep"),)
    modified = plan.step(s("k"))
    assert modified is not None and modified.kind is StepKind.MAKE
    assert len(modified.modifications) == 2
    assert tag_string(modified.modifications[1].binding) == "repo:prod"
    # the component a modification receives is not a dependency of its step
    assert modified.dependencies == (s("extra"),)
    nothing = plan.step(empty)
    assert nothing is not None and nothing.kind is StepKind.SET and nothing.elements == ()

    # an element or a modification on an axis without a choice: it is not known whether it
    # takes part
    issues = issues_of(module, EMPTY, int)
    assert len(issues) == 4
    for issue in issues:
        assert issue.kind is IssueKind.UNSET_AXIS and issue.axis is Repo
        assert len(issue.bindings) == 1 and len(issue.bindings[0].tags) == 1
    # but only where the roots reach
    planned(module, EMPTY, s("dep"))


# Go: TestImports.
def test_what_the_parent_has_is_imported() -> None:
    module = strings("root:outside,inside", "inside:outside")
    issues = issues_of(module, EMPTY, s("root"))
    assert [(issue.kind, issue.key) for issue in issues] == [
        (IssueKind.MISSING_BINDING, s("outside"))
    ]
    injector = Injector(Outside(s("outside")))
    plan = planned(module, EMPTY, s("root"), injector=injector)
    assert step_names(plan) == "outside inside root"
    assert plan.imports() == (s("outside"),)
    assert plan.steps[0].kind is StepKind.IMPORT and plan.steps[0].definition is None
    # a binding of the module takes precedence over what the parent has
    local = ModuleDef()
    local.include(module)
    bind(local, "outside")
    assert planned(local, EMPTY, s("root"), injector=injector).imports() == ()
    # Injector.inherit is the injector with that parent
    inherited = Injector.inherit(Outside(s("outside")))
    assert planned(module, EMPTY, s("root"), injector=inherited).imports() == (s("outside"),)


# ---- failures ----


def needs_missing(missing: str) -> str:
    raise ran(missing)


# Go: TestPlanningErrors.
def test_planning_reports_every_defect_with_its_path_and_bindings() -> None:
    module = ModuleDef()
    bind(module, "root", "a", "b", "c", "d")
    module.make(str).named("a").tagged(Repo.Prod).using().value("1")
    module.make(str).named("a").tagged(Repo.Dummy).using().value("2")
    at_needs = here(1)
    module.make(str).named("b").using().functoid(
        Functoid.of(needs_missing).annotate_arg("missing", "missing")
    )
    module.modify(str).named("c").by(modification)
    bind(module, "d", "e")
    bind(module, "e", "f")
    bind(module, "f", "d")

    activation = Activation(World.Mock)
    with pytest.raises(PlanningError) as raised:
        planned(module, activation, s("root"))
    error = raised.value
    assert error.activation == activation and error.roots == (s("root"),)
    assert len(error.issues) == 4
    by_kind = {issue.kind: issue for issue in error.issues}

    conflict = by_kind[IssueKind.CONFLICTING_BINDINGS]
    assert conflict.key == s("a") and keys_string(conflict.path) == "str@root > str@a"
    assert len(conflict.bindings) == 2
    missing = by_kind[IssueKind.MISSING_BINDING]
    assert missing.key == s("missing")
    assert keys_string(missing.path) == "str@root > str@b > str@missing"
    assert [binding.origin.line for binding in missing.bindings] == [at_needs]
    orphan = by_kind[IssueKind.MODIFICATION_WITHOUT_BINDING]
    assert orphan.key == s("c")
    assert [binding.kind for binding in orphan.bindings] == [BindingKind.MODIFY]
    cycle = by_kind[IssueKind.DEPENDENCY_CYCLE]
    assert keys_string(cycle.cycle) == "str@d > str@e > str@f"
    assert len(cycle.bindings) == 3 and keys_string(cycle.path) == "str@root > str@d"

    text = str(error)
    for fragment in (
        "planning failed under the activation world:mock: 4 issues",
        "conflicting bindings: str@a\n    path: str@root -> str@a\n    candidates:\n"
        "        make str@a {repo:prod} := value (",
        "missing binding: str@missing\n    path: str@root -> str@b -> str@missing\n"
        "    needed by:\n        make str@b := ",
        "modification without a binding: str@c",
        "dependency cycle: str@d\n    path: str@root -> str@d\n"
        "    cycle: str@d -> str@e -> str@f -> str@d\n    bindings:",
    ):
        assert fragment in text, f"the message lacks {fragment!r}:\n{text}"

    # a component that depends on itself is a cycle of one
    (itself,) = issues_of(strings("s:s"), EMPTY, s("s"))
    assert itself.kind is IssueKind.DEPENDENCY_CYCLE and itself.cycle == (s("s"),)

    # a cycle that the activation does not select is no cycle
    gated = ModuleDef()
    gated.make(str).named("x").tagged(Repo.Prod).using().functoid(needing("y"))
    gated.make(str).named("x").tagged(Repo.Dummy).using().value("x")
    gated.make(str).named("y").using().functoid(needing("x"))
    planned(gated, Activation(Repo.Dummy), s("y"))
    (circle,) = issues_of(gated, Activation(Repo.Prod), s("y"))
    assert circle.kind is IssueKind.DEPENDENCY_CYCLE


class Clashing:
    """A namespace for an axis that has the name of `Repo` and is another axis."""

    class Repo(Axis):
        Prod = enum.auto()
        Staging = enum.auto()


# Go: TestPlanRefusesFaultyInput. Mistakes in definitions and in activations are refused where
# they are made; what only planning can see is that two axes have one name.
def test_planning_refuses_two_axes_with_one_name() -> None:
    module = ModuleDef()
    module.make(str).named("k").tagged(Repo.Prod).using().value("v")
    with pytest.raises(DefinitionError, match='two axes are called "repo"') as raised:
        planned(module, Activation(Clashing.Repo.Staging), s("k"))
    assert "support.StandardAxis.Repo" not in str(raised.value)
    assert "izumi.distage.axis.StandardAxis.Repo" in str(raised.value)
    assert "test_plans.Clashing.Repo" in str(raised.value)

    # also when the second axis is used only inside the module of a subcontext
    inner = ModuleDef()
    inner.make(int).tagged(Clashing.Repo.Prod).using().value(1)
    module.make_subcontext(int).with_submodule(inner)
    with pytest.raises(DefinitionError, match='two axes are called "repo"'):
        planned(module, EMPTY, s("k"))
    # and whether or not the roots reach the bindings concerned
    with pytest.raises(DefinitionError, match='two axes are called "repo"'):
        planned(module, Activation(Repo.Prod))


# ---- determinism and values ----


# Go: TestPlansAreDeterministicAndDoNotShareState.
def test_plans_are_deterministic_and_are_values() -> None:
    module = strings("root:a,b", "a:c", "b:c", "c")
    module.many(str).named("s").add_value("x")
    module.modify(str).named("a").by(modification)
    frozen = module.freeze()
    before = str(frozen)
    roots = (s("root"), key(set[str], "s"))
    first = planned(frozen, EMPTY, *roots)
    text = str(first)
    for _ in range(20):
        again = planned(frozen, EMPTY, *roots)
        assert str(again) == text and again.to_dot() == first.to_dot()
        assert again is not first and again == first

    # a plan cannot be changed, and neither can what it holds
    step = first.steps[0]
    with pytest.raises(dataclasses.FrozenInstanceError):
        first.steps = ()  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        step.dependencies = ()  # type: ignore[misc]
    assert isinstance(first.steps, tuple) and isinstance(first.roots, tuple)
    for step in first.steps:
        assert isinstance(step.dependencies, tuple) and isinstance(step.modifications, tuple)
        assert isinstance(step.elements, tuple)
        for call in step.calls():
            assert isinstance(call.arguments, tuple)
            with pytest.raises(dataclasses.FrozenInstanceError):
                call.arguments = ()  # type: ignore[misc]
    assert str(first) == text and str(frozen) == before


# Go: TestRootsAreASet.
def test_roots_are_a_set() -> None:
    module = strings("a:b", "b", "c")
    plan = planned(module, EMPTY, s("c"), s("a"), s("c"), s("a"), s("b"))
    assert plan.roots == (s("c"), s("a"), s("b"))
    assert str(plan).startswith("plan for str@c, str@a, str@b under")
    assert len(plan.steps) == 3
    # and in what a failure reports
    with pytest.raises(PlanningError) as raised:
        planned(module, EMPTY, s("x"), s("x"))
    assert raised.value.roots == (s("x"),) and len(raised.value.issues) == 1


def test_planning_and_verification_run_no_provider() -> None:
    called: list[object] = []

    def make(dep: int) -> str:
        called.append(dep)
        return ""

    def number() -> int:
        called.append("number")
        return 1

    def modify(component: str) -> str:
        called.append(component)
        return component

    module = ModuleDef()
    module.make(str).using().func(make)
    module.make(int).using().func(number)
    module.modify(str).by(modify)
    module.many(float).add_func(lambda: float(len(called)))
    plan = Injector().plan(PlannerInput([module], Roots.everything()))
    assert len(plan.steps) == 3 and called == []
    assert Injector().verify(PlannerInput([module])).ok and called == []


def test_plans_and_reports_take_snapshots_of_what_they_are_given() -> None:
    module = strings("a:b", "b")
    plan = planned(module, EMPTY, s("a"))
    step = plan.steps[1]
    assert step.definition is not None
    arguments = list(step.definition.arguments)
    call = Call(step.definition.binding, as_tuple(arguments))
    dependencies = list(step.dependencies)
    copied = dataclasses.replace(step, definition=call, dependencies=as_tuple(dependencies))
    steps = [plan.steps[0], copied]
    roots = list(plan.roots)
    rebuilt = Plan(as_tuple(roots), plan.activation, as_tuple(steps))
    unused = [step.definition.binding]
    report = Report((), as_tuple(unused), False, 0, False)
    for changed in (arguments, dependencies, steps, roots, unused):
        changed.clear()
    assert rebuilt == plan and str(rebuilt) == str(plan)
    assert len(call.arguments) == 1 and copied.dependencies == (s("b"),)
    assert report.unused == (step.definition.binding,) and not report.ok
    # a plan whose steps are not in the order of their dependencies is refused
    with pytest.raises(AssertionError, match="does not come after"):
        Plan(plan.roots, plan.activation, (plan.steps[1], plan.steps[0]))
    with pytest.raises(AssertionError, match="one step per key"):
        Plan(plan.roots, plan.activation, (plan.steps[0], plan.steps[0]))
