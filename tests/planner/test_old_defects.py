"""
The defects of the planner of version 0.1.8, as tests: each case is named after its identifier in
the review of that version.
"""

import enum
import subprocess
import sys
from pathlib import Path

import pytest

from izumi.distage import (
    Activation,
    Axis,
    DefinitionError,
    Injector,
    IssueKind,
    ModuleDef,
    Plan,
    PlannerInput,
    PlanningError,
    Roots,
    StepKind,
)
from tests.planner.support import (
    Mode,
    Outside,
    Repo,
    World,
    input_of,
    issues_of,
    key,
    needing,
    planned,
    s,
    step_kinds,
    step_names,
    strings,
)

EMPTY = Activation.empty()
REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
# How many fresh interpreters plan the same input; each has a hash seed of its own.
PROCESSES = 20
# The length of the chain that must be planned without deep recursion, and the recursion limit
# of an interpreter that nobody configured.
CHAIN = 5_000
DEFAULT_RECURSION_LIMIT = 1_000


class Db:
    pass


class ProdDb(Db):
    pass


class TestDb(Db):
    __test__ = False


def implementation_of(plan: Plan, of: type[object]) -> str:
    step = plan.step(key(of))
    assert step is not None and step.definition is not None
    return str(step.definition.binding).split(" := ")[1].split("(")[0].rsplit(".", 1)[-1]


# ---- §4.1: the selection of bindings ----


def test_a1_two_untagged_bindings_of_a_key_conflict() -> None:
    module = ModuleDef()
    module.make(Db).using().type(ProdDb)
    module.make(Db).using().type(TestDb)
    (conflict,) = issues_of(module, EMPTY, Db)
    assert conflict.kind is IssueKind.CONFLICTING_BINDINGS and len(conflict.bindings) == 2
    assert not Injector().verify(input_of(module, Db)).ok


def test_a2_bindings_for_both_choices_conflict_without_an_activation() -> None:
    module = ModuleDef()
    module.make(Db).tagged(Mode.Prod).using().type(ProdDb)
    module.make(Db).tagged(Mode.Test).using().type(TestDb)
    (conflict,) = issues_of(module, EMPTY, Db)
    assert conflict.kind is IssueKind.CONFLICTING_BINDINGS
    assert implementation_of(planned(module, Activation(Mode.Prod), Db), Db) == "ProdDb"
    assert implementation_of(planned(module, Activation(Mode.Test), Db), Db) == "TestDb"
    # every complete activation has a plan
    assert Injector().verify(input_of(module, Db)).ok


class Tier(Axis):
    """An axis whose choices have the names of the choices of `Repo` and of `Mode`."""

    Prod = enum.auto()
    Dummy = enum.auto()
    Test = enum.auto()


def test_a4_a_tag_is_judged_against_its_own_axis() -> None:
    # Mode.Prod is not a choice of Repo, although Repo has a member Prod as well
    module = ModuleDef()
    module.make(Db).tagged(Mode.Prod).using().type(ProdDb)
    assert implementation_of(planned(module, Activation(Repo.Dummy), Db), Db) == "ProdDb"
    assert implementation_of(planned(module, Activation(Repo.Prod), Db), Db) == "ProdDb"
    (missing,) = issues_of(module, Activation(Mode.Test, Repo.Prod), Db)
    assert missing.kind is IssueKind.MISSING_BINDING


def test_a4b_choices_with_one_name_on_different_axes_are_different() -> None:
    module = ModuleDef()
    module.make(Db).tagged(Mode.Prod).using().type(ProdDb)
    module.make(Db).tagged(Mode.Test).using().type(TestDb)
    for other in (Repo.Prod, Repo.Dummy, Tier.Prod, Tier.Dummy, Tier.Test):
        assert implementation_of(planned(module, Activation(Mode.Prod, other), Db), Db) == "ProdDb"
        assert implementation_of(planned(module, Activation(Mode.Test, other), Db), Db) == "TestDb"
        # a choice of another axis decides nothing here
        (conflict,) = issues_of(module, Activation(other), Db)
        assert conflict.kind is IssueKind.CONFLICTING_BINDINGS


def test_a5_a_default_beside_a_tagged_binding_conflicts_while_the_axis_is_open() -> None:
    module = ModuleDef()
    module.make(Db).using().type(ProdDb)
    module.make(Db).tagged(Mode.Test).using().type(TestDb)
    (conflict,) = issues_of(module, EMPTY, Db)
    assert conflict.kind is IssueKind.CONFLICTING_BINDINGS
    assert implementation_of(planned(module, Activation(Mode.Test), Db), Db) == "TestDb"
    assert implementation_of(planned(module, Activation(Mode.Prod), Db), Db) == "ProdDb"


