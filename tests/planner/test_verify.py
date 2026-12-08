"""Verification: the tests of Gore's verify_test.go, through the public API."""

import pickle
import random

import pytest

from izumi.distage import (
    Activation,
    Axis,
    Binding,
    DefinitionError,
    DIKey,
    Injector,
    IssueKind,
    ModuleDef,
    PlannerInput,
    PlanningError,
    Roots,
    VerificationError,
)
from izumi.distage.bindings import FunctoidImpl, RefImpl
from izumi.distage.plan import Source
from izumi.distage.verify import Failure, Report
from tests.conformance.model import GenOptions, generate
from tests.planner.support import (
    Calls,
    Logger,
    Outside,
    Repo,
    Repository,
    Scene,
    World,
    as_type,
    bind,
    build_model,
    input_of,
    key,
    keys_string,
    needing,
    ran,
    s,
    strings,
    tag_string,
)
from tests.planner.test_plans import Clashing

# ---- an application with three axes ----


class DBConfig:
    pass


class DB:
    def __init__(self, config: DBConfig) -> None:
        self.config = config


class Orders:
    def __init__(self, repo: Repository, log: Logger) -> None:
        self.repo = repo
        self.log = log


def prod_repository(db: DB) -> Repository:
    raise ran(db)


def dummy_repository() -> Repository:
    raise ran()


def make_db(config: DBConfig) -> DB:
    raise ran(config)


def make_config() -> DBConfig:
    raise ran()


def make_orders(repo: Repository, log: Logger) -> Orders:
    raise ran(repo, log)


def make_logger() -> Logger:
    raise ran()


def verified_app() -> ModuleDef:
    module = ModuleDef()
    module.make(Repository).tagged(Repo.Prod).using().func(prod_repository)
    module.make(Repository).tagged(Repo.Dummy).using().func(dummy_repository)
    module.make(DB).using().func(make_db)
    # the configuration of the database exists only where the scene is managed
    module.make(DBConfig).tagged(Scene.Managed).using().func(make_config)
    module.make(Orders).using().func(make_orders)
    module.make(Logger).tagged(World.Real).using().func(make_logger)
    module.make(Logger).tagged(World.Mock).using().func(make_logger)
    return module


# Go: TestVerifyFindsAnActivationDependentFailure.
def test_verification_finds_a_failure_that_depends_on_the_activation() -> None:
    app = verified_app()
    injector = Injector()
    report = injector.verify(input_of(app, Orders))
    assert not report.ok and not report.incomplete and report.unused == ()
    (failure,) = report.failures
    assert isinstance(failure, Failure)
    assert failure.issue.kind is IssueKind.MISSING_BINDING and failure.issue.key == key(DBConfig)
    assert str(failure.under) == "repo:prod, scene:provided"
    assert keys_string(failure.issue.path) == "Orders > Repository > DB > DBConfig"
    # the counterexample is complete, and planning under it fails in the way the report says
    assert len(failure.counterexample.choices) == 3
    assert "repo:prod, scene:provided" in str(failure.counterexample)
    with pytest.raises(PlanningError) as raised:
        injector.plan(input_of(app, Orders, activation=failure.counterexample))
    assert [(issue.kind, issue.key) for issue in raised.value.issues] == [
        (IssueKind.MISSING_BINDING, key(DBConfig))
    ]
    assert raised.value.issues[0] == failure.issue

    text = str(report)
    for fragment in (
        "verification failed: 1 failure, 0 unused bindings",
        "missing binding: DBConfig\n    path: Orders -> Repository -> DB -> DBConfig\n"
        "    needed by:\n        make DB := tests.planner.test_verify.make_db(DBConfig) (",
        "\n    under: repo:prod, scene:provided\n"
        "    counterexample: repo:prod, scene:provided, world:real",
    ):
        assert fragment in text, f"the report lacks {fragment!r}:\n{text}"
    with pytest.raises(VerificationError) as failed:
        report.raise_if_failed()
    assert failed.value.report is report and str(failed.value) == text

    # the combination is not one the application runs under: forbid it
    passed = injector.verify(input_of(app, Orders), exclude=[(Repo.Prod, Scene.Provided)])
    assert passed.ok
    passed.raise_if_failed()
    assert str(passed).startswith("verification passed: every permitted activation gives a plan (")
    # or the surroundings provide the configuration
    assert injector.verify(input_of(app, Orders), provided=[DBConfig]).ok
    assert injector.verify(input_of(app, Orders), provided=[key(DBConfig)]).ok
    # a root that does not need the database is fine as it is
    assert injector.verify(input_of(app, Logger)).ok
    # forbidding one choice of an axis alone
    assert injector.verify(input_of(app, Orders), exclude=[(Repo.Prod,)]).ok


