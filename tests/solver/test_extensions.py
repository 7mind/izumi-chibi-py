"""Optional dependencies, optional roots and weak set elements: what the Go solver does not have."""

import itertools
import random
import sys

import pytest

from izumi.distage._solver import (
    NONE,
    UNSET,
    Activation,
    Binding,
    Compiled,
    IssueKind,
    Kind,
    Problem,
    Solution,
    Status,
    Verdict,
    VerifyOptions,
    compile,
)
from tests.solver.notation import at, define, member, mutate, need, problem, want, weak
from tests.solver.oracle import Shape, compare, random_problem
from tests.solver.reference import PRESENT, expect

A, B, C, D = 0, 1, 2, 3


def verified(compiled: Compiled) -> Verdict:
    """Verifies a problem and checks the verdict against planning under every activation."""
    verdict, _ = compare("a directed case", compiled, ())
    return verdict


def kinds(solution: Solution) -> list[tuple[IssueKind, int]]:
    return [(issue.kind, issue.key) for issue in solution.issues]


def findings(verdict: Verdict) -> list[tuple[IssueKind, int]]:
    return [(finding.issue.kind, finding.issue.key) for finding in verdict.findings]


# ---- optional dependencies ----


def test_an_optional_dependency_that_has_a_binding_is_planned_like_a_required_one() -> None:
    compiled = problem(2, (need(A),), define(A, want(B)), define(B))
    solution = compiled.solve(())
    assert solution.ok
    assert solution.status[B] is Status.BOUND
    assert solution.order == (B, A)
    assert verified(compiled).ok


def test_an_optional_dependency_without_a_binding_is_absent_and_not_an_issue() -> None:
    compiled = problem(2, (need(A),), define(A, want(B)))
    solution = compiled.solve(())
    assert solution.ok
    assert solution.status == (Status.BOUND, Status.ABSENT)
    assert solution.order == (A,)
    assert solution.path(B) == (A, B)
    verdict = verified(compiled)
    assert verdict.ok
    assert verdict.reached == (True, True)


def test_a_key_that_is_absent_for_one_and_required_by_another_is_missing() -> None:
    """The path of the failure goes through the edge that requires the key."""
    compiled = problem(3, (need(A),), define(A, want(B), need(C)), define(C, need(B)))
    solution = compiled.solve(())
    assert kinds(solution) == [(IssueKind.MISSING, B)]
    assert solution.status[B] is Status.FAILED
    assert solution.path(B) == (A, C, B)
    assert findings(verified(compiled)) == [(IssueKind.MISSING, B)]


def test_a_required_dependency_of_an_optionally_reached_key_is_required() -> None:
    compiled = problem(3, (need(A),), define(A, want(B)), define(B, need(C)))
    solution = compiled.solve(())
    assert kinds(solution) == [(IssueKind.MISSING, C)]
    assert solution.path(C) == (A, B, C)
    assert findings(verified(compiled)) == [(IssueKind.MISSING, C)]


@pytest.mark.parametrize(
    ("bindings", "axes", "kind"),
    [
        pytest.param((define(B), define(B)), (), IssueKind.CONFLICT, id="conflict"),
        pytest.param((mutate(B),), (), IssueKind.MUTATOR_WITHOUT_DEFINITION, id="mutator alone"),
        pytest.param(
            (define(B), mutate(B, tags=(at(0, 0),))),
            (2,),
            IssueKind.UNDETERMINED_MUTATOR,
            id="undetermined mutator",
        ),
        pytest.param(
            (member(B, tags=(at(0, 0),)),),
            (2,),
            IssueKind.UNDETERMINED_ELEMENT,
            id="undetermined element",
        ),
    ],
)
def test_a_failure_other_than_a_missing_binding_fails_an_optionally_reached_key(
    bindings: tuple[Binding, ...], axes: tuple[int, ...], kind: IssueKind
) -> None:
    compiled = problem(2, (need(A),), define(A, want(B)), *bindings, axes=axes)
    solution = compiled.solve((UNSET,) * len(axes))
    assert kinds(solution) == [(kind, B)]
    assert solution.status[B] is Status.FAILED