class Svc:
    def __init__(self, db: Db) -> None:
        self.db = db


class TopSvcFirst:
    def __init__(self, svc: Svc, db: Db) -> None:
        self.parts = (svc, db)


class TopDbFirst:
    def __init__(self, db: Db, svc: Svc) -> None:
        self.parts = (svc, db)


def test_a5b_the_selection_does_not_depend_on_the_order_of_parameters() -> None:
    # the service exists under test only; that says nothing about which database is selected
    module = ModuleDef()
    module.make(Db).using().type(ProdDb)
    module.make(Db).tagged(Mode.Test).using().type(TestDb)
    module.make(Svc).tagged(Mode.Test).using().type(Svc)
    module.make(TopSvcFirst).using().type(TopSvcFirst)
    module.make(TopDbFirst).using().type(TopDbFirst)
    for top in (TopSvcFirst, TopDbFirst):
        (conflict,) = issues_of(module, EMPTY, top)
        assert conflict.kind is IssueKind.CONFLICTING_BINDINGS and conflict.key == key(Db)
        assert implementation_of(planned(module, Activation(Mode.Test), top), Db) == "TestDb"
        (missing,) = issues_of(module, Activation(Mode.Prod), top)
        assert missing.kind is IssueKind.MISSING_BINDING and missing.key == key(Svc)


def test_a7_more_tags_do_not_beat_other_tags() -> None:
    module = ModuleDef()
    module.make(Db).tagged(Mode.Test, Repo.Dummy).using().type(TestDb)
    module.make(Db).tagged(World.Mock).using().type(ProdDb)
    (conflict,) = issues_of(module, Activation(Mode.Test, Repo.Dummy, World.Mock), Db)
    assert conflict.kind is IssueKind.CONFLICTING_BINDINGS and len(conflict.bindings) == 2
    # a binding wins only over bindings whose tags it includes
    module.make(Db).tagged(Mode.Test, Repo.Dummy, World.Mock).using().type(Db)
    plan = planned(module, Activation(Mode.Test, Repo.Dummy, World.Mock), Db)
    assert implementation_of(plan, Db) == "Db"


