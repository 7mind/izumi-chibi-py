"""
Subcontexts in plans and in verification: the tests of Gore's subcontext_test.go that concern
planning, through the public API.
"""

from typing import Annotated

from izumi.distage import (
    Activation,
    Id,
    Injector,
    IssueKind,
    ModuleDef,
    Subcontext,
)
from tests.planner.support import (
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
    tag_string,
)

EMPTY = Activation.empty()

# ---- the fixtures of upstream SubcontextTest ----


class GlobalServiceDependency:
    pass


class GlobalService:
    def __init__(self, dep: GlobalServiceDependency) -> None:
        self.dep = dep


class Arg:
    def __init__(self, value: int) -> None:
        self.value = value


class LocalService:
    pass


class LocalServiceGood(LocalService):
    def __init__(self, main: GlobalService, value: Arg) -> None:
        self.main = main
        self.value = value


class LocalRecursive:
    def __init__(self, value: Arg, itself: Subcontext[int]) -> None:
        self.value = value
        self.itself = itself


def local_sum(service: LocalService) -> int:
    raise ran(service)


def recursive_sum(recursive: LocalRecursive) -> int:
    raise ran(recursive)


def add_globals(module: ModuleDef) -> None:
    module.make(GlobalServiceDependency).using().type(GlobalServiceDependency)
    module.make(GlobalService).using().type(GlobalService)


def good_run() -> ModuleDef:
    """The module of a run: a local service, and the sum that the run produces."""
    run = ModuleDef()
    run.make(LocalService).using().type(LocalServiceGood)
    run.make(int).using().func(local_sum)
    return run


SUB_INT = key(Subcontext[int])


# ---- transcribed from upstream SubcontextTest at izumi 27fc6cf7, as far as plans show them ----


def never_a_local_service() -> LocalService:
    raise ran()


# "support local contexts"
def test_a_subcontext_with_a_local_dependency_plans_and_verifies() -> None:
    def from_local(main: GlobalService, value: Annotated[Arg, Id("x")]) -> LocalService:
        raise ran(main, value)

    run = ModuleDef()
    run.make(LocalService).using().func(from_local)
    run.make(int).using().func(local_sum)
    module = ModuleDef()
    add_globals(module)
    # this will not be used
    module.make(LocalService).using().func(never_a_local_service)
    module.make_subcontext(int).named("test").with_submodule(run).local_dependency(Arg, "x")

    root = key(Subcontext[int], "test")
    plan = planned(module, EMPTY, root)
    assert step_kinds(plan) == (
        "make GlobalServiceDependency|make GlobalService|make Subcontext[int]@test"
    )
    step = plan.step(root)
    assert step is not None and step.subplan is not None
    assert step_kinds(step.subplan) == (
        "import GlobalService|local Arg@x|make LocalService|make int"
    )
    assert Injector().verify(input_of(module, root)).ok


# "support incomplete dsl chains (good case, no externals)"
def test_a_subcontext_without_local_dependencies() -> None:
    run = good_run()
    run.make(Arg).using().value(Arg(2))
    module = ModuleDef()
    add_globals(module)
    module.make_subcontext(int).named("test").with_submodule(run)
    step = planned(module, EMPTY, key(Subcontext[int], "test")).steps[-1]
    assert step.subplan is not None
    assert step_kinds(step.subplan) == "import GlobalService|make Arg|make LocalService|make int"


# "support self references"
def test_a_subcontext_is_available_inside_itself() -> None:
    run = ModuleDef()
    run.make(LocalRecursive).using().type(LocalRecursive)
    run.make(int).using().func(recursive_sum)
    module = ModuleDef()
    module.make_subcontext(int).with_submodule(run).local_dependency(Arg)

    plan = planned(module, EMPTY, SUB_INT)
    # the subcontext does not depend on itself
    (step,) = plan.steps
    assert step.dependencies == () and step.subplan is not None
    assert step_kinds(step.subplan) == (
        "local Arg|import Subcontext[int]|make LocalRecursive|make int"
    )
    recursive = step.subplan.step(key(LocalRecursive))
    assert recursive is not None
    assert recursive.dependencies == (key(Arg), SUB_INT)
    assert Injector().verify(input_of(module, SUB_INT)).ok


# "support activations on subcontexts"
def test_the_activation_selects_among_subcontexts() -> None:
    def smaller_sum(service: LocalService) -> int:
        raise ran(service)

    dummy_run = ModuleDef()
    dummy_run.make(int).using().func(local_sum)
    prod_run = ModuleDef()
    prod_run.make(int).using().func(smaller_sum)
    module = ModuleDef()
    add_globals(module)
    module.make(LocalService).using().type(LocalServiceGood)
    module.make(Arg).using().value(Arg(1))
    # an extraneous local dependency is ignored
    module.make_subcontext(int).named("test").tagged(Repo.Dummy).with_submodule(
        dummy_run
    ).local_dependency(bool)
    module.make_subcontext(int).named("test").tagged(Repo.Prod).with_submodule(
        prod_run
    ).local_dependency(bool)

    root = key(Subcontext[int], "test")
    for activation, function in ((Repo.Dummy, "local_sum"), (Repo.Prod, "smaller_sum")):
        plan = planned(module, Activation(activation), root)
        step = plan.step(root)
        assert step is not None and step.definition is not None and step.subplan is not None
        assert step.definition.binding.tags == frozenset({activation})
        # the local service is made once, with the module: the runs take it from there
        assert step.dependencies == (key(LocalService),)
        assert step_kinds(step.subplan) == "import LocalService|make int"
        assert function in str(step.subplan)
    (conflict,) = issues_of(module, EMPTY, root)
    assert conflict.kind is IssueKind.CONFLICTING_BINDINGS and conflict.key == root
    assert Injector().verify(input_of(module, root)).ok


