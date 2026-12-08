"""
The problem that the solver decides, on integers: keys and axes are indices, a binding is a kind,
a conjunction of axis points and a list of dependencies.

Nothing here knows about Python types, callables or modules. The rules are those of the Go port
of distage (its `docs/activation-semantics.md`), extended by optional dependencies, optional roots
and weak set elements.
"""

import enum
from dataclasses import dataclass
from typing import Final, assert_never

UNSET: Final = -1
"""An axis without a choice in an activation."""

NONE: Final = -1
"""The absence of a key or of a binding."""

type Activation = tuple[int, ...]
"""A choice or `UNSET` for every axis of a problem."""


class Kind(enum.Enum):
    """What a binding does to its key."""

    DEFINE = enum.auto()
    """Provides the value of the key."""
    MUTATE = enum.auto()
    """Transforms the value that a DEFINE binding of the same key provided."""
    ELEMENT = enum.auto()
    """Adds one element to a set key."""
    WEAK_ELEMENT = enum.auto()
    """Adds the component of another key to a set key, if planning has that key without it."""


@dataclass(frozen=True, slots=True)
class Point:
    """One choice on one axis."""

    axis: int
    choice: int


@dataclass(frozen=True, slots=True)
class Dep:
    """A dependency on a key. An optional one is satisfied by the absence of the key."""

    key: int
    optional: bool


@dataclass(frozen=True, slots=True)
class Binding:
    """One alternative for a key."""

    key: int
    kind: Kind
    tags: tuple[Point, ...]
    """A conjunction of axis points, at most one per axis."""
    deps: tuple[Dep, ...]
    """What the binding needs. A mutator does not list its own key; a weak element lists nothing."""
    target: int
    """WEAK_ELEMENT: the key whose component is the element. Otherwise `NONE`."""


@dataclass(frozen=True, slots=True)
class Root:
    """A key that planning starts from. An optional one may turn out absent."""

    key: int
    optional: bool


@dataclass(frozen=True, slots=True)
class Problem:
    """A module as the solver sees it. Per-key tuples have length `keys`."""

    axes: tuple[int, ...]
    """The number of choices of every axis, each at least 1."""
    keys: int
    bindings: tuple[Binding, ...]
    """In declaration order; mutators and set elements are applied in this order."""
    is_set: tuple[bool, ...]
    """Set keys: such a key is always bound, to the elements that are active."""
    provided: tuple[bool, ...]
    """Keys that the surroundings supply when no binding does."""
    fallback: tuple[int, ...]
    """Per key, the key that stands in when nothing binds it, or `NONE`."""
    roots: tuple[Root, ...]


class State(enum.Enum):
    """A conjunction of points under an activation."""

    SATISFIED = enum.auto()
    """Every point is chosen."""
    CONTRADICTED = enum.auto()
    """The axis of some point has another choice."""
    UNDETERMINED = enum.auto()
    """Nothing contradicts, and the axis of some point is unset."""


def evaluate(tags: tuple[Point, ...], activation: Activation) -> tuple[State, int]:
    """Returns the state of `tags` under `activation` and, when undetermined, the first unset axis."""
    state, unset = State.SATISFIED, NONE
    for tag in tags:
        choice = activation[tag.axis]
        if choice == tag.choice:
            continue
        if choice != UNSET:
            return State.CONTRADICTED, NONE
        if state is State.SATISFIED:
            state, unset = State.UNDETERMINED, tag.axis
    return state, unset


def strict_subset(smaller: tuple[Point, ...], larger: tuple[Point, ...]) -> bool:
    """Reports `smaller ⊊ larger` for tag sets with at most one point per axis."""
    return len(smaller) < len(larger) and all(point in larger for point in smaller)


def is_complete(activation: Activation) -> bool:
    """Reports whether every axis has a choice."""
    return UNSET not in activation


def with_choice(activation: Activation, axis: int, choice: int) -> Activation:
    """Returns the activation with one axis set."""
    return activation[:axis] + (choice,) + activation[axis + 1 :]


@dataclass(frozen=True, slots=True)
class Index:
    """A validated problem with the bindings of every key, in declaration order."""

    problem: Problem
    definitions: tuple[tuple[int, ...], ...]
    mutators: tuple[tuple[int, ...], ...]
    elements: tuple[tuple[int, ...], ...]
    """ELEMENT and WEAK_ELEMENT bindings together."""