def test_a11_the_same_input_gives_the_same_plan_in_every_process() -> None:
    running = [
        subprocess.Popen(
            [sys.executable, "-m", "tests.planner.determinism_case"],
            cwd=REPOSITORY_ROOT,
            # nothing of the environment of the tests is needed, and each process gets a hash
            # seed of its own: sets and dictionaries are ordered differently in each
            env={"PYTHONHASHSEED": str(seed)},
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for seed in range(1, PROCESSES + 1)
    ]
    outputs: list[str] = []
    for process in running:
        output, errors = process.communicate()
        assert process.returncode == 0, errors
        outputs.append(output)
    assert outputs[0].startswith("plan for Other, Top under the activation mode:test, region:us")
    assert "planning failed under the activation (empty): 5 issues" in outputs[0]
    assert "verification failed: 2 failures" in outputs[0]
    assert all(output == outputs[0] for output in outputs)


# ---- §4.2: planning ----


def test_b1_a_defect_of_an_unreached_binding_does_not_fail_planning() -> None:
    module = strings("good", "broken:missing", "twice", "twice")
    module.modify(str).named("orphan").by(lambda component: component)
    assert step_names(planned(module, EMPTY, s("good"))) == "good"
    assert Injector().verify(input_of(module, s("good"))).ok
    assert len(issues_of(module, EMPTY, s("broken"), s("twice"), s("orphan"))) == 3


def test_b16_a_message_names_the_key_with_its_type_arguments() -> None:
    def needs_numbers(numbers: list[int], named: dict[str, list[int]]) -> str:
        return f"{numbers}{named}"

    module = ModuleDef()
    module.make(str).using().func(needs_numbers)
    with pytest.raises(PlanningError) as raised:
        planned(module, EMPTY, str)
    text = str(raised.value)
    assert "missing binding: list[int]\n    path: str -> list[int]\n" in text
    assert "missing binding: dict[str, list[int]]\n" in text


def chain(dependents_first: bool, tags: tuple[Axis, ...], open_end: bool) -> ModuleDef:
    """
    Named strings k0 ... k{CHAIN - 1}, each needing the next, defined in either order. With
    `open_end` the last one needs a key that nothing binds.
    """
    module = ModuleDef()
    order = range(CHAIN) if dependents_first else range(CHAIN - 1, -1, -1)
    for at in order:
        deps = [f"k{at + 1}"] if at + 1 < CHAIN or open_end else []
        module.make(str).named(f"k{at}").tagged(*tags).using().functoid(needing(*deps))
    return module


@pytest.mark.parametrize(
    ("dependents_first", "tags"),
    [
        pytest.param(True, (), id="dependents first"),
        pytest.param(False, (), id="dependencies first"),
        pytest.param(True, (Repo.Prod, Mode.Test), id="with an activation"),
    ],
)
def test_b21_a_long_chain_is_planned_without_deep_recursion(
    dependents_first: bool, tags: tuple[Axis, ...]
) -> None:
    assert sys.getrecursionlimit() <= DEFAULT_RECURSION_LIMIT
    module = chain(dependents_first, tags, open_end=False)
    activation = Activation(*tags)
    plan = planned(module, activation, s("k0"))
    assert len(plan.steps) == CHAIN
    assert plan.steps[0].key == s(f"k{CHAIN - 1}") and plan.steps[-1].key == s("k0")
    assert len(str(plan).splitlines()) == CHAIN + 1
    assert plan.to_dot().count(" -> ") == CHAIN - 1
    everything = Injector().plan(PlannerInput([module], Roots.everything(), activation))
    assert len(everything.steps) == CHAIN
    assert Injector().verify(input_of(module, s("k0"), activation=activation)).ok
    # the end of the chain is missing: the path of the issue is as long as the chain
    (missing,) = issues_of(chain(dependents_first, tags, open_end=True), activation, s("k0"))
    assert missing.kind is IssueKind.MISSING_BINDING and missing.key == s(f"k{CHAIN}")
    assert len(missing.path) == CHAIN + 1 and len(str(missing).splitlines()) == 4


def test_b22_a_named_key_can_be_a_root() -> None:
    module = strings("replica", "primary")
    plan = planned(module, EMPTY, s("replica"))
    assert plan.roots == (s("replica"),) and step_names(plan) == "replica"


def test_j1_a_key_that_the_parent_has_can_be_a_root() -> None:
    plan = planned(ModuleDef(), EMPTY, Db, s("url"), injector=Injector(Outside(Db, s("url"))))
    assert step_kinds(plan) == "import Db|import str@url"
    assert plan.roots == (key(Db), s("url")) and plan.imports() == plan.roots
    # without the parent the roots are missing
    assert len(issues_of(ModuleDef(), EMPTY, Db, s("url"))) == 2


def test_g4r_a_set_of_references_can_be_a_root() -> None:
    module = ModuleDef()
    module.make(ProdDb).using().type(ProdDb)
    module.make(TestDb).using().type(TestDb)
    module.many(Db).ref(ProdDb).ref(TestDb)
    plan = planned(module, EMPTY, key(set[Db]))
    assert step_kinds(plan) == "make ProdDb|make TestDb|set set[Db]"
    assert plan.steps[-1].dependencies == (key(ProdDb), key(TestDb))


def test_g5_a_set_and_a_single_binding_of_one_key_are_refused() -> None:
    module = ModuleDef()
    module.many(Db).add_type(ProdDb)
    module.make(set[Db]).using().value(set())
    with pytest.raises(DefinitionError, match="bound as a single component here and as a set"):
        PlannerInput([module], Roots.target(key(set[Db])))


def test_g6_a_set_that_is_only_declared_is_an_empty_set() -> None:
    module = ModuleDef()
    module.many(Db)
    plan = planned(module, EMPTY, key(set[Db]))
    (step,) = plan.steps
    assert step.kind is StepKind.SET and step.elements == () and step.dependencies == ()
    assert str(plan).endswith("\n  set set[Db]")
    assert Injector().verify(input_of(module, key(set[Db]))).ok


def test_k2_independent_components_are_made_in_the_order_of_their_definition() -> None:
    module = strings("a", "b", "c", "d:b")
    assert step_names(planned(module, EMPTY, s("c"), s("b"), s("a"))) == "a b c"
    assert step_names(planned(module, EMPTY, s("d"), s("c"), s("a"))) == "a b c d"
    everything = Injector().plan(PlannerInput([module]))
    assert step_names(everything) == "a b c d"