def test_a_conflict_on_an_optionally_reached_key_fails_verification() -> None:
    compiled = problem(2, (need(A),), define(A, want(B)), define(B), define(B))
    assert findings(verified(compiled)) == [(IssueKind.CONFLICT, B)]


def test_a_key_that_delegates_to_an_absent_key_is_absent() -> None:
    compiled = problem(4, (need(A),), define(A, want(B)), fallback=((B, C), (C, D)))
    solution = compiled.solve(())
    assert solution.ok
    assert solution.status == (Status.BOUND, Status.ABSENT, Status.ABSENT, Status.ABSENT)
    assert solution.order == (A,)
    assert verified(compiled).ok


def test_a_required_key_passes_the_requirement_on_to_its_fallback() -> None:
    compiled = problem(3, (need(A),), define(A, need(B)), fallback=((B, C),))
    solution = compiled.solve(())
    assert kinds(solution) == [(IssueKind.MISSING, C)]
    # the key that delegates to a failed key keeps delegating
    assert solution.status == (Status.BOUND, Status.DELEGATED, Status.FAILED)
    assert solution.path(C) == (A, B, C)
    assert findings(verified(compiled)) == [(IssueKind.MISSING, C)]


def test_a_key_that_is_required_after_it_was_reached_passes_that_on_to_its_fallback() -> None:
    """B is reached through an optional edge and delegates to C; only then D requires B."""
    compiled = problem(
        4, (need(A),), define(A, want(B), need(D)), define(D, need(B)), fallback=((B, C),)
    )
    solution = compiled.solve(())
    assert kinds(solution) == [(IssueKind.MISSING, C)]
    assert solution.path(C) == (A, D, B, C)
    assert findings(verified(compiled)) == [(IssueKind.MISSING, C)]


def test_an_optional_dependency_under_one_choice_and_a_required_one_under_another() -> None:
    """Verification keeps apart where a key is required and where it is only reached."""
    compiled = problem(
        2,
        (need(A),),
        define(A, want(B), tags=(at(0, 0),)),
        define(A, need(B), tags=(at(0, 1),)),
        axes=(2,),
    )
    assert compiled.solve((0,)).ok
    assert kinds(compiled.solve((1,))) == [(IssueKind.MISSING, B)]
    verdict = verified(compiled)
    assert [(f.issue.kind, f.issue.key, f.cube) for f in verdict.findings] == [
        (IssueKind.MISSING, B, (1,))
    ]


# ---- optional roots ----


def test_an_optional_root_without_a_binding_is_absent() -> None:
    compiled = problem(2, (want(A), need(B)), define(B))
    solution = compiled.solve(())
    assert solution.ok
    assert solution.status == (Status.ABSENT, Status.BOUND)
    assert solution.order == (B,)
    assert solution.parent == (NONE, NONE)
    assert verified(compiled).ok


def test_an_optional_root_that_something_requires_is_missing() -> None:
    compiled = problem(2, (want(A), need(B)), define(B, need(A)))
    solution = compiled.solve(())
    assert kinds(solution) == [(IssueKind.MISSING, A)]
    assert solution.path(A) == (B, A)
    assert findings(verified(compiled)) == [(IssueKind.MISSING, A)]


def test_a_required_root_that_was_first_reached_as_an_optional_dependency_has_no_parent() -> None:
    solution = problem(2, (need(A), need(B)), define(A, want(B))).solve(())
    assert kinds(solution) == [(IssueKind.MISSING, B)]
    assert solution.path(B) == (B,)