# Go: TestVerifyWithAParentLocator.
def test_verification_takes_what_the_parent_locator_has() -> None:
    app = verified_app()
    assert Injector(Outside(DBConfig)).verify(input_of(app, Orders)).ok
    # a binding of the module takes precedence over what the parent has: the database of the
    # module still needs its configuration
    assert not Injector(Outside(DB)).verify(input_of(app, Orders)).ok


# Go: TestVerifyFindsHolesAcrossTwoAxes. Two bindings that cover each axis but not their product;
# the verifier of upstream distage 1.2.25 passes this module.
def test_verification_finds_holes_across_two_axes() -> None:
    module = ModuleDef()
    module.make(int).tagged(Repo.Prod, World.Mock).using().value(1)
    module.make(int).tagged(Repo.Dummy, World.Real).using().value(2)
    report = Injector().verify(input_of(module, int))
    # one defect, in both uncovered corners; the first is the counterexample
    (failure,) = report.failures
    assert failure.issue.kind is IssueKind.MISSING_BINDING and failure.regions == 2
    assert str(failure.under) == "repo:prod, world:real"
    assert (
        "\n    under: repo:prod, world:real (and under 1 more)\n"
        "    counterexample: repo:prod, world:real"
    ) in str(report)
    # with one corner forbidden the other is the counterexample
    report = Injector().verify(input_of(module, int), exclude=[(Repo.Prod, World.Real)])
    (failure,) = report.failures
    assert failure.regions == 1 and str(failure.counterexample) == "repo:dummy, world:mock"


def a_string(number: int) -> str:
    raise ran(number)


# Go: TestVerifyUnusedBindings.
def test_verification_lists_bindings_that_are_never_selected() -> None:
    injector = Injector()
    fallback = ModuleDef()
    fallback.make(int).using().value(0)
    fork = ModuleDef()
    fork.make(int).tagged(Repo.Prod).using().value(1)
    fork.make(int).tagged(Repo.Dummy).using().value(2)
    prod_only = ModuleDef()
    prod_only.make(int).tagged(Repo.Prod).using().value(1)

    # both choices of the axis have a binding of their own: the default is never selected
    report = injector.verify(input_of(fallback.freeze() + fork, int))
    assert not report.ok and report.failures == ()
    (unused,) = report.unused
    assert isinstance(unused, Binding) and unused.tags == frozenset()
    assert (
        "verification failed: 0 failures, 1 unused binding\n\n"
        "never selected under any permitted activation:\n    make int := value ("
    ) in str(report)
    with pytest.raises(VerificationError):
        report.raise_if_failed()
    allowed = injector.verify(input_of(fallback.freeze() + fork, int), allow_unused=True)
    assert allowed.ok and len(allowed.unused) == 1
    assert "verification passed" in str(allowed) and "never selected" in str(allowed)
    allowed.raise_if_failed()

    # The choices of an axis are those of its declaration. Beside a binding for prod alone the
    # default is what dummy gets; upstream, which infers the choices from the tags, calls it
    # shadowed.
    assert injector.verify(input_of(fallback.freeze() + prod_only, int)).ok
    # with dummy forbidden the default is unused again
    report = injector.verify(input_of(fallback.freeze() + prod_only, int), exclude=[(Repo.Dummy,)])
    assert not report.ok and len(report.unused) == 1
    # a binding whose condition is forbidden is not reported: it could not apply anyway
    report = injector.verify(input_of(fork, int), exclude=[(Repo.Prod,)])
    assert report.ok and report.unused == ()

    # a binding whose condition never holds where its key is needed is reported
    gated = ModuleDef()
    gated.make(str).tagged(Repo.Prod).using().func(a_string)
    gated.make(str).tagged(Repo.Dummy).using().value("d")
    gated.include(fork)
    gated.make(int).tagged(Repo.Dummy, World.Mock).using().value(3)
    report = injector.verify(input_of(gated, str))
    assert not report.ok
    assert [tag_string(binding) for binding in report.unused] == [
        "repo:dummy",
        "repo:dummy, world:mock",
    ]

    # a binding that a failure names is not listed a second time
    twice = ModuleDef()
    twice.make(int).using().value(1)
    twice.make(int).using().value(2)
    conflict = injector.verify(input_of(twice, int))
    (failure,) = conflict.failures
    assert failure.issue.kind is IssueKind.CONFLICTING_BINDINGS
    assert len(failure.issue.bindings) == 2 and conflict.unused == ()

    # what the roots cannot need is not looked at
    unrelated = ModuleDef()
    unrelated.include(fork)
    unrelated.make(str).using().value("a")
    unrelated.make(str).using().value("b")
    assert injector.verify(input_of(unrelated, int)).ok


