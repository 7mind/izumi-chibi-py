"""
Planning written a second time, as fixed points over all keys and without regard to cost: what
the walk of the solver is compared with on small problems. Test support.
"""

from dataclasses import dataclass

from izumi.distage._solver import (
    NONE,
    UNSET,
    Activation,
    Dep,
    IssueKind,
    Kind,
    Point,
    Problem,
    Status,
)

type IssueIdentity = tuple[IssueKind, int, tuple[int, ...]]

PRESENT = (Status.BOUND, Status.IMPORTED, Status.DELEGATED)


@dataclass(slots=True)
class Expected:
    """What planning must give."""

    status: list[Status]
    definition: list[int]
    mutators: list[tuple[int, ...]]
    members: list[tuple[int, ...]]
    issues: set[IssueIdentity]
    """The issues that are not cycles."""
    cyclic: bool
    required: list[bool]
    edges: list[list[int]]
    """Per present key, what must be constructed before it."""
    order: list[int]
    """The order of construction, without the keys on a cycle and those that depend on one."""
    first_reach: list[int]
    """The reached keys in the order in which a depth-first walk from the roots meets them."""


@dataclass(slots=True)
class _Selection:
    definition: int
    mutators: tuple[int, ...]
    members: tuple[int, ...]
    issues: list[IssueIdentity]
    unbound: bool


def _holds(tags: tuple[Point, ...], activation: Activation) -> bool:
    return all(activation[tag.axis] == tag.choice for tag in tags)


def _contradicted(tags: tuple[Point, ...], activation: Activation) -> bool:
    return any(activation[tag.axis] not in (UNSET, tag.choice) for tag in tags)


def _select(problem: Problem, key: int, activation: Activation) -> _Selection:
    """The selection rule, as docs/activation-semantics.md of the Go port states it."""
    mine = [at for at, binding in enumerate(problem.bindings) if binding.key == key]
    tags = {at: problem.bindings[at].tags for at in mine}
    kind = {at: problem.bindings[at].kind for at in mine}
    alive = [at for at in mine if not _contradicted(tags[at], activation)]
    issues: list[IssueIdentity] = []
    if problem.is_set[key]:
        issues.extend(
            (IssueKind.UNDETERMINED_ELEMENT, key, (at,))
            for at in alive
            if not _holds(tags[at], activation)
        )
        return _Selection(NONE, (), tuple(alive), issues, unbound=False)
    candidates = [at for at in alive if kind[at] is Kind.DEFINE]
    definition = NONE
    if len(candidates) == 1:
        definition = candidates[0]
    elif candidates:
        winners = [
            at
            for at in candidates
            if _holds(tags[at], activation)
            and all(other == at or set(tags[other]) < set(tags[at]) for other in candidates)
        ]
        if winners:
            (definition,) = winners
        else:
            issues.append((IssueKind.CONFLICT, key, tuple(candidates)))
    mutators = tuple(at for at in alive if kind[at] is Kind.MUTATE and _holds(tags[at], activation))
    issues.extend(
        (IssueKind.UNDETERMINED_MUTATOR, key, (at,))
        for at in alive
        if kind[at] is Kind.MUTATE and not _holds(tags[at], activation)
    )
    if not issues and definition == NONE and mutators:
        issues.append((IssueKind.MUTATOR_WITHOUT_DEFINITION, key, mutators))
    return _Selection(definition, mutators, (), issues, unbound=definition == NONE and not issues)


def expect(problem: Problem, activation: Activation) -> Expected:
    keys = range(problem.keys)
    bindings = problem.bindings
    selection = [_select(problem, key, activation) for key in keys]
    delegates = [
        selection[key].unbound and problem.fallback[key] != NONE and not problem.is_set[key]
        for key in keys
    ]

    def needs(key: int) -> list[Dep]:
        chosen = selection[key]
        if chosen.issues:
            return []
        selected = [*chosen.mutators, *chosen.members]
        if chosen.definition != NONE:
            selected.insert(0, chosen.definition)
        return [dep for at in selected for dep in bindings[at].deps]

    # what the roots reach
    reached = {root.key for root in problem.roots}
    grown = True
    while grown:
        before = len(reached)
        for key in list(reached):
            reached.update(dep.key for dep in needs(key))
            if delegates[key]:
                reached.add(problem.fallback[key])
        grown = len(reached) > before

    # what something requires
    required = {root.key for root in problem.roots if not root.optional}
    required.update(dep.key for key in reached for dep in needs(key) if not dep.optional)
    grown = True
    while grown:
        before = len(required)
        required.update(problem.fallback[key] for key in list(required) if delegates[key])
        grown = len(required) > before

    status = [Status.UNREACHED] * problem.keys
    issues: set[IssueIdentity] = set()
    for key in reached:
        chosen = selection[key]
        issues.update(chosen.issues)
        if chosen.issues:
            status[key] = Status.FAILED
        elif not chosen.unbound:
            status[key] = Status.BOUND
        elif delegates[key]:
            status[key] = Status.DELEGATED
        elif problem.provided[key]:
            status[key] = Status.IMPORTED
        elif key in required:
            status[key] = Status.FAILED
            issues.add((IssueKind.MISSING, key, ()))
        else:
            status[key] = Status.ABSENT
    # a key that delegates to an absent key is absent
    grown = True
    while grown:
        grown = False
        for key in reached:
            if status[key] is Status.DELEGATED and status[problem.fallback[key]] is Status.ABSENT:
                status[key] = Status.ABSENT
                grown = True

    members: list[tuple[int, ...]] = [()] * problem.keys
    edges: list[list[int]] = [[] for _ in keys]
    for key in reached:
        if status[key] is Status.DELEGATED:
            edges[key] = [problem.fallback[key]]
        if status[key] is not Status.BOUND:
            continue
        members[key] = tuple(
            at
            for at in selection[key].members
            if bindings[at].kind is not Kind.WEAK_ELEMENT or status[bindings[at].target] in PRESENT
        )
        edges[key] = [dep.key for dep in needs(key)]
        edges[key].extend(
            bindings[at].target for at in members[key] if bindings[at].kind is Kind.WEAK_ELEMENT
        )
    for key in keys:
        edges[key] = [target for target in edges[key] if status[target] in PRESENT]

    # the keys in the order in which a depth-first walk from the roots meets them
    first_reach: list[int] = []

    def walk(key: int) -> None:
        if key not in first_reach:
            first_reach.append(key)
            if delegates[key]:
                walk(problem.fallback[key])
            for dep in needs(key):
                walk(dep.key)

    for root in problem.roots:
        walk(root.key)
    assert set(first_reach) == reached

    # the order of construction: of the keys that wait for nothing, the one reached first
    waiting = {key for key in reached if status[key] in PRESENT}
    order: list[int] = []
    while True:
        ready = [key for key in waiting if not any(target in waiting for target in edges[key])]
        if not ready:
            break
        chosen_key = min(ready, key=first_reach.index)
        order.append(chosen_key)
        waiting.remove(chosen_key)

    bound = [status[key] is Status.BOUND for key in keys]
    return Expected(
        status=status,
        definition=[selection[key].definition if bound[key] else NONE for key in keys],
        mutators=[selection[key].mutators if bound[key] else () for key in keys],
        members=members,
        issues=issues,
        cyclic=bool(waiting),
        required=[key in required for key in keys],
        edges=edges,
        order=order,
        first_reach=first_reach,
    )