def test_the_parents_form_a_forest_also_when_the_only_requiring_edge_closes_a_cycle() -> None:
    """B is reached as an optional root; A, which B reaches, requires it back."""
    solution = problem(2, (want(B),), define(B, want(A)), define(A, need(B))).solve(())
    assert kinds(solution) == [(IssueKind.CYCLE, B)]
    assert solution.path(B) == (B,)
    assert solution.path(A) == (B, A)


def test_the_parents_form_a_forest_also_when_a_late_requirement_passes_through_a_fallback() -> None:
    """A is reached as an optional root and wants B, which delegates back to A. Then C, which A
    needs, requires B, and B passes that on to A along the edge that closed the cycle."""
    solution = problem(
        3, (want(A),), define(A, want(B), need(C)), define(C, need(B)), fallback=((B, A),)
    ).solve(())
    assert kinds(solution) == [(IssueKind.CYCLE, A)]
    assert solution.path(B) == (A, C, B)
    assert solution.path(A) == (A,)


def test_the_parent_of_a_key_required_through_a_fallback_only_later_is_the_first_edge_followed() -> (
    None
):
    """
    A is an optional root and delegates to B, which nothing binds. C requires A, so A requires B
    from then on; D requires B itself. The walk learns of the requirement through the fallback
    only when it is over, so the path of the failure is the one through D.
    """
    solution = problem(
        4, (want(A), need(C), need(D)), define(C, need(A)), define(D, need(B)), fallback=((A, B),)
    ).solve(())
    assert kinds(solution) == [(IssueKind.MISSING, B)]
    assert solution.path(B) == (D, B)
    assert solution.path(A) == (C, A)


# ---- weak elements ----

SET, TARGET, OTHER = 0, 1, 2


def test_a_weak_element_whose_target_is_planned_is_a_member_and_orders_the_set_after_it() -> None:
    compiled = problem(
        3, (need(SET), need(TARGET)), member(SET), weak(SET, TARGET), member(SET), define(TARGET)
    )
    solution = compiled.solve(())
    assert solution.ok
    # elements and weak elements together, in declaration order
    assert solution.members[SET] == (0, 1, 2)
    assert solution.order == (TARGET, SET)
    verdict = verified(compiled)
    assert verdict.ok
    assert verdict.used == (True, True, True, True)


def test_a_weak_element_does_not_make_its_target_reached() -> None:
    compiled = problem(2, (need(SET),), member(SET), weak(SET, TARGET), define(TARGET))
    solution = compiled.solve(())
    assert solution.ok
    assert solution.status[TARGET] is Status.UNREACHED
    assert solution.members[SET] == (0,)
    verdict = verified(compiled)
    assert verdict.ok
    assert verdict.reached == (True, False)


@pytest.mark.parametrize(
    ("target", "status"),
    [
        pytest.param((), Status.ABSENT, id="absent"),
        pytest.param((define(TARGET), define(TARGET)), Status.FAILED, id="failed"),
    ],
)
def test_a_weak_element_whose_target_has_no_value_is_dropped(
    target: tuple[Binding, ...], status: Status
) -> None:
    compiled = problem(2, (need(SET), want(TARGET)), weak(SET, TARGET), *target)
    solution = compiled.solve(())
    assert solution.status[TARGET] is status
    assert solution.members[SET] == ()
    assert solution.order == (SET,)


@pytest.mark.parametrize(
    ("provided", "fallback", "status"),
    [
        pytest.param((TARGET,), (), Status.IMPORTED, id="imported"),
        pytest.param((OTHER,), ((TARGET, OTHER),), Status.DELEGATED, id="delegated"),
    ],
)
def test_a_weak_element_whose_target_comes_from_outside_is_a_member(
    provided: tuple[int, ...], fallback: tuple[tuple[int, int], ...], status: Status
) -> None:
    compiled = problem(
        3, (need(SET), need(TARGET)), weak(SET, TARGET), provided=provided, fallback=fallback
    )
    solution = compiled.solve(())
    assert solution.ok
    assert solution.status[TARGET] is status
    assert solution.members[SET] == (0,)
    assert solution.order.index(TARGET) < solution.order.index(SET)


