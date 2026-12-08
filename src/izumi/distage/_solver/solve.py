"""
Planning under one activation: the selection rule for one key, and the walk from the roots.
"""

import enum
import heapq
from collections.abc import Iterator
from dataclasses import dataclass
from typing import assert_never

from izumi.distage._solver.problem import (
    NONE,
    Activation,
    Dep,
    Index,
    Kind,
    State,
    check_activation,
    evaluate,
    strict_subset,
)


class Status(enum.Enum):
    """What planning made of a key."""

    UNREACHED = enum.auto()
    """No selected binding leads to the key from the roots."""
    BOUND = enum.auto()
    """A definition was selected, or the key is a set."""
    IMPORTED = enum.auto()
    """Nothing binds the key here and the surroundings provide it."""
    DELEGATED = enum.auto()
    """Nothing binds the key here and its fallback key stands in."""
    FAILED = enum.auto()
    """An issue was recorded for the key; its dependencies were not followed."""
    ABSENT = enum.auto()
    """Nothing gives the key a value, and whatever reaches it can do without it."""


PRESENT = frozenset({Status.BOUND, Status.IMPORTED, Status.DELEGATED})
"""The statuses of a key that has a value."""


class IssueKind(enum.Enum):
    """A kind of planning failure. The value describes it."""

    MISSING = "missing binding"
    """A key that something requires has no selectable binding, is not provided, has no fallback."""
    CONFLICT = "conflicting bindings"
    """Several bindings remain and none is satisfied and strictly more specific than all others."""
    UNDETERMINED_ELEMENT = "set element on an unset axis"
    UNDETERMINED_MUTATOR = "mutator on an unset axis"
    MUTATOR_WITHOUT_DEFINITION = "mutator without a definition"
    """Mutators apply to a key that has no selected definition."""
    CYCLE = "dependency cycle"
    """The selected bindings depend on each other in a circle."""


@dataclass(frozen=True, slots=True)
class Issue:
    """One planning failure."""

    kind: IssueKind
    key: int
    bindings: tuple[int, ...]
    """The candidates in conflict, the undetermined element or mutator, or the mutators that lack
    a definition."""
    axis: int
    """The unset axis of an undetermined element or mutator, otherwise `NONE`."""
    cycle: tuple[int, ...]
    """The keys of a cycle; each depends on the next and the last on the first."""


@dataclass(frozen=True, slots=True)
class Solution:
    """The outcome of planning under one activation. Per-key tuples are indexed by key."""

    status: tuple[Status, ...]
    definition: tuple[int, ...]
    """The selected DEFINE binding of a key, or `NONE`."""
    mutators: tuple[tuple[int, ...], ...]
    """The applied mutators of a key, in declaration order."""
    members: tuple[tuple[int, ...], ...]
    """The elements of a set key and its retained weak elements, in declaration order."""
    order: tuple[int, ...]
    """The keys that are BOUND, IMPORTED or DELEGATED, every key after the keys it depends on:
    its present dependencies, its fallback, the targets of its retained weak elements. Among the
    keys that could come next, the one reached first comes first. When the issues hold a cycle,
    the keys on it and the keys that depend on it are left out."""
    parent: tuple[int, ...]
    """The key through which a key was first reached by an edge that requires it, else the key
    through which it was first reached; `NONE` for a root. An edge that closes a cycle is never a
    parent, so the parents form a forest also in a solution with a cycle."""
    undetermined: tuple[int, ...]
    """Definitions that were selected as sole candidates while one of their axes was unset.
    Completing the activation can remove them, never replace them."""
    issues: tuple[Issue, ...]
    """In the order in which their keys were first reached. A cycle is listed where the walk
    found it; a cycle through a weak element is found after the walk and listed last."""

    @property
    def ok(self) -> bool:
        """Whether planning succeeded."""
        return not self.issues

    def path(self, key: int) -> tuple[int, ...]:
        """Returns the keys from a root down to `key`, following `parent`."""
        upwards: list[int] = []
        at = key
        while at != NONE:
            upwards.append(at)
            assert len(upwards) <= len(self.parent), "the parents of a solution form a forest"
            at = self.parent[at]
        upwards.reverse()
        return tuple(upwards)


