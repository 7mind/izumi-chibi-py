"""
The oracle of the verifier: planning under every permitted complete activation. Test support.
"""

import itertools
import random
from dataclasses import dataclass

from izumi.distage._solver import (
    NONE,
    UNSET,
    Activation,
    Binding,
    Compiled,
    Dep,
    Finding,
    Issue,
    IssueKind,
    Kind,
    Point,
    Problem,
    Root,
    Solution,
    Status,
    Verdict,
    VerifyOptions,
)
from izumi.distage._solver.problem import State, evaluate, is_complete

type Exclusions = tuple[tuple[Point, ...], ...]
type IssueIdentity = tuple[IssueKind, int, tuple[int, ...]]

PRESENT = (Status.BOUND, Status.IMPORTED, Status.DELEGATED)


@dataclass(slots=True)
class Planned:
    """What planning under every permitted complete activation shows."""

    failing: set[Activation]
    """The permitted complete activations under which planning fails."""
    issues: set[IssueIdentity]
    """The issues that are not cycles."""
    cycles: bool
    used: list[bool]
    reached: list[bool]
    unused: list[int]
    space: int
    """The number of permitted complete activations."""
    absent: bool
    """Some activation leaves a key absent."""
    retained: bool
    """Some activation retains a weak element."""
    dropped: bool
    """Some activation drops a weak element whose tags hold and whose set is reached."""


def subsumes(general: Activation, specific: Activation) -> bool:
    """Reports that every complete activation that agrees with `specific` agrees with `general`."""
    return all(choice in (UNSET, other) for choice, other in zip(general, specific, strict=True))


def is_excluded(excluded: Exclusions, activation: Activation) -> bool:
    return any(evaluate(conjunction, activation)[0] is State.SATISFIED for conjunction in excluded)


def complete_activations(problem: Problem) -> list[Activation]:
    return list(itertools.product(*(range(choices) for choices in problem.axes)))


def issue_identity(issue: Issue) -> IssueIdentity:
    return (issue.kind, issue.key, issue.bindings)


def plan_everywhere(compiled: Compiled, excluded: Exclusions) -> Planned:
    problem = compiled.problem
    bindings = problem.bindings
    planned = Planned(
        failing=set(),
        issues=set(),
        cycles=False,
        used=[False] * len(bindings),
        reached=[False] * problem.keys,
        unused=[],
        space=0,
        absent=False,
        retained=False,
        dropped=False,
    )
    permitted = [a for a in complete_activations(problem) if not is_excluded(excluded, a)]
    planned.space = len(permitted)
    for activation in permitted:
        solution = compiled.solve(activation)
        if not solution.ok:
            planned.failing.add(activation)
        for issue in solution.issues:
            if issue.kind is IssueKind.CYCLE:
                # planning names the key at which the walk closed the circle
                assert issue.key == issue.cycle[0], (problem, activation, issue)
                planned.cycles = True
            else:
                planned.issues.add(issue_identity(issue))
        for key in range(problem.keys):
            status = solution.status[key]
            if status is not Status.UNREACHED:
                planned.reached[key] = True
            if status is Status.ABSENT:
                planned.absent = True
            if status is not Status.BOUND:
                continue
            if solution.definition[key] != NONE:
                planned.used[solution.definition[key]] = True
            for selected in (*solution.mutators[key], *solution.members[key]):
                planned.used[selected] = True
        # a weak element counts as used wherever its set is reached and its tags hold, whether
        # its target exists there or not
        for at, binding in enumerate(bindings):
            if (
                binding.kind is Kind.WEAK_ELEMENT
                and solution.status[binding.key] is Status.BOUND
                and evaluate(binding.tags, activation)[0] is State.SATISFIED
            ):
                planned.used[at] = True
                if at in solution.members[binding.key]:
                    planned.retained = True
                else:
                    planned.dropped = True
    # never selected, although the key is reached and the tags hold somewhere that is permitted
    for at, binding in enumerate(bindings):
        if not planned.reached[binding.key] or planned.used[at]:
            continue
        if binding.kind is Kind.WEAK_ELEMENT:
            continue
        if any(evaluate(binding.tags, a)[0] is State.SATISFIED for a in permitted):
            planned.unused.append(at)
    return planned