def test_a_weak_element_on_an_unset_axis_fails_its_set_and_a_contradicted_one_is_no_member() -> (
    None
):
    compiled = problem(
        2, (need(SET), need(TARGET)), weak(SET, TARGET, tags=(at(0, 0),)), define(TARGET), axes=(2,)
    )
    undetermined = compiled.solve((UNSET,))
    assert [
        (issue.kind, issue.key, issue.bindings, issue.axis) for issue in undetermined.issues
    ] == [(IssueKind.UNDETERMINED_ELEMENT, SET, (0,), 0)]
    assert compiled.solve((0,)).members[SET] == (0,)
    assert compiled.solve((1,)).members[SET] == ()
    assert verified(compiled).ok


def test_a_retained_weak_element_whose_target_depends_on_the_set_is_a_cycle() -> None:
    compiled = problem(2, (need(SET), need(TARGET)), weak(SET, TARGET), define(TARGET, need(SET)))
    solution = compiled.solve(())
    assert [(issue.kind, issue.cycle) for issue in solution.issues] == [
        (IssueKind.CYCLE, (SET, TARGET))
    ]
    assert solution.order == ()
    verdict = verified(compiled)
    assert [finding.issue.cycle for finding in verdict.findings] == [(SET, TARGET)]


def test_a_weak_element_that_refers_to_its_own_set_is_a_cycle() -> None:
    compiled = problem(1, (need(SET),), weak(SET, SET))
    assert [issue.cycle for issue in compiled.solve(()).issues] == [(SET,)]
    assert [finding.issue.cycle for finding in verified(compiled).findings] == [(SET,)]


def test_planning_names_a_cycle_by_where_it_closed_and_verification_by_its_smallest_key() -> None:
    """Two sets, each a weak element of the other, with the second as the first root. The oracle
    accepts the pair because it is one circle."""
    compiled = problem(2, (need(1), need(0)), weak(0, 1), weak(1, 0))
    solution = compiled.solve(())
    assert [(issue.key, issue.cycle) for issue in solution.issues] == [(1, (1, 0))]
    verdict = verified(compiled)
    assert [(f.issue.key, f.issue.cycle) for f in verdict.findings] == [(0, (0, 1))]


def test_a_cycle_through_a_weak_element_is_listed_after_the_issues_of_the_walk() -> None:
    compiled = problem(
        3,
        (need(SET), need(TARGET)),
        weak(SET, TARGET),
        define(TARGET, need(SET), need(OTHER)),
    )
    solution = compiled.solve(())
    assert kinds(solution) == [(IssueKind.MISSING, OTHER), (IssueKind.CYCLE, SET)]


def test_verification_refines_a_cycle_through_a_weak_element_on_where_the_target_is_reached() -> (
    None
):
    """
    The set is reached everywhere and its weak element is untagged; the target needs the set and
    tests no axis either. Only what reaches the target depends on the axis: under the first
    choice there is a cycle, under the second the target is not planned and the element is dropped.
    """
    reacher = 2
    compiled = problem(
        3,
        (need(SET), need(reacher)),
        weak(SET, TARGET),
        define(TARGET, need(SET)),
        define(reacher, need(TARGET), tags=(at(0, 0),)),
        define(reacher, tags=(at(0, 1),)),
        axes=(2, 2),
    )
    assert kinds(compiled.solve((0, UNSET))) == [(IssueKind.CYCLE, SET)]
    assert compiled.solve((1, UNSET)).ok
    verdict = verified(compiled)
    assert [(f.issue.cycle, f.cube, f.regions) for f in verdict.findings] == [
        ((SET, TARGET), (0, UNSET), 1)
    ]


