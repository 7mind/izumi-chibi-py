"""
Verification: does planning the roots succeed under every permitted complete activation?

The activations are not enumerated. The method is that of the Go port of distage (its
`docs/activation-semantics.md`, "Verification"), extended by optional dependencies, optional roots
and weak set elements.
"""

import heapq
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Final, Self

from izumi.distage._solver.problem import (
    NONE,
    UNSET,
    Activation,
    Index,
    Kind,
    Point,
    State,
    conjunction_defects,
    evaluate,
    with_choice,
)
from izumi.distage._solver.solve import (
    Issue,
    IssueKind,
    Outcome,
    Resolution,
    dependencies,
    resolve,
)

DEFAULT_BUDGET: Final = 4_000_000
"""The pairs of a key and a partial activation that verification examines before it gives up."""


@dataclass(frozen=True, slots=True)
class Finding:
    """A failure of planning together with the activations under which it occurs."""

    issue: Issue
    cube: Activation
    """A partial activation: under every permitted complete activation that agrees with it,
    planning the roots fails with this issue. It has a choice only on the axes that matter."""
    example: Activation
    """One such complete activation."""
    regions: int
    """The partial activations under which the issue was found; `cube` is the first. They may
    overlap. A finding that is passed to `VerifyOptions.on_finding` counts itself: 1."""


@dataclass(frozen=True, slots=True)
class VerifyOptions:
    """What `Compiled.verify` takes besides the problem."""

    excluded: tuple[tuple[Point, ...], ...] = ()
    """Forbidden conjunctions of axis points. A complete activation that has all the points of
    one of them is not permitted and is not examined."""
    budget: int = DEFAULT_BUDGET
    """The pairs of a key and a partial activation that may be examined."""
    on_finding: Callable[[Finding], None] | None = None
    """Receives every finding as it is made, before duplicates are dropped."""


@dataclass(frozen=True, slots=True)
class Verdict:
    """The outcome of verification."""

    findings: tuple[Finding, ...]
    """The failures, one per distinct issue."""
    reached: tuple[bool, ...]
    """Per key: planning reaches it under some permitted complete activation."""
    used: tuple[bool, ...]
    """Per binding: planning selects it under some permitted complete activation. A weak element
    counts as selected wherever its set is reached and its tags hold."""
    unused: tuple[int, ...]
    """The bindings that are never selected although they could be: the key is reached under some
    permitted complete activation, and some permitted complete activation satisfies the tags of
    the binding. A binding whose tags the exclusions forbid altogether is not listed, and neither
    is a weak element. Empty when the verdict is incomplete."""
    incomplete: bool
    """The budget was exhausted. The absence of findings then proves nothing."""
    examined: int
    """The pairs of a key and a partial activation that were examined."""

    @property
    def ok(self) -> bool:
        """Whether verification finished and found no failure."""
        return not self.incomplete and not self.findings


def verify(index: Index, options: VerifyOptions) -> Verdict:
    """
    Decides whether planning the roots succeeds under every permitted complete activation, without
    enumerating the activations.

    For every key it computes the partial activations under which planning reaches the key, each
    with a flag: something requires the key there. A partial activation is refined only on the
    axes that the bindings of the key itself test, and one that a more general one covers is
    dropped. The selection of a key under a partial activation that needs no further refinement
    holds for all its completions, so the dependencies of the selected bindings are reached under
    it too. Cycles are searched for afterwards, among the keys that can depend on each other at
    all.

    Raises `ValueError` for invalid options. A verdict with `incomplete` set means that the
    budget was exhausted.
    """
    axes = index.problem.axes
    for at, conjunction in enumerate(options.excluded):
        if not conjunction:
            raise ValueError(f"exclusion {at} is empty: it would forbid every activation")
        defects = conjunction_defects(f"exclusion {at}", "point", conjunction, axes)
        if defects:
            raise ValueError("\n".join(defects))
    if options.budget < 0:
        raise ValueError("the budget is negative")
    return _Verifier(index, options).verdict()