def index(problem: Problem) -> Index:
    """Validates a problem and indexes it. Raises `ValueError` naming every defect found."""
    keys = problem.keys
    if keys < 0:
        raise ValueError(f"the number of keys is negative: {keys}")
    lengths = (len(problem.is_set), len(problem.provided), len(problem.fallback))
    if lengths != (keys, keys, keys):
        raise ValueError(
            f"per-key tuples must have length {keys}: is_set {lengths[0]}, "
            f"provided {lengths[1]}, fallback {lengths[2]}"
        )
    errors: list[str] = []

    def is_key(key: int) -> bool:
        return 0 <= key < keys

    for axis, choices in enumerate(problem.axes):
        if choices < 1:
            errors.append(f"axis {axis} has no choices")
    for key, fallback in enumerate(problem.fallback):
        if fallback != NONE and (not is_key(fallback) or fallback == key):
            errors.append(f"key {key} has an invalid fallback {fallback}")
    for root in problem.roots:
        if not is_key(root.key):
            errors.append(f"root {root.key} is not a key")

    definitions: list[list[int]] = [[] for _ in range(keys)]
    mutators: list[list[int]] = [[] for _ in range(keys)]
    elements: list[list[int]] = [[] for _ in range(keys)]
    for at, binding in enumerate(problem.bindings):
        if not is_key(binding.key):
            errors.append(f"binding {at} has an invalid key {binding.key}")
            continue
        errors.extend(conjunction_defects(f"binding {at}", "tag", binding.tags, problem.axes))
        for dep in binding.deps:
            if not is_key(dep.key):
                errors.append(f"binding {at} depends on an invalid key {dep.key}")
        if binding.kind is not Kind.WEAK_ELEMENT and binding.target != NONE:
            errors.append(f"binding {at} has a target {binding.target} and is not a weak element")
        is_set = problem.is_set[binding.key]
        match binding.kind:
            case Kind.DEFINE:
                if is_set:
                    errors.append(f"binding {at} defines the set key {binding.key}")
                definitions[binding.key].append(at)
            case Kind.MUTATE:
                if is_set:
                    errors.append(f"binding {at} mutates the set key {binding.key}")
                mutators[binding.key].append(at)
            case Kind.ELEMENT:
                if not is_set:
                    errors.append(
                        f"binding {at} is an element of key {binding.key}, which is not a set"
                    )
                elements[binding.key].append(at)
            case Kind.WEAK_ELEMENT:
                if not is_set:
                    errors.append(
                        f"binding {at} is a weak element of key {binding.key}, which is not a set"
                    )
                if not is_key(binding.target):
                    errors.append(
                        f"binding {at} is a weak element with an invalid target {binding.target}"
                    )
                if binding.deps:
                    errors.append(f"binding {at} is a weak element and has dependencies")
                elements[binding.key].append(at)
            case _:
                assert_never(binding.kind)
    if errors:
        raise ValueError("\n".join(errors))
    return Index(
        problem=problem,
        definitions=tuple(tuple(group) for group in definitions),
        mutators=tuple(tuple(group) for group in mutators),
        elements=tuple(tuple(group) for group in elements),
    )


def conjunction_defects(
    owner: str, noun: str, points: tuple[Point, ...], axes: tuple[int, ...]
) -> list[str]:
    """Lists what is wrong with a conjunction of points: `owner` has it, `noun` names one point."""
    defects: list[str] = []
    seen: set[int] = set()
    for point in points:
        if not (0 <= point.axis < len(axes) and 0 <= point.choice < axes[point.axis]):
            defects.append(f"{owner} has an invalid {noun} {point.axis}:{point.choice}")
        elif point.axis in seen:
            defects.append(f"{owner} has two {noun}s on axis {point.axis}")
        seen.add(point.axis)
    return defects


def check_activation(problem: Problem, activation: Activation) -> None:
    """Raises `ValueError` unless the activation gives every axis a choice of that axis or `UNSET`."""
    if len(activation) != len(problem.axes):
        raise ValueError(
            f"activation has {len(activation)} axes, the problem has {len(problem.axes)}"
        )
    for axis, choice in enumerate(activation):
        if choice != UNSET and not 0 <= choice < problem.axes[axis]:
            raise ValueError(f"activation sets axis {axis} to an invalid choice {choice}")