# Go: TestVerifyCycles.
def test_verification_finds_the_cycles_that_an_activation_selects() -> None:
    # x needs y under prod only, y always needs x
    real = ModuleDef()
    real.make(str).named("x").tagged(Repo.Prod).using().functoid(needing("y"))
    real.make(str).named("x").tagged(Repo.Dummy).using().functoid(needing())
    bind(real, "y", "x")
    report = Injector().verify(input_of(real, s("y")))
    (failure,) = report.failures
    assert failure.issue.kind is IssueKind.DEPENDENCY_CYCLE
    assert len(failure.issue.cycle) == 2 and len(failure.issue.bindings) == 2
    assert str(failure.under) == "repo:prod" and str(failure.counterexample) == "repo:prod"
    assert "dependency cycle: str@y\n    cycle: str@y -> str@x -> str@y\n" in str(report)
    assert Injector().verify(input_of(real, s("y")), exclude=[(Repo.Prod,)]).ok

    # x needs y under prod, y needs x under dummy: the edges exist, but never together
    never_together = ModuleDef()
    never_together.make(str).named("x").tagged(Repo.Prod).using().functoid(needing("y"))
    never_together.make(str).named("x").tagged(Repo.Dummy).using().functoid(needing())
    never_together.make(str).named("y").tagged(Repo.Dummy).using().functoid(needing("x"))
    never_together.make(str).named("y").tagged(Repo.Prod).using().functoid(needing())
    assert Injector().verify(input_of(never_together, s("x"), s("y"))).ok
    # with x as the only root, y is needed under prod only: its binding for dummy never applies
    report = Injector().verify(input_of(never_together, s("x")))
    assert report.failures == ()
    assert [tag_string(binding) for binding in report.unused] == ["repo:dummy"]


# Go: TestVerifyRefusesFaultyInput. Mistakes in definitions are refused where they are made.
def test_verification_refuses_faulty_input() -> None:
    good = ModuleDef()
    good.make(int).tagged(Repo.Prod).using().value(1)
    good.make(int).tagged(Repo.Dummy).using().value(2)
    injector = Injector()
    target = input_of(good, int)
    not_a_choice: list[tuple[Axis, ...]] = [("x",)]  # type: ignore[list-item]
    for fragment, exclude in (
        ("exclusion 0 has no choices", [()]),
        ("exclusion 0: 'x' is not a choice", not_a_choice),
        ('exclusion 0: two choices of the axis "repo"', [(Repo.Prod, Repo.Dummy)]),
        ('two axes are called "repo"', [(Clashing.Repo.Staging,)]),
        (
            'exclusion 1: two choices of the axis "world"',
            [(World.Mock,), (World.Mock, World.Real)],
        ),
    ):
        with pytest.raises(DefinitionError) as raised:
            injector.verify(target, exclude=exclude)
        assert fragment in str(raised.value), fragment
    # every problem of the exclusions is in one error
    with pytest.raises(DefinitionError) as raised:
        injector.verify(target, exclude=[(), (Repo.Prod, Repo.Dummy)])
    assert len(raised.value.problems) == 2

    for roots in (Roots.empty(), Roots.target()):
        with pytest.raises(DefinitionError, match="verification needs at least one root"):
            injector.verify(PlannerInput([good], roots))
    for budget in (0, -1):
        with pytest.raises(ValueError, match="budget of verification must be positive"):
            injector.verify(target, budget=budget)
    with pytest.raises(DefinitionError):
        injector.verify(target, provided=[as_type(int | None)])

    # the same choice twice in an exclusion is one choice
    assert injector.verify(target, exclude=[(Repo.Prod, Repo.Prod)]).ok
    # None is the default budget
    assert injector.verify(target, budget=None).ok