@dataclass(frozen=True, slots=True)
class _Cube:
    """A partial activation, and the same packed into two integers so that two of them compare in
    a few operations. Every axis has a field of bits."""

    choices: Activation
    decided: int
    """All bits of the field of every axis that has a choice."""
    packed: int
    """The choices, each in the field of its axis."""

    def subsumes(self, specific: Self) -> bool:
        """Reports that every complete activation that agrees with `specific` agrees with this."""
        decided = self.decided
        return specific.decided & decided == decided and specific.packed & decided == self.packed


@dataclass(slots=True)
class _Entry:
    """One partial activation under which a key is reached."""

    cube: _Cube
    required: bool
    """Under every permitted completion of the cube something requires the key."""
    examined: bool


@dataclass(frozen=True, slots=True)
class _Refine:
    """A question about a cube has no single answer before this axis has a choice."""

    axis: int


# the two kinds of step of the search for cycles
_ENTER: Final = True
_LEAVE: Final = False


class _Verifier:
    """The state of one call of `verify`."""

    def __init__(self, index: Index, options: VerifyOptions) -> None:
        problem = index.problem
        keys = problem.keys
        self._index = index
        self._problem = problem
        self._options = options
        # the field of every axis in a packed cube: its lowest bit and all its bits
        self._shift: list[int] = []
        self._field: list[int] = []
        # the axis whose field starts at a bit
        self._axis_at: dict[int, int] = {}
        bits = 0
        for axis, choices in enumerate(problem.axes):
            width = max(1, (choices - 1).bit_length())
            self._shift.append(bits)
            self._field.append(((1 << width) - 1) << bits)
            self._axis_at[bits] = axis
            bits += width
        self._examined = 0
        self._stopped = False
        self._findings: list[Finding] = []
        self._regions: list[int] = []
        # the identity of an issue -> its position in the findings
        self._seen: dict[tuple[IssueKind, int, tuple[int, ...], tuple[int, ...]], int] = {}
        self._reached = [False] * keys
        self._used = [False] * len(problem.bindings)
        # per key, the partial activations under which the key is reached, as an antichain: no
        # entry covers another
        self._reach: list[list[_Entry]] = [[] for _ in range(keys)]
        # the union of all possible dependencies of a key, and its weak references
        self._successors: list[tuple[int, ...]] = []
        self._weak_successors: list[tuple[int, ...]] = []
        # orders the keys so that, cycles apart, a key comes before what it may depend on
        self._rank = [0] * keys
        self._queue: list[tuple[int, int]] = []
        self._queued = [False] * keys

    def verdict(self) -> Verdict:
        problem = self._problem
        self._collect_successors()
        self._rank_keys()
        empty = _Cube((UNSET,) * len(problem.axes), 0, 0)
        for root in problem.roots:
            self._add(root.key, empty, not root.optional)
        while self._queue and not self._stopped:
            _, key = heapq.heappop(self._queue)
            self._queued[key] = False
            todo: list[_Entry] = []
            for entry in self._reach[key]:
                if not entry.examined:
                    entry.examined = True
                    todo.append(entry)
            for entry in todo:
                self._examine(key, entry.cube, entry.required)
        if not self._stopped:
            self._search_cycles()
        unused: list[int] = []
        if not self._stopped:
            for at, binding in enumerate(problem.bindings):
                if (
                    not self._reached[binding.key]
                    or self._used[at]
                    or binding.kind is Kind.WEAK_ELEMENT
                ):
                    continue
                # could the binding apply at all, as far as the exclusions go?
                cube: list[int] = [UNSET] * len(problem.axes)
                for tag in binding.tags:
                    cube[tag.axis] = tag.choice
                if self._permitted(tuple(cube)) is not None:
                    unused.append(at)
        return Verdict(
            findings=tuple(
                Finding(finding.issue, finding.cube, finding.example, regions)
                for finding, regions in zip(self._findings, self._regions, strict=True)
            ),
            reached=tuple(self._reached),
            used=tuple(self._used),
            unused=tuple(unused),
            incomplete=self._stopped,
            examined=self._examined,
        )

    # ---- the keys ----

    def _collect_successors(self) -> None:
        index = self._index
        problem = self._problem
        for key in range(problem.keys):
            strong: dict[int, None] = {}
            weak: dict[int, None] = {}
            for group in (index.definitions[key], index.mutators[key], index.elements[key]):
                for at in group:
                    binding = problem.bindings[at]
                    for dep in binding.deps:
                        strong[dep.key] = None
                    if binding.kind is Kind.WEAK_ELEMENT:
                        weak[binding.target] = None
            if problem.fallback[key] != NONE:
                strong[problem.fallback[key]] = None
            self._successors.append(tuple(strong))
            self._weak_successors.append(tuple(weak))

    def _rank_keys(self) -> None:
        """Ranks the keys in the reverse postorder of a depth-first walk from the roots."""
        successors = self._successors
        visited = [False] * self._problem.keys
        postorder: list[int] = []
        for root in self._problem.roots:
            if visited[root.key]:
                continue
            visited[root.key] = True
            frames: list[tuple[int, Iterator[int]]] = [(root.key, iter(successors[root.key]))]
            while frames:
                key, rest = frames[-1]
                for successor in rest:
                    if not visited[successor]:
                        visited[successor] = True
                        frames.append((successor, iter(successors[successor])))
                        break
                else:
                    frames.pop()
                    postorder.append(key)
        for at, key in enumerate(postorder):
            self._rank[key] = len(postorder) - 1 - at

    # ---- the partial activations under which a key is reached ----

    def _refined(self, cube: _Cube, axis: int, choice: int) -> _Cube:
        """Returns the cube with a choice on an axis that it leaves open."""
        return _Cube(
            with_choice(cube.choices, axis, choice),
            cube.decided | self._field[axis],
            cube.packed | choice << self._shift[axis],
        )

    def _add(self, key: int, cube: _Cube, required: bool) -> None:
        """Records that a key is reached under a partial activation."""
        entries = self._reach[key]
        decided, packed = cube.decided, cube.packed
        covering = False
        # most of the time of a large verification goes here: `_Cube.subsumes` is written out
        for entry in entries:
            other = entry.cube
            there = other.decided
            if (
                decided & there == there
                and packed & there == other.packed
                and (entry.required or not required)
            ):
                return  # nothing new
            if there & decided == decided and other.packed & decided == packed:
                covering = True
        if covering:
            # drop the entries inside the new cube: all of them if the new entry is required,
            # the optional ones if it is optional
            entries[:] = [
                entry
                for entry in entries
                if not ((required or not entry.required) and cube.subsumes(entry.cube))
            ]
        entries.append(_Entry(cube, required, examined=False))
        if not self._queued[key]:
            self._queued[key] = True
            heapq.heappush(self._queue, (self._rank[key], key))

    def _covers(self, cube: Activation) -> bool:
        """Reports that one exclusion forbids every completion of the cube."""
        for conjunction in self._options.excluded:
            if evaluate(conjunction, cube)[0] is State.SATISFIED:
                return True
        return False

    def _permitted(self, cube: Activation) -> Activation | None:
        """Finds a complete activation inside the cube that no exclusion forbids."""
        for conjunction in self._options.excluded:
            state, axis = evaluate(conjunction, cube)
            if state is State.SATISFIED:
                return None
            if state is State.UNDETERMINED:
                # The conjunction can still forbid completions of the cube. That several
                # conjunctions forbid all of them together is found only by deciding their axes.
                for choice in range(self._problem.axes[axis]):
                    complete = self._permitted(with_choice(cube, axis, choice))
                    if complete is not None:
                        return complete
                return None
        # every conjunction is contradicted: all completions are permitted
        return tuple(0 if choice == UNSET else choice for choice in cube)

    def _spend(self) -> bool:
        """Takes one unit of the budget; reports False when there is none left."""
        if self._stopped:
            return False
        if self._examined >= self._options.budget:
            self._stopped = True
            return False
        self._examined += 1
        return True

    def _report(self, issue: Issue, cube: _Cube, example: Activation) -> None:
        finding = Finding(issue, cube.choices, example, regions=1)
        if self._options.on_finding is not None:
            self._options.on_finding(finding)
        identity = (issue.kind, issue.key, issue.bindings, issue.cycle)
        at = self._seen.get(identity)
        if at is None:
            self._seen[identity] = len(self._findings)
            self._findings.append(finding)
            self._regions.append(1)
        else:
            self._regions[at] += 1

    def _examine(self, key: int, cube: _Cube, required: bool) -> None:
        """Resolves a key that is reached under the cube. Recurses once per axis at most."""
        if self._covers(cube.choices) or not self._spend():
            return
        resolution = resolve(self._index, key, cube.choices, split_mode=True)
        if resolution.outcome is Outcome.SPLIT:
            for choice in range(self._problem.axes[resolution.split]):
                self._examine(key, self._refined(cube, resolution.split, choice), required)
            return
        # The cube may be forbidden as a whole although no single exclusion covers it. Then
        # nothing is known here: neither a failure nor that the dependencies are reached.
        example = self._permitted(cube.choices)
        if example is None:
            return
        self._reached[key] = True
        if resolution.outcome is Outcome.FAILED:
            for issue in resolution.issues:
                self._report(issue, cube, example)
            return
        if resolution.outcome is Outcome.MISSING:
            # absent where nothing requires the key, and then whoever reaches it goes without
            if required:
                self._report(Issue(IssueKind.MISSING, key, (), NONE, ()), cube, example)
            return
        used = self._used
        if resolution.definition != NONE:
            used[resolution.definition] = True
        for mutator in resolution.mutators:
            used[mutator] = True
        for member in resolution.members:
            used[member] = True
        # the dependencies are reached wherever this selection holds
        for dep in dependencies(self._index, key, resolution, required):
            self._add(dep.key, cube, not dep.optional)

    # ---- cycles ----

    def _components(self) -> tuple[list[int], list[bool]]:
        """
        Returns the strongly connected components of the union of all possible dependencies and
        weak references among the reached keys, as a component number per key, and whether a
        component can hold a cycle at all.
        """
        keys = self._problem.keys
        reach = self._reach
        edges = [
            strong + weak
            for strong, weak in zip(self._successors, self._weak_successors, strict=True)
        ]
        component = [NONE] * keys
        number = [NONE] * keys
        low = [0] * keys
        waiting = [False] * keys
        loops = [False] * keys
        stack: list[int] = []
        cyclic: list[bool] = []
        numbered = 0
        for start in range(keys):
            if not reach[start] or number[start] != NONE:
                continue
            number[start] = low[start] = numbered
            numbered += 1
            stack.append(start)
            waiting[start] = True
            frames: list[tuple[int, Iterator[int]]] = [(start, iter(edges[start]))]
            while frames:
                key, rest = frames[-1]
                descended = False
                for successor in rest:
                    if not reach[successor]:
                        continue
                    if successor == key:
                        loops[key] = True
                    elif number[successor] == NONE:
                        number[successor] = low[successor] = numbered
                        numbered += 1
                        stack.append(successor)
                        waiting[successor] = True
                        frames.append((successor, iter(edges[successor])))
                        descended = True
                        break
                    elif waiting[successor]:
                        low[key] = min(low[key], number[successor])
                if descended:
                    continue
                frames.pop()
                if frames:
                    above = frames[-1][0]
                    low[above] = min(low[above], low[key])
                if low[key] != number[key]:
                    continue
                size = 0
                while True:
                    top = stack.pop()
                    waiting[top] = False
                    component[top] = len(cyclic)
                    size += 1
                    if top == key:
                        break
                cyclic.append(size > 1 or loops[key])
        return component, cyclic

    def _search_cycles(self) -> None:
        """
        Searches the components that can hold a cycle for one that some permitted complete
        activation realises.

        The search goes depth first from every key of such a component under every partial
        activation that reaches the key, refining the activation as `_examine` does. A key that is
        met again on the current path closes a cycle under the activation at hand. A key whose
        search under a partial activation is finished is not searched again under anything that
        this one subsumes: as in a depth-first search of a single graph, every cycle through it
        was met while it was on the path.
        """
        component, cyclic = self._components()
        keys = self._problem.keys
        axes = self._problem.axes
        done: list[list[_Cube]] = [[] for _ in range(keys)]
        on_path = [False] * keys
        path: list[int] = []
        # what is still to do, last first: enter a key under a cube, or leave the key that the
        # path ends with
        steps: list[tuple[bool, int, _Cube]] = []

        for start in range(keys):
            if self._stopped:
                break
            if component[start] == NONE or not cyclic[component[start]]:
                continue
            for entry in self._reach[start]:
                steps.append((_ENTER, start, entry.cube))
                while steps:
                    step, key, cube = steps.pop()
                    if step is _LEAVE:
                        path.pop()
                        on_path[key] = False
                        if not self._stopped:
                            done[key].append(cube)
                        continue
                    if any(finished.subsumes(cube) for finished in done[key]):
                        continue
                    if on_path[key]:
                        example = self._permitted(cube.choices)
                        if example is not None:
                            cycle = path[path.index(key) :]
                            self._report(_cycle_issue(cycle), cube, example)
                        continue
                    if self._covers(cube.choices) or not self._spend():
                        continue
                    resolution = resolve(self._index, key, cube.choices, split_mode=True)
                    edges: list[int] | _Refine
                    if resolution.outcome is Outcome.SPLIT:
                        edges = _Refine(resolution.split)
                    else:
                        edges = self._edges_inside(key, resolution, cube, component)
                    if isinstance(edges, _Refine):
                        for choice in reversed(range(axes[edges.axis])):
                            steps.append((_ENTER, key, self._refined(cube, edges.axis, choice)))
                        continue
                    on_path[key] = True
                    path.append(key)
                    steps.append((_LEAVE, key, cube))
                    for target in reversed(edges):
                        steps.append((_ENTER, target, cube))

    def _edges_inside(
        self, key: int, resolution: Resolution, cube: _Cube, component: list[int]
    ) -> list[int] | _Refine:
        """
        Returns the keys of the component of `key` that the search goes on to under the cube: the
        dependencies of the key, then the targets of its weak elements. Asks for a refinement when
        a target is reached under some completions of the cube only.

        Planning retains a weak element iff its target is reached without it and has a value. The
        search asks only whether the target is reached: one without a value has no dependencies,
        or delegates along fallbacks that end in a key without any, so no cycle goes through it.
        """
        inside = component[key]
        edges = [
            dep.key
            for dep in dependencies(self._index, key, resolution, required=True)
            if component[dep.key] == inside
        ]
        bindings = self._problem.bindings
        for member in resolution.members:
            binding = bindings[member]
            if binding.kind is not Kind.WEAK_ELEMENT or component[binding.target] != inside:
                continue
            reached = self._reached_under(binding.target, cube)
            if isinstance(reached, _Refine):
                return reached
            if reached:
                edges.append(binding.target)
        return edges

    def _reached_under(self, key: int, cube: _Cube) -> bool | _Refine:
        """
        Decides whether the key is reached under the permitted completions of the cube: under all
        of them, under none, or only under some, and then on which axis they differ.
        """
        refine = NONE
        for entry in self._reach[key]:
            reached = entry.cube
            if (reached.packed ^ cube.packed) & reached.decided & cube.decided:
                continue  # they disagree on an axis: no completion in common
            beyond = reached.decided & ~cube.decided
            if not beyond:
                return True  # the entry subsumes the cube
            if refine == NONE:
                # the lowest axis that the entry decides and the cube leaves open
                refine = self._axis_at[(beyond & -beyond).bit_length() - 1]
        return False if refine == NONE else _Refine(refine)


def _cycle_issue(keys: list[int]) -> Issue:
    """Describes a cycle with its smallest key first, so that one cycle found from different keys
    is one issue."""
    start = keys.index(min(keys))
    rotated = tuple(keys[start:] + keys[:start])
    return Issue(IssueKind.CYCLE, rotated[0], (), NONE, rotated)