def is_real_cycle(compiled: Compiled, solution: Solution, keys: tuple[int, ...]) -> bool:
    """Checks that the keys depend on each other in a circle under a solution."""
    problem = compiled.problem
    for at, key in enumerate(keys):
        following = keys[(at + 1) % len(keys)]
        status = solution.status[key]
        if status not in (Status.BOUND, Status.DELEGATED):
            return False
        found = status is Status.DELEGATED and problem.fallback[key] == following
        selected = [*solution.mutators[key], *solution.members[key]]
        if solution.definition[key] != NONE:
            selected.append(solution.definition[key])
        for binding in (problem.bindings[at] for at in selected):
            found = found or any(dep.key == following for dep in binding.deps)
            # a member that is a weak element was retained
            found = found or (binding.kind is Kind.WEAK_ELEMENT and binding.target == following)
        if not found:
            return False
    return True


def compare(what: str, compiled: Compiled, excluded: Exclusions) -> tuple[Verdict, Planned]:
    """Verifies a problem and checks the verdict against planning everywhere."""
    problem = compiled.problem
    made: list[Finding] = []
    verdict = compiled.verify(VerifyOptions(excluded=excluded, on_finding=made.append))
    planned = plan_everywhere(compiled, excluded)
    context = f"{what}\nproblem: {problem}\nexcluded: {excluded}\nverdict: {verdict}"

    assert not verdict.incomplete, context
    assert verdict.ok == (not planned.failing), context

    # every finding is true: wherever its cube is permitted, planning fails with that issue
    permitted = [a for a in complete_activations(problem) if not is_excluded(excluded, a)]
    solutions: dict[Activation, Solution] = {}
    covered: set[Activation] = set()
    for finding in made:
        if finding.issue.kind is IssueKind.CYCLE:
            # verification names a circle by its smallest key, wherever it was closed
            cycle = finding.issue.cycle
            assert finding.issue.key == cycle[0] == min(cycle), context
        assert is_complete(finding.example), context
        assert not is_excluded(excluded, finding.example), context
        assert subsumes(finding.cube, finding.example), context
        for activation in permitted:
            if not subsumes(finding.cube, activation):
                continue
            covered.add(activation)
            if activation not in solutions:
                solutions[activation] = compiled.solve(activation)
            solution = solutions[activation]
            if finding.issue.kind is IssueKind.CYCLE:
                holds = not solution.ok and is_real_cycle(compiled, solution, finding.issue.cycle)
                holds = holds and any(issue.kind is IssueKind.CYCLE for issue in solution.issues)
            else:
                holds = issue_identity(finding.issue) in map(issue_identity, solution.issues)
            assert holds, f"finding {finding} does not hold under {activation}\n{context}"
    # and nothing is missed: every failing activation is inside the cube of a finding
    assert planned.failing <= covered, context
    # the reported findings are the distinct issues
    reported = [
        issue_identity(f.issue) for f in verdict.findings if f.issue.kind is not IssueKind.CYCLE
    ]
    assert len(reported) == len(set(reported)), context
    assert set(reported) == planned.issues, context
    assert any(f.issue.kind is IssueKind.CYCLE for f in verdict.findings) == planned.cycles, context
    # which bindings are ever selected, which keys are ever reached
    assert list(verdict.used) == planned.used, context
    assert list(verdict.reached) == planned.reached, context
    assert list(verdict.unused) == planned.unused, context
    # a finding counts the partial activations under which it was made
    assert sum(finding.regions for finding in verdict.findings) == len(made), context
    return verdict, planned


# ---- random problems ----


@dataclass(frozen=True, slots=True)
class Shape:
    """What random problems contain."""

    max_keys: int
    max_axes: int
    cycles: bool = False
    """Dependencies in any direction, also on the key itself."""
    sets: bool = False
    mutators: bool = False
    outside: bool = False
    """Provided keys and fallbacks."""
    optional: bool = False
    """Optional dependencies and optional roots."""
    weak: bool = False
    """Weak elements, with any key as the target; then every other key is a set and may be a root,
    so that the targets are reached under some activations only."""
    exclusion: int = 0
    """0 none, 1 independent conjunctions, 2 conjunctions that forbid a region only together."""