# Go: TestVerifyBudget.
def test_an_exhausted_budget_gives_an_incomplete_report() -> None:
    app = verified_app()
    exclude = [(Repo.Prod, Scene.Provided)]
    report = Injector().verify(input_of(app, Orders), exclude=exclude, budget=2)
    assert not report.ok and report.incomplete and report.examined == 2 and report.unused == ()
    assert str(report).startswith(
        "verification is incomplete: the budget was exhausted after 2 pairs"
    )
    with pytest.raises(VerificationError):
        report.raise_if_failed()
    enough = Injector().verify(input_of(app, Orders), exclude=exclude, budget=1000)
    assert enough.ok and enough.examined < 1000


# ---- what the Python API adds ----


def test_the_activation_of_the_input_restricts_the_activations() -> None:
    app = verified_app()
    injector = Injector()
    # under dummy the database is not needed
    assert injector.verify(input_of(app, Orders, activation=Activation(Repo.Dummy))).ok
    assert injector.verify(input_of(app, Orders, activation=Activation(Scene.Managed))).ok
    report = injector.verify(input_of(app, Orders, activation=Activation(Repo.Prod)))
    (failure,) = report.failures
    assert str(failure.under) == "repo:prod, scene:provided"
    assert str(failure.counterexample) == "repo:prod, scene:provided, world:real"
    # an axis that only the activation mentions is an axis of the verification
    module = ModuleDef()
    module.make(int).using().value(1)
    report = injector.verify(input_of(module, int, activation=Activation(Repo.Prod)))
    assert report.ok
    # a binding that the restriction rules out is not unused: it could not apply anyway
    fork = ModuleDef()
    fork.make(int).tagged(Repo.Prod).using().value(1)
    fork.make(int).tagged(Repo.Dummy).using().value(2)
    restricted = injector.verify(input_of(fork, int, activation=Activation(Repo.Prod)))
    assert restricted.ok and restricted.unused == ()


def test_everything_verifies_every_key_as_far_as_it_has_a_binding() -> None:
    injector = Injector()
    module = ModuleDef()
    # under dummy the key has no binding: with everything as the roots that is not a failure
    module.make(int).tagged(Repo.Prod).using().value(1)
    module.make(str).using().value("s")
    assert injector.verify(PlannerInput([module])).ok
    assert injector.verify(PlannerInput([module], Roots.everything())).ok
    assert not injector.verify(input_of(module, int)).ok
    # a key that something requires is still missing, and a conflict is still a failure
    needing_it = ModuleDef()
    needing_it.make(int).tagged(Repo.Prod).using().value(1)
    needing_it.make(str).using().func(a_string)
    report = injector.verify(PlannerInput([needing_it]))
    (failure,) = report.failures
    assert failure.issue.kind is IssueKind.MISSING_BINDING and failure.issue.key == key(int)
    assert keys_string(failure.issue.path) == "str > int"
    conflicting = ModuleDef()
    conflicting.make(int).using().value(1)
    conflicting.make(int).using().value(2)
    (failure,) = injector.verify(PlannerInput([conflicting])).failures
    assert failure.issue.kind is IssueKind.CONFLICTING_BINDINGS
    # a module without keys has nothing to verify
    assert injector.verify(PlannerInput([ModuleDef()])).ok


def test_a_verification_error_survives_pickling_with_its_report() -> None:
    module = ModuleDef()
    module.make(int).using().value(0)
    module.make(int).tagged(Repo.Prod).using().value(1)
    module.make(int).tagged(Repo.Dummy).using().value(2)
    module.make(str).tagged(World.Mock).using().value("s")
    report = Injector().verify(input_of(module, int, str))
    assert len(report.failures) == 1 and len(report.unused) == 1
    with pytest.raises(VerificationError) as raised:
        report.raise_if_failed()
    copy = pickle.loads(pickle.dumps(raised.value))
    assert type(copy) is VerificationError and str(copy) == str(raised.value)
    assert isinstance(copy.report, Report) and str(copy.report) == str(report)
    assert copy.report.failures[0].under == report.failures[0].under
    assert (copy.report.examined, copy.report.incomplete) == (report.examined, False)


# ---- the gate at the level of the public API ----

MODELS = 1500


def permitted(
    activation: Activation, within: Activation, exclusions: list[tuple[Axis, ...]]
) -> bool:
    """Whether a complete activation agrees with `within` and has no excluded combination."""
    return within.choices <= activation.choices and not any(
        activation.choices.issuperset(conjunction) for conjunction in exclusions
    )