def test_a_weak_element_whose_target_is_reached_without_a_value_closes_no_cycle() -> None:
    """
    The target can depend on the set, so verification searches the two for cycles. With the
    binding that needs the set excluded, the target is bound to one that does not, or is absent.
    """
    compiled = problem(
        2,
        (need(SET), want(TARGET)),
        weak(SET, TARGET),
        define(TARGET, tags=(at(0, 0),)),
        define(TARGET, need(SET), tags=(at(0, 0), at(1, 0))),
        axes=(2, 2),
    )
    assert [finding.issue.cycle for finding in verified(compiled).findings] == [(SET, TARGET)]
    verdict, planned = compare("the cycle excluded", compiled, ((at(1, 0),),))
    assert verdict.ok
    assert planned.absent
    assert planned.retained


def test_a_weak_element_is_never_reported_unused() -> None:
    """Neither one whose target is never planned, nor one whose tags hold only where its set is
    not reached. An element in the place of the second is reported."""
    holder = 2
    bindings = (
        define(holder, need(SET), tags=(at(0, 0),)),
        define(holder, tags=(at(0, 1),)),
        weak(SET, TARGET),
        weak(SET, TARGET, tags=(at(0, 1),)),
        define(TARGET),
    )
    verdict = verified(problem(3, (need(holder),), *bindings, axes=(2,)))
    assert verdict.ok
    assert verdict.used == (True, True, True, False, False)
    assert verdict.unused == ()

    with_element = (*bindings[:3], member(SET, tags=(at(0, 1),)), bindings[4])
    verdict = verified(problem(3, (need(holder),), *with_element, axes=(2,)))
    assert verdict.unused == (3,)


# ---- the walk against planning written as fixed points ----

REFERENCE_SHAPES = (
    Shape(sets=True, mutators=True, optional=True, weak=True, max_keys=6, max_axes=2),
    Shape(sets=True, mutators=True, optional=True, weak=True, outside=True, max_keys=7, max_axes=2),
    Shape(
        sets=True,
        mutators=True,
        optional=True,
        weak=True,
        outside=True,
        cycles=True,
        max_keys=6,
        max_axes=2,
    ),
    Shape(optional=True, outside=True, max_keys=8, max_axes=3),
    Shape(sets=True, weak=True, max_keys=8, max_axes=2),
)


def activations(problem: Problem) -> list[Activation]:
    """Every activation of a problem, partial ones too."""
    return list(itertools.product(*((UNSET, *range(choices)) for choices in problem.axes)))


def is_edge(problem: Problem, solution: Solution, source: int, target: int, required: bool) -> bool:
    """Reports that `source` depends on `target` in a solution; with `required`, that it requires
    it."""
    if solution.status[source] in (Status.DELEGATED, Status.ABSENT):
        return problem.fallback[source] == target
    selected = [*solution.mutators[source], *solution.members[source]]
    if solution.definition[source] != NONE:
        selected.append(solution.definition[source])
    return any(
        dep.key == target and not (required and dep.optional)
        for binding in selected
        for dep in problem.bindings[binding].deps
    )