# "support activations in subcontexts"
def test_the_activation_selects_inside_a_subcontext() -> None:
    run = good_run()
    run.make(Arg).tagged(Repo.Dummy).using().value(Arg(1))
    run.make(Arg).tagged(Repo.Prod).using().value(Arg(-1))
    module = ModuleDef()
    add_globals(module)
    module.make_subcontext(int).with_submodule(run)

    for choice in (Repo.Dummy, Repo.Prod):
        step = planned(module, Activation(choice), SUB_INT).steps[-1]
        assert step.subplan is not None and step.subplan.activation == Activation(choice)
        arg = step.subplan.step(key(Arg))
        assert arg is not None and arg.definition is not None
        assert arg.definition.binding.tags == frozenset({choice})
    # the choice is made where the surrounding module is planned: without it the subcontext
    # cannot be planned
    (conflict,) = issues_of(module, EMPTY, SUB_INT)
    assert conflict.kind is IssueKind.CONFLICTING_BINDINGS and conflict.key == key(Arg)
    assert keys_string(conflict.path) == "Subcontext[int] > int > LocalService > Arg"
    assert Injector().verify(input_of(module, SUB_INT)).ok


# ---- what a run shares ----


class Tx:
    def __init__(
        self,
        request: Annotated[str, Id("request")],
        user: Annotated[str, Id("user")],
        db: Annotated[str, Id("db")],
    ) -> None:
        self.fields = (request, user, db)


def user_of(request: Annotated[str, Id("request")]) -> str:
    raise ran(request)


def transactions(tx: Subcontext[Tx]) -> list[str]:
    raise ran(tx)


# Go: TestSubcontextsNest.
def test_subcontexts_nest() -> None:
    # request > transaction; the inner run sees the components and the local dependencies of the
    # outer run
    transaction = ModuleDef()
    transaction.make(Tx).using().type(Tx)
    request = ModuleDef()
    request.make_subcontext(Tx).with_submodule(transaction)
    request.make(str).named("user").using().func(user_of)
    request.make(list[str]).using().func(transactions)
    module = ModuleDef()
    module.make_subcontext(list[str]).with_submodule(request).local_dependency(str, "request")
    module.make(str).named("db").using().value("db")

    root = key(Subcontext[list[str]])
    plan = planned(module, EMPTY, root)
    # the outer plan makes what both levels share, and only that
    assert step_kinds(plan) == "make str@db|make Subcontext[list[str]]"
    outer = plan.step(root)
    assert outer is not None and outer.subplan is not None
    assert outer.dependencies == (s("db"),)
    assert outer.subplan.roots == (key(list[str]),)
    assert step_kinds(outer.subplan) == (
        "local str@request|import str@db|make str@user|make Subcontext[Tx]|make list[str]"
    )
    inner = outer.subplan.step(key(Subcontext[Tx]))
    assert inner is not None and inner.subplan is not None
    assert set(inner.dependencies) == {s("request"), s("user"), s("db")}
    assert step_kinds(inner.subplan) == ("import str@request|import str@user|import str@db|make Tx")
    assert inner.subplan.roots == (key(Tx),)
    assert Injector().verify(input_of(module, root)).ok
    text = str(plan)
    assert (
        "\n    each run, for list[str]:\n      local str@request\n      import str@db\n"
        "      make str@user := tests.planner.test_subcontexts.user_of(str@request) ("
    ) in text
    assert "\n      make Subcontext[Tx] := subcontext of Tx (" in text
    assert (
        "\n        each run, for Tx:\n          import str@request\n          import str@user\n"
        "          import str@db\n          make Tx := "
    ) in text


# ---- planning ----


def needs_the_subcontext(sub: Subcontext[int]) -> str:
    raise ran(sub)