class Outcome(enum.Enum):
    """What the selection rule gives for one key under one activation."""

    SPLIT = enum.auto()
    """Split mode only: undecided until the axis `Resolution.split` has a choice."""
    BOUND = enum.auto()
    IMPORTED = enum.auto()
    DELEGATED = enum.auto()
    MISSING = enum.auto()
    """No selectable definition, no applied mutator, no fallback, not provided. Whether that is a
    failure depends on how the key is reached."""
    FAILED = enum.auto()


@dataclass(frozen=True, slots=True)
class Resolution:
    """The bindings of one key under one activation."""

    outcome: Outcome
    definition: int
    mutators: tuple[int, ...]
    members: tuple[int, ...]
    """Elements, and weak elements whose tags are satisfied: candidates, not yet members."""
    undetermined: bool
    """The definition was the sole candidate and one of its axes is unset."""
    issues: tuple[Issue, ...]
    split: int


def _split(axis: int) -> Resolution:
    return Resolution(Outcome.SPLIT, NONE, (), (), False, (), axis)


def _settled(
    outcome: Outcome, definition: int, mutators: tuple[int, ...], undetermined: bool
) -> Resolution:
    return Resolution(outcome, definition, mutators, (), undetermined, (), NONE)


def _failed(issues: list[Issue]) -> Resolution:
    return Resolution(Outcome.FAILED, NONE, (), (), False, tuple(issues), NONE)


def resolve(index: Index, key: int, activation: Activation, split_mode: bool) -> Resolution:
    """
    Applies the selection rule to one key.

    In split mode an undetermined binding is not decided: the outcome is SPLIT with the axis, and
    the caller examines every choice of it. That is how the verifier keeps its regions uniform.
    """
    problem = index.problem
    bindings = problem.bindings
    issues: list[Issue] = []

    if problem.is_set[key]:
        members: list[int] = []
        for element in index.elements[key]:
            state, axis = evaluate(bindings[element].tags, activation)
            if state is State.SATISFIED:
                members.append(element)
            elif state is State.UNDETERMINED:
                if split_mode:
                    return _split(axis)
                issues.append(Issue(IssueKind.UNDETERMINED_ELEMENT, key, (element,), axis, ()))
        if issues:
            return _failed(issues)
        return Resolution(Outcome.BOUND, NONE, (), tuple(members), False, (), NONE)

    # definitions: drop the contradicted ones
    valid: list[int] = []
    sole = State.SATISFIED
    for candidate in index.definitions[key]:
        state, axis = evaluate(bindings[candidate].tags, activation)
        if state is State.CONTRADICTED:
            continue
        if state is State.UNDETERMINED and split_mode:
            return _split(axis)
        valid.append(candidate)
        sole = state
    definition = NONE
    undetermined = False
    if len(valid) == 1:
        definition = valid[0]
        undetermined = sole is State.UNDETERMINED
    elif len(valid) > 1:
        # one binding wins iff its tags strictly include the tags of every other candidate and
        # all its axes are chosen
        for candidate in valid:
            tags = bindings[candidate].tags
            if evaluate(tags, activation)[0] is not State.SATISFIED:
                continue
            if all(
                other == candidate or strict_subset(bindings[other].tags, tags) for other in valid
            ):
                definition = candidate
                break
        if definition == NONE:
            issues.append(Issue(IssueKind.CONFLICT, key, tuple(valid), NONE, ()))

    mutators: list[int] = []
    for mutator in index.mutators[key]:
        state, axis = evaluate(bindings[mutator].tags, activation)
        if state is State.SATISFIED:
            mutators.append(mutator)
        elif state is State.UNDETERMINED:
            if split_mode:
                return _split(axis)
            issues.append(Issue(IssueKind.UNDETERMINED_MUTATOR, key, (mutator,), axis, ()))

    if issues:
        return _failed(issues)
    if definition != NONE:
        return _settled(Outcome.BOUND, definition, tuple(mutators), undetermined)
    if mutators:
        return _failed(
            [Issue(IssueKind.MUTATOR_WITHOUT_DEFINITION, key, tuple(mutators), NONE, ())]
        )
    if problem.fallback[key] != NONE:
        return _settled(Outcome.DELEGATED, NONE, (), False)
    if problem.provided[key]:
        return _settled(Outcome.IMPORTED, NONE, (), False)
    return _settled(Outcome.MISSING, NONE, (), False)