def needed_by(binding: Binding) -> set[DIKey[object]]:
    """The keys that a binding of these modules asks for."""
    implementation = binding.implementation
    if isinstance(implementation, FunctoidImpl):
        return set(implementation.functoid.dependencies())
    assert isinstance(implementation, RefImpl), binding
    return {implementation.target}


def is_a_circle(failure: Failure) -> bool:
    """
    Whether the cycle of a failure is a circle of the bindings it names: every key of it has a
    binding among them that the counterexample does not contradict and that asks for the next key.
    """
    issue = failure.issue
    circle = issue.cycle
    return issue.key == circle[0] == issue.path[-1] and all(
        any(
            binding.key == source
            and binding.tags <= failure.counterexample.choices
            and circle[(at + 1) % len(circle)] in needed_by(binding)
            for binding in issue.bindings
        )
        for at, source in enumerate(circle)
    )


# Go: TestVerifyAgainstPlanning.
def test_verification_agrees_with_planning_under_every_permitted_activation() -> None:
    """
    Random modules are verified, and the report is compared with planning under every complete
    activation that the exclusions and the activation of the input permit: the report has
    failures exactly if some plan fails, every counterexample is permitted and fails planning in
    the way its failure says, and no binding reported as unused is in any plan. Neither
    verification nor planning runs a provider.
    """
    rng = random.Random(77)
    injector = Injector()
    calls = Calls()
    failing = with_exclusions = counterexamples = unused = optional_roots = restricted = 0
    absent = weak = cycles = elsewhere = 0
    for at in range(MODELS):
        model = generate(
            rng, f"m{at}", GenOptions(sets=True, mutators=True, max_keys=7, max_axes=3)
        )
        built = build_model(model, calls, vary=rng)
        roots = built.roots(model)
        if at % 3 == 2:
            roots = Roots.everything()
            optional_roots += 1
        exclusions: list[tuple[Axis, ...]] = []
        if at % 2 == 1:
            for _ in range(rng.randrange(3)):
                conjunction = tuple(
                    built.axes[axis][rng.choice(model.axes[axis])]
                    for axis in model.axis_names()
                    if rng.random() < 0.5
                )
                if conjunction:
                    exclusions.append(conjunction)
        if exclusions:
            with_exclusions += 1
        within = Activation.empty()
        if at % 5 == 4 and model.axes:
            axis = rng.choice(model.axis_names())
            within = Activation(built.axes[axis][rng.choice(model.axes[axis])])
            restricted += 1
        given = PlannerInput([built.module], roots, within)
        report = injector.verify(given, exclude=exclusions)
        assert not report.incomplete, f"model {at}: {report}"

        some_plan_fails = False
        in_plans: set[Binding] = set()
        for choices in model.activations(False):
            activation = built.activation(choices)
            if not permitted(activation, within, exclusions):
                continue
            try:
                plan = injector.plan(given.with_activation(activation))
            except PlanningError:
                some_plan_fails = True
                continue
            for step in plan.steps:
                for call in step.calls():
                    in_plans.add(call.binding)
                    absent += any(argument.source is Source.ABSENT for argument in call.arguments)
                    weak += built.ids[call.binding].startswith("weak")
        assert bool(report.failures) == some_plan_fails, f"model {at}:\n{report}"
        failing += some_plan_fails
        for failure in report.failures:
            counterexamples += 1
            cycles += failure.issue.kind is IssueKind.DEPENDENCY_CYCLE
            assert len(failure.counterexample.choices) == len(model.axes)
            assert permitted(failure.counterexample, within, exclusions), (
                f"model {at}: {failure.counterexample}"
            )
            with pytest.raises(PlanningError) as raised:
                injector.plan(given.with_activation(failure.counterexample))
            if failure.issue not in raised.value.issues:
                # planning reports one circle per edge that leads back, not every circle: the
                # failure is then a circle of its own, of bindings that the counterexample permits
                elsewhere += 1
                planned_kinds = {issue.kind for issue in raised.value.issues}
                assert failure.issue.kind is IssueKind.DEPENDENCY_CYCLE, (
                    f"model {at}: under {failure.counterexample} planning reports\n"
                    f"{raised.value}\nand not\n{failure}"
                )
                assert IssueKind.DEPENDENCY_CYCLE in planned_kinds
                assert is_a_circle(failure), f"model {at}:\n{failure}"
        for binding in report.unused:
            unused += 1
            assert binding not in in_plans, (
                f"model {at}: {binding} is reported as unused and is part of a plan"
            )
    assert calls.count == 0, f"verification or planning ran {calls.count} providers"
    # the test has not lost its subject
    assert failing >= MODELS // 4 and counterexamples >= MODELS // 4 and unused >= MODELS // 10
    assert with_exclusions >= MODELS // 5 and optional_roots == MODELS // 3
    assert restricted >= MODELS // 6
    # optional parameters without a component, weak references that are members, and cycles,
    # which in these modules only weak references close
    assert absent >= 50 and weak >= 100 and cycles >= 50
    # cycles that planning under the counterexample closes at other keys only
    assert elsewhere >= 5