# Go: TestSubcontextInPlans.
def test_a_subcontext_in_a_plan() -> None:
    module = ModuleDef()
    add_globals(module)
    # shadowed inside the subcontext by a local dependency
    module.make(Arg).using().value(Arg(1))
    module.make_subcontext(int).with_submodule(good_run()).local_dependency(Arg).local_dependency(
        bool
    )
    module.make(str).using().func(needs_the_subcontext)

    plan = planned(module, EMPTY, str)
    # what the runs take from the module is made before the subcontext; the Arg of the module is
    # not needed
    assert step_kinds(plan) == (
        "make GlobalServiceDependency|make GlobalService|make Subcontext[int]|make str"
    )
    step = plan.step(SUB_INT)
    assert step is not None and step.subplan is not None and step.definition is not None
    assert step.dependencies == (key(GlobalService),)
    assert step.definition.arguments == ()

    # also when the module defines the subcontext first
    reordered = ModuleDef()
    reordered.make_subcontext(int).with_submodule(good_run()).local_dependency(Arg)
    add_globals(reordered)
    steps = planned(reordered, EMPTY, SUB_INT).steps
    assert len(steps) == 3 and steps[2].key == SUB_INT

    # the plan of a run: what comes from outside, the local dependency that is needed, what is made
    assert step_kinds(step.subplan) == ("import GlobalService|local Arg|make LocalService|make int")
    assert step.subplan.roots == (key(int),)
    assert step.subplan.imports() == (key(GlobalService),)
    text = str(plan)
    for fragment in (
        "\n  make Subcontext[int] := subcontext of int (local: Arg, bool) (",
        "\n    each run, for int:\n      import GlobalService\n      local Arg\n"
        "      make LocalService := tests.planner.test_subcontexts.LocalServiceGood"
        "(GlobalService, Arg) (",
        "\n  make str := ",
    ):
        assert fragment in text, f"the rendering lacks {fragment!r}:\n{text}"


def needs_the_subcontext_too(sub: Subcontext[int]) -> GlobalService:
    raise ran(sub)


# Go: TestSubcontextPlanningFailures.
def test_planning_failures_inside_subcontexts() -> None:
    missing = ModuleDef()
    add_globals(missing)
    run = ModuleDef()
    at_needs = here(1)
    run.make(LocalService).using().type(LocalServiceGood)
    run.make(int).using().func(local_sum)
    missing.make_subcontext(int).with_submodule(run)
    # a key that neither the subcontext nor the module binds is missing when the module is planned
    (issue,) = issues_of(missing, EMPTY, SUB_INT)
    assert issue.kind is IssueKind.MISSING_BINDING and issue.key == key(Arg)
    assert keys_string(issue.path) == "Subcontext[int] > int > LocalService > Arg"
    assert [binding.origin.line for binding in issue.bindings] == [at_needs]
    # the verifier says the same, without an activation
    report = Injector().verify(input_of(missing, SUB_INT))
    (failure,) = report.failures
    assert failure.issue == issue

    # a component of the module that the runs need cannot itself need the subcontext
    cyclic = ModuleDef()
    cyclic.make_subcontext(int).with_submodule(good_run())
    cyclic.make(GlobalService).using().func(needs_the_subcontext_too)
    cyclic.make(Arg).using().value(Arg(0))
    (cycle,) = issues_of(cyclic, EMPTY, SUB_INT)
    assert cycle.kind is IssueKind.DEPENDENCY_CYCLE
    assert keys_string(cycle.cycle) == "Subcontext[int] > int > LocalService > GlobalService"
    assert len(cycle.bindings) == 4
    # whichever key the walk enters the circle at, a key that falls back is named once
    (cycle,) = issues_of(cyclic, EMPTY, GlobalService)
    assert keys_string(cycle.cycle) == "GlobalService > Subcontext[int] > int > LocalService"
    assert "cycle: GlobalService -> Subcontext[int] -> int -> LocalService -> GlobalService\n" in (
        str(cycle)
    )

    # an unused binding inside a subcontext; a module shared by two subcontexts
    shared = ModuleDef()
    shared.make(str).tagged(Repo.Prod).using().value("p")
    shared.make(str).tagged(Repo.Dummy).using().value("d")
    shared.make(str).using().value("default")
    two = ModuleDef()
    two.make_subcontext(str).named("a").tagged(World.Real).with_submodule(shared)
    two.make_subcontext(str).named("a").tagged(World.Mock).with_submodule(shared)
    root = key(Subcontext[str], "a")
    report = Injector().verify(input_of(two, root))
    assert not report.ok and report.failures == ()
    assert [tag_string(binding) for binding in report.unused] == [""]

    # One module serves two subcontexts. Its default is selected in the first, under dummy, and
    # never in the second, which exists under prod only: selected somewhere is not unused.
    fork = ModuleDef()
    fork.make(str).tagged(Repo.Prod).using().value("p")
    fork.make(str).using().value("default")
    frozen = fork.freeze()
    uneven = ModuleDef()
    uneven.make_subcontext(str).named("a").tagged(World.Real).with_submodule(frozen)
    uneven.make_subcontext(str).named("a").tagged(World.Mock, Repo.Prod).with_submodule(frozen)
    assert Injector().verify(input_of(uneven, root), exclude=[(World.Mock, Repo.Dummy)]).ok
    # without the first subcontext nothing selects the default
    report = Injector().verify(
        input_of(uneven, root), exclude=[(World.Mock, Repo.Dummy), (World.Real,)]
    )
    assert not report.ok
    assert [tag_string(binding) for binding in report.unused] == [""]