def dependencies(index: Index, key: int, resolution: Resolution, required: bool) -> Iterator[Dep]:
    """
    Yields the dependencies of a resolved key in declaration order, possibly with repetitions.

    A delegating key depends on its fallback, as strongly as the key itself is needed: `required`
    says whether something requires the key. A weak element is not a dependency.
    """
    problem = index.problem
    if resolution.outcome is Outcome.DELEGATED:
        yield Dep(problem.fallback[key], not required)
    elif resolution.outcome is Outcome.BOUND:
        bindings = problem.bindings
        if resolution.definition != NONE:
            yield from bindings[resolution.definition].deps
        for mutator in resolution.mutators:
            yield from bindings[mutator].deps
        for member in resolution.members:
            yield from bindings[member].deps


def solve(index: Index, activation: Activation) -> Solution:
    """
    Plans the roots under an activation, which may be partial.

    Planning does not stop at the first failure: a failed key is recorded and the keys reached
    through other bindings are still resolved. Raises `ValueError` for an activation that does not
    fit the problem.
    """
    check_activation(index.problem, activation)
    planning = _Planning(index, activation)
    return planning.solution()


class _Planning:
    """The state of one call of `solve`."""

    def __init__(self, index: Index, activation: Activation) -> None:
        keys = index.problem.keys
        self._index = index
        self._problem = index.problem
        self._activation = activation
        self._resolution: list[Resolution | None] = [None] * keys
        self._status = [Status.UNREACHED] * keys
        self._members: list[tuple[int, ...]] = [()] * keys
        self._parent = [NONE] * keys
        # something requires the key
        self._required = [False] * keys
        # the parent of the key is final: an edge that requires the key, or a required root
        self._anchored = [False] * keys
        # the keys in the order of their first reach, and the position of every key in it
        self._reached: list[int] = []
        self._reached_at = [NONE] * keys
        # the walk: the keys between a root and the key at hand, the position of a key on that
        # path, and the dependencies of each of them that are still to follow
        self._path: list[int] = []
        self._depth = [NONE] * keys
        self._frames: list[tuple[int, Iterator[Dep]]] = []
        # the order in which the walk left the keys
        self._left_at = [NONE] * keys
        self._left = 0
        self._undetermined: list[int] = []
        self._issues: list[Issue] = []

    def solution(self) -> Solution:
        self._walk()
        self._require_through_fallbacks()
        self._settle()
        self._retain_weak_elements()
        order = self._order()
        issues = [
            issue
            for issue in self._issues
            if issue.kind is not IssueKind.MISSING or self._required[issue.key]
        ]
        if len(order) < sum(status in PRESENT for status in self._status):
            issues.extend(self._cycles_through_weak_elements())
            assert any(issue.kind is IssueKind.CYCLE for issue in issues), (
                "keys that cannot be ordered are on a cycle or depend on one"
            )
        resolutions = self._resolution
        return Solution(
            status=tuple(self._status),
            definition=tuple(
                NONE if resolution is None else resolution.definition for resolution in resolutions
            ),
            mutators=tuple(
                () if resolution is None else resolution.mutators for resolution in resolutions
            ),
            members=tuple(self._members),
            order=tuple(order),
            parent=tuple(self._parent),
            undetermined=tuple(self._undetermined),
            issues=tuple(issues),
        )

    # ---- the walk from the roots: no weak reference is followed ----

    def _walk(self) -> None:
        for root in self._problem.roots:
            self._follow(NONE, Dep(root.key, root.optional))
            while self._frames:
                key, deps = self._frames[-1]
                dep = next(deps, None)
                if dep is not None:
                    self._follow(key, dep)
                    continue
                self._frames.pop()
                self._path.pop()
                self._depth[key] = NONE
                self._left_at[key] = self._left
                self._left += 1

    def _follow(self, source: int, dep: Dep) -> None:
        """Follows one edge: from `source`, which is `NONE` for a root, to the key of `dep`."""
        key = dep.key
        on_path = self._depth[key] != NONE
        if not dep.optional:
            self._required[key] = True
            if not on_path and not self._anchored[key]:
                self._anchored[key] = True
                self._parent[key] = source
        if on_path:
            # everything from the key to the end of the path is a cycle
            cycle = tuple(self._path[self._depth[key] :])
            self._issues.append(Issue(IssueKind.CYCLE, key, (), NONE, cycle))
            return
        if self._reached_at[key] != NONE:
            return
        self._reached_at[key] = len(self._reached)
        self._reached.append(key)
        if not self._anchored[key]:
            self._parent[key] = source

        resolution = resolve(self._index, key, self._activation, split_mode=False)
        self._resolution[key] = resolution
        self._issues.extend(resolution.issues)
        if resolution.outcome is Outcome.MISSING:
            # an issue only if something requires the key, which is known after the walk
            self._issues.append(Issue(IssueKind.MISSING, key, (), NONE, ()))
        if resolution.undetermined:
            self._undetermined.append(resolution.definition)
        self._depth[key] = len(self._path)
        self._path.append(key)
        required = self._required[key]
        self._frames.append((key, dependencies(self._index, key, resolution, required)))

    def _require_through_fallbacks(self) -> None:
        """
        A key that delegates was followed to its fallback when it was reached. If something
        required it only later, the fallback is required from here on.
        """
        fallback = self._problem.fallback
        for reached in self._reached:
            key = reached
            while self._required[key] and self._outcome(key) is Outcome.DELEGATED:
                stand_in = fallback[key]
                # the stand-in was left first unless the edge closes a cycle
                if not self._anchored[stand_in] and self._left_at[stand_in] < self._left_at[key]:
                    self._anchored[stand_in] = True
                    self._parent[stand_in] = key
                if self._required[stand_in]:
                    break
                self._required[stand_in] = True
                key = stand_in

    def _outcome(self, key: int) -> Outcome:
        resolution = self._resolution[key]
        assert resolution is not None, "only a reached key has an outcome"
        return resolution.outcome

    def _settle(self) -> None:
        """Gives every reached key its status."""
        status = self._status
        delegating: list[int] = []
        for key in self._reached:
            outcome = self._outcome(key)
            match outcome:
                case Outcome.BOUND:
                    status[key] = Status.BOUND
                case Outcome.IMPORTED:
                    status[key] = Status.IMPORTED
                case Outcome.DELEGATED:
                    status[key] = Status.DELEGATED
                    delegating.append(key)
                case Outcome.MISSING:
                    status[key] = Status.FAILED if self._required[key] else Status.ABSENT
                case Outcome.FAILED:
                    status[key] = Status.FAILED
                case Outcome.SPLIT:
                    raise AssertionError("planning does not resolve in split mode")
                case _:
                    assert_never(outcome)
        # a key that delegates to an absent key is absent itself
        fallback = self._problem.fallback
        settled = [False] * self._problem.keys
        for start in delegating:
            chain: list[int] = []
            key = start
            while status[key] is Status.DELEGATED and not settled[key]:
                settled[key] = True
                chain.append(key)
                key = fallback[key]
            # the chain ends at a key that does not delegate, or at one that is settled: a key of
            # an earlier chain, or one of this chain, which then delegates in a circle
            if status[key] is Status.ABSENT:
                for link in chain:
                    assert not self._required[link], "a required key is never absent"
                    status[link] = Status.ABSENT

    def _retain_weak_elements(self) -> None:
        """A weak element is a member iff the walk gave its target a value."""
        bindings = self._problem.bindings
        status = self._status
        for key in self._reached:
            resolution = self._resolution[key]
            assert resolution is not None
            if status[key] is Status.BOUND:
                self._members[key] = tuple(
                    member
                    for member in resolution.members
                    if bindings[member].kind is not Kind.WEAK_ELEMENT
                    or status[bindings[member].target] in PRESENT
                )

    # ---- the order of construction ----

    def _edges(self, key: int) -> Iterator[tuple[int, bool]]:
        """
        Yields what a present key needs before it, among the present keys, and whether the edge is
        a weak reference: first the dependencies in declaration order, then the weak references.
        """
        status = self._status
        resolution = self._resolution[key]
        assert resolution is not None
        if status[key] is Status.DELEGATED:
            stand_in = self._problem.fallback[key]
            if status[stand_in] in PRESENT:
                yield stand_in, False
            return
        for dep in dependencies(self._index, key, resolution, required=True):
            if status[dep.key] in PRESENT:
                yield dep.key, False
        bindings = self._problem.bindings
        for member in self._members[key]:
            if bindings[member].kind is Kind.WEAK_ELEMENT:
                yield bindings[member].target, True

    def _order(self) -> list[int]:
        """Orders the present keys; the keys on a cycle or behind one are left out."""
        keys = self._problem.keys
        present = [key for key in self._reached if self._status[key] in PRESENT]
        dependents: list[list[int]] = [[] for _ in range(keys)]
        waiting_for = [0] * keys
        for key in present:
            for target, _ in self._edges(key):
                dependents[target].append(key)
                waiting_for[key] += 1
        # positions in the order of first reach: ascending, so the list is a heap
        ready = [self._reached_at[key] for key in present if waiting_for[key] == 0]
        order: list[int] = []
        while ready:
            key = self._reached[heapq.heappop(ready)]
            order.append(key)
            for dependent in dependents[key]:
                waiting_for[dependent] -= 1
                if waiting_for[dependent] == 0:
                    heapq.heappush(ready, self._reached_at[dependent])
        return order

    def _cycles_through_weak_elements(self) -> list[Issue]:
        """
        Searches the present keys depth first, in the order of their first reach, and returns the
        cycles that hold a weak reference. The cycles without one were found by the walk.
        """
        issues: list[Issue] = []
        keys = self._problem.keys
        visited = [False] * keys
        depth = [NONE] * keys
        path: list[int] = []
        # per key of the path, the weak references among the edges of the path that lead to it
        weak_so_far: list[int] = []
        frames: list[tuple[int, Iterator[tuple[int, bool]]]] = []

        def enter(key: int, weak: int) -> None:
            visited[key] = True
            depth[key] = len(path)
            path.append(key)
            weak_so_far.append(weak)
            frames.append((key, self._edges(key)))

        for start in self._reached:
            if self._status[start] not in PRESENT or visited[start]:
                continue
            enter(start, 0)
            while frames:
                key, edges = frames[-1]
                edge = next(edges, None)
                if edge is None:
                    frames.pop()
                    path.pop()
                    weak_so_far.pop()
                    depth[key] = NONE
                    continue
                target, weak = edge
                at = depth[target]
                if at != NONE:
                    if weak or weak_so_far[-1] > weak_so_far[at]:
                        issues.append(Issue(IssueKind.CYCLE, target, (), NONE, tuple(path[at:])))
                elif not visited[target]:
                    enter(target, weak_so_far[-1] + weak)
        return issues