# ---- findings of the review ----


def loop_int(n: int) -> int:
    raise ran(n)


def loop_str(text: str) -> str:
    raise ran(text)


def test_every_cycle_is_reported_as_itself() -> None:
    # a cycle of str under every activation, and a cycle of int under prod only
    module = ModuleDef()
    module.make(int).using().value(0)
    module.make(int).tagged(Repo.Prod).using().func(loop_int)
    module.make(str).using().func(loop_str)
    report = Injector().verify(PlannerInput.target([module], int, str))
    by_key = {failure.issue.key: failure for failure in report.failures}
    assert set(by_key) == {key(int), key(str)} and len(report.failures) == 2
    numbers, texts = by_key[key(int)], by_key[key(str)]
    assert numbers.issue.cycle == (key(int),) and texts.issue.cycle == (key(str),)
    assert str(numbers.under) == "repo:prod" and str(texts.under) == "(empty)"
    assert [tag_string(binding) for binding in numbers.issue.bindings] == ["repo:prod"]
    assert [binding.key for binding in texts.issue.bindings] == [key(str)]
    # under dummy only the cycle of str is left
    (only,) = (
        Injector().verify(PlannerInput.target([module], int, str), exclude=[(Repo.Prod,)]).failures
    )
    assert only.issue.key == key(str)


def test_a_cycle_that_planning_closes_elsewhere_is_reported_as_the_verifier_found_it() -> None:
    # a -> b -> c -> a and b -> a: planning from a closes two circles, [a b c] and [a b]; from c
    # it closes [c a b] and [a b]. Whatever the verifier finds, a failure names a circle of its
    # own, with a binding for each of its edges.
    module = strings("a:b", "b:c,a", "c:a")
    for root in ("a", "b", "c"):
        report = Injector().verify(input_of(module, s(root)))
        assert report.failures
        circles = set()
        for failure in report.failures:
            issue = failure.issue
            assert issue.kind is IssueKind.DEPENDENCY_CYCLE and issue.key == issue.cycle[0]
            assert issue.path[0] == s(root) and issue.path[-1] == issue.key
            assert [binding.key for binding in issue.bindings] == list(issue.cycle)
            circles.add(frozenset(issue.cycle))
        assert len(circles) == len(report.failures)
        assert circles <= {frozenset({s("a"), s("b"), s("c")}), frozenset({s("a"), s("b")})}


def test_a_binding_that_a_failure_names_is_not_unused_in_another_subcontext() -> None:
    shared = ModuleDef()
    shared.make(int).using().value(0)
    conflicting = ModuleDef()
    conflicting.include(shared)
    conflicting.make(int).using().value(1)
    shadowing = ModuleDef()
    shadowing.include(shared)
    shadowing.make(int).tagged(Repo.Prod).using().value(2)
    shadowing.make(int).tagged(Repo.Dummy).using().value(3)
    module = ModuleDef()
    module.make_subcontext(int).named("conflicting").with_submodule(conflicting)
    module.make_subcontext(int).named("shadowing").with_submodule(shadowing)
    report = Injector().verify(PlannerInput([module]))
    (failure,) = report.failures
    assert failure.issue.kind is IssueKind.CONFLICTING_BINDINGS
    assert report.unused == ()
    # without the conflict the default is unused where it is shadowed, and nowhere selected
    alone = ModuleDef()
    alone.make_subcontext(int).named("shadowing").with_submodule(shadowing)
    assert [tag_string(binding) for binding in Injector().verify(PlannerInput([alone])).unused] == [
        ""
    ]