def random_problem(rng: random.Random, shape: Shape) -> Problem:
    axes = tuple(2 + rng.randrange(2) for _ in range(1 + rng.randrange(shape.max_axes)))
    keys = 2 + rng.randrange(shape.max_keys - 1)
    is_set = [False] * keys
    provided = [False] * keys
    fallback = [NONE] * keys
    bindings: list[Binding] = []

    def tags(probability: float) -> tuple[Point, ...]:
        return tuple(
            Point(axis, rng.randrange(choices))
            for axis, choices in enumerate(axes)
            if rng.random() < probability
        )

    def deps(key: int, itself: bool) -> tuple[Dep, ...]:
        chosen: list[Dep] = []
        for other in range(keys):
            if other > key:
                wanted = rng.random() < 0.35
            elif other < key:
                wanted = shape.cycles and rng.random() < 0.12
            else:
                wanted = shape.cycles and rng.random() < 0.03 and itself
            if wanted:
                chosen.append(Dep(other, optional=shape.optional and rng.random() < 0.3))
        return tuple(chosen)

    for key in range(keys):
        if shape.sets and rng.random() < (0.5 if shape.weak else 0.25):
            is_set[key] = True
            for _ in range(rng.randrange(4)):
                if shape.weak and rng.random() < 0.5:
                    target = rng.randrange(keys)
                    bindings.append(Binding(key, Kind.WEAK_ELEMENT, tags(0.35), (), target))
                else:
                    bindings.append(Binding(key, Kind.ELEMENT, tags(0.35), deps(key, True), NONE))
            continue
        for _ in range(rng.randrange(4)):
            bindings.append(Binding(key, Kind.DEFINE, tags(0.45), deps(key, True), NONE))
        if shape.mutators and rng.random() < 0.3:
            for _ in range(1 + rng.randrange(2)):
                # a mutator does not list the key it mutates
                bindings.append(Binding(key, Kind.MUTATE, tags(0.3), deps(key, False), NONE))
        if shape.outside:
            chance = rng.random()
            if chance < 0.15:
                provided[key] = True
            elif chance < 0.3:
                other = rng.randrange(keys - 1)
                if other >= key:
                    other += 1
                if shape.cycles or other > key:
                    fallback[key] = other

    def root(key: int) -> Root:
        return Root(key, optional=shape.optional and rng.random() < 0.25)

    roots = [root(0)]
    if rng.random() < 0.3:
        roots.append(root(1))
    if shape.weak and rng.random() < 0.5:
        roots.append(root(rng.randrange(keys)))
    return Problem(
        axes=axes,
        keys=keys,
        bindings=tuple(bindings),
        is_set=tuple(is_set),
        provided=tuple(provided),
        fallback=tuple(fallback),
        roots=tuple(roots),
    )


def random_exclusions(rng: random.Random, problem: Problem, mode: int) -> Exclusions:
    axes = problem.axes
    excluded: list[tuple[Point, ...]] = []

    def point(axis: int) -> Point:
        return Point(axis, rng.randrange(axes[axis]))

    def independent() -> None:
        for _ in range(rng.randrange(3)):
            conjunction = tuple(point(axis) for axis in range(len(axes)) if rng.random() < 0.5)
            if conjunction:
                excluded.append(conjunction)

    if mode == 1 or (mode == 2 and len(axes) < 2):
        independent()
    elif mode == 2:
        # one conjunction per choice of a pivot axis, all with the same other points: together
        # they forbid a region that none of them forbids alone
        pivot = rng.randrange(len(axes))
        shared = tuple(
            point(axis) for axis in range(len(axes)) if axis != pivot and rng.random() < 0.5
        )
        for choice in range(axes[pivot]):
            if rng.random() < 0.15:
                continue  # a hole now and then
            excluded.append((Point(pivot, choice), *shared))
        independent()
    return tuple(excluded)