def test_planning_agrees_with_planning_written_as_fixed_points() -> None:
    rng = random.Random(7)
    cyclic = absent = failed = weak_cycles = 0
    for number in range(4000):
        shape = REFERENCE_SHAPES[number % len(REFERENCE_SHAPES)]
        generated = random_problem(rng, shape)
        ready = compile(generated)
        for activation in activations(generated):
            solution = ready.solve(activation)
            expected = expect(generated, activation)
            what = f"problem {number} under {activation}: {generated}\n{solution}\n{expected}"

            assert list(solution.status) == expected.status, what
            assert list(solution.definition) == expected.definition, what
            assert list(solution.mutators) == expected.mutators, what
            assert list(solution.members) == expected.members, what
            plain = [issue for issue in solution.issues if issue.kind is not IssueKind.CYCLE]
            assert len(plain) == len(expected.issues), what
            assert {
                (issue.kind, issue.key, issue.bindings) for issue in plain
            } == expected.issues, what
            # in the order in which their keys were first reached
            reached_at = [expected.first_reach.index(issue.key) for issue in plain]
            assert reached_at == sorted(reached_at), what
            cycles = [issue.cycle for issue in solution.issues if issue.kind is IssueKind.CYCLE]
            assert bool(cycles) == expected.cyclic, what
            for cycle in cycles:
                for place, key in enumerate(cycle):
                    assert cycle[(place + 1) % len(cycle)] in expected.edges[key], what
            assert list(solution.order) == expected.order, what
            assert solution == ready.solve(activation), what

            # the parents lead from a root to every reached key, along dependencies, and into a
            # key that something requires along an edge that requires it
            roots = {root.key for root in generated.roots}
            required_roots = {root.key for root in generated.roots if not root.optional}
            for key in expected.first_reach:
                path = solution.path(key)
                assert path[0] in roots, what
                for source, target in itertools.pairwise(path):
                    assert is_edge(generated, solution, source, target, required=False), what
                if not expected.required[key] or cycles:
                    continue
                if len(path) == 1:
                    assert key in required_roots, what
                else:
                    source = path[-2]
                    # a key that delegates requires its fallback only if it is required itself
                    assert expected.required[source] or solution.status[source] is Status.BOUND, (
                        what
                    )
                    assert is_edge(generated, solution, source, key, required=True), what

            cyclic += expected.cyclic
            absent += Status.ABSENT in expected.status
            failed += bool(expected.issues)
            weak_cycles += expected.cyclic and not shape.cycles
    # the test must keep its subject
    assert min(cyclic, absent, failed, weak_cycles) > 200, (cyclic, absent, failed, weak_cycles)


# ---- completions ----

COMPLETION_SHAPES = (
    Shape(sets=True, mutators=True, optional=True, weak=True, max_keys=6, max_axes=3),
    Shape(optional=True, max_keys=6, max_axes=3),
    Shape(sets=True, optional=True, weak=True, max_keys=8, max_axes=2),
)


# Go: TestCompletionsPreserveASuccessfulPlan, with optional dependencies and weak elements.
def test_completing_an_activation_changes_a_successful_plan_only_by_what_a_lost_definition_takes() -> (
    None
):
    """
    A plan that succeeds under a partial activation survives every completion of it: no key gets
    another binding and nothing new is reached. The only possible change is that a definition
    which was the sole candidate while one of its axes was unset disappears. Its key then fails
    if something requires it or mutators apply to it and is absent otherwise, and a weak element
    that referred to it is dropped.
    """
    rng = random.Random(99)
    checked = identical = failing = turned_absent = dropped = 0
    for number in range(3000):
        generated = random_problem(rng, COMPLETION_SHAPES[number % len(COMPLETION_SHAPES)])
        bindings = generated.bindings
        ready = compile(generated)
        for partial in activations(generated):
            if UNSET not in partial:
                continue
            base = ready.solve(partial)
            if not base.ok:
                continue
            open_axes = [
                range(n) if partial[axis] == UNSET else (partial[axis],)
                for axis, n in enumerate(generated.axes)
            ]
            for completion in itertools.product(*open_axes):
                checked += 1
                got = ready.solve(completion)
                what = (
                    f"problem {number}, {partial} against {completion}: {generated}\n{base}\n{got}"
                )
                lost = {
                    key
                    for key in range(generated.keys)
                    if base.definition[key] in base.undetermined and got.definition[key] == NONE
                }
                # a key fails only by losing its definition: where something requires it, or
                # where mutators apply to it
                unbound = (IssueKind.MISSING, IssueKind.MUTATOR_WITHOUT_DEFINITION)
                assert all(issue.kind in unbound and issue.key in lost for issue in got.issues), (
                    what
                )
                changed = False
                for key, status in enumerate(got.status):
                    if status is Status.UNREACHED:
                        continue
                    assert base.status[key] is not Status.UNREACHED, what
                    if key in lost:
                        assert status in (Status.FAILED, Status.ABSENT), what
                        turned_absent += status is Status.ABSENT
                        changed = True
                        continue
                    assert status is base.status[key], what
                    assert got.definition[key] == base.definition[key], what
                    assert got.mutators[key] == base.mutators[key], what
                    kept = tuple(
                        element
                        for element in base.members[key]
                        if bindings[element].kind is not Kind.WEAK_ELEMENT
                        or got.status[bindings[element].target] in PRESENT
                    )
                    assert got.members[key] == kept, what
                    if kept != base.members[key]:
                        assert all(
                            bindings[element].target in lost
                            or got.status[bindings[element].target] is Status.UNREACHED
                            for element in set(base.members[key]) - set(kept)
                        ), what
                        dropped += 1
                identical += not changed
                failing += not got.ok
    # the test must keep its subject
    assert checked >= 5000
    assert min(identical, failing, turned_absent, dropped) > 0, (
        identical,
        failing,
        turned_absent,
        dropped,
    )


# ---- depth ----

DEEP = 20_000


def test_a_chain_of_20000_keys_is_planned_and_verified_within_the_default_recursion_limit() -> None:
    """Every key needs the next; under the second choice the last needs the first."""
    assert sys.getrecursionlimit() <= 1000
    last = DEEP - 1
    compiled = problem(
        DEEP,
        (need(0),),
        *(define(key, need(key + 1)) for key in range(last)),
        define(last, tags=(at(0, 0),)),
        define(last, need(0), tags=(at(0, 1),)),
        axes=(2,),
    )
    straight = compiled.solve((0,))
    assert straight.ok
    assert straight.order == tuple(reversed(range(DEEP)))
    assert straight.path(last) == tuple(range(DEEP))
    circular = compiled.solve((1,))
    assert [issue.cycle for issue in circular.issues] == [tuple(range(DEEP))]

    verdict = compiled.verify(VerifyOptions())
    assert [(f.issue.cycle, f.cube) for f in verdict.findings] == [(tuple(range(DEEP)), (1,))]
    assert all(verdict.reached)


def test_a_ring_of_20000_weak_elements_is_planned_and_verified_within_the_default_recursion_limit() -> (
    None
):
    """Every key is a set and a root, with the next key as a weak element, and the last with the
    first."""
    assert sys.getrecursionlimit() <= 1000
    compiled = problem(
        DEEP,
        tuple(need(key) for key in range(DEEP)),
        *(weak(key, (key + 1) % DEEP) for key in range(DEEP)),
    )
    solution = compiled.solve(())
    assert [issue.cycle for issue in solution.issues] == [tuple(range(DEEP))]
    verdict = compiled.verify(VerifyOptions())
    assert [finding.issue.cycle for finding in verdict.findings] == [tuple(range(DEEP))]


def test_a_chain_of_20000_fallbacks_is_planned_and_verified_within_the_default_recursion_limit() -> (
    None
):
    """Every key delegates to the next and the last has nothing: absent for an optional root,
    missing for a required one. A weak element refers to the first."""
    assert sys.getrecursionlimit() <= 1000
    holder = DEEP
    chain = tuple((key, key + 1) for key in range(DEEP - 1))
    for root, status, issues in (
        (want(0), Status.ABSENT, []),
        (need(0), Status.DELEGATED, [(IssueKind.MISSING, DEEP - 1)]),
    ):
        compiled = problem(DEEP + 1, (root, need(holder)), weak(holder, 0), fallback=chain)
        solution = compiled.solve(())
        assert kinds(solution) == issues
        assert solution.status[: DEEP - 1] == (status,) * (DEEP - 1)
        assert solution.members[holder] == (() if status is Status.ABSENT else (0,))
        assert findings(compiled.verify(VerifyOptions())) == issues
