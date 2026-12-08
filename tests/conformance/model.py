"""
Small synthetic modules with named keys, axes and bindings: the form in which the recorded answers
of the Scala distage are kept, and a notation for hand-written cases. Test support.
"""

import enum
import random
from dataclasses import dataclass

from izumi.distage._solver import (
    NONE,
    UNSET,
    Binding,
    Compiled,
    Dep,
    Kind,
    Problem,
    Root,
    compile,
)
from izumi.distage._solver import Activation as SolverActivation
from izumi.distage._solver import Point as SolverPoint


@dataclass(frozen=True, slots=True)
class Point:
    """One choice on one axis, by name."""

    axis: str
    value: str

    def __str__(self) -> str:
        return f"{self.axis}:{self.value}"


class BindKind(enum.Enum):
    PLAIN = enum.auto()
    MUTATOR = enum.auto()
    SET_ELEMENT = enum.auto()


@dataclass(frozen=True, slots=True)
class Bind:
    """One binding of a model."""

    id: str
    kind: BindKind
    key: str
    """The key the binding is for; for a set element, the key of the set."""
    tags: tuple[Point, ...]
    deps: tuple[str, ...]


type Activation = dict[str, str]
"""A partial assignment of axes, by name."""


def activation_text(activation: Activation) -> str:
    if not activation:
        return "-"
    return ",".join(sorted(f"{axis}:{value}" for axis, value in activation.items()))


@dataclass(slots=True)
class Translation:
    """The names of a model against the integers of its solver problem."""

    problem: Problem
    compiled: Compiled
    keys: list[str]
    key_index: dict[str, int]
    axes: list[str]
    choices: list[dict[str, int]]

    def activation(self, activation: Activation) -> SolverActivation:
        """Converts a named activation to the solver's form."""
        out = [UNSET] * len(self.axes)
        for axis, value in activation.items():
            if axis not in self.axes:
                # an axis that no binding mentions cannot influence the plan
                continue
            at = self.axes.index(axis)
            if value not in self.choices[at]:
                raise ValueError(f"unknown choice {axis}:{value}")
            out[at] = self.choices[at][value]
        return tuple(out)


@dataclass(slots=True)
class Model:
    """A synthetic module."""

    id: str
    axes: dict[str, list[str]]
    """The choices of every axis, sorted. The Scala verifier infers them from the tags, so a
    generated model declares exactly the choices its bindings mention."""
    sets: list[str]
    binds: list[Bind]
    roots: list[str]

    def axis_names(self) -> list[str]:
        return sorted(self.axes)

    def activations(self, partial: bool) -> list[Activation]:
        """Enumerates the assignments of the axes. With `partial`, an axis may also be left
        without a choice."""
        activations: list[Activation] = [{}]
        for axis in self.axis_names():
            extended: list[Activation] = []
            for activation in activations:
                if partial:
                    extended.append(activation)
                for value in self.axes[axis]:
                    extended.append({**activation, axis: value})
            activations = extended
        return activations

    def translate(self) -> Translation:
        """Builds the solver problem of the model. Keys that the model only mentions as
        dependencies or roots exist in the problem without bindings."""
        keys: list[str] = []
        key_index: dict[str, int] = {}

        def key(name: str) -> int:
            if name not in key_index:
                key_index[name] = len(keys)
                keys.append(name)
            return key_index[name]

        axes = self.axis_names()
        choices = [{value: at for at, value in enumerate(self.axes[axis])} for axis in axes]
        sets = {key(name) for name in self.sets}
        kinds = {
            BindKind.PLAIN: Kind.DEFINE,
            BindKind.MUTATOR: Kind.MUTATE,
            BindKind.SET_ELEMENT: Kind.ELEMENT,
        }
        bindings: list[Binding] = []
        for bind in self.binds:
            bound = key(bind.key)
            tags: list[SolverPoint] = []
            for tag in bind.tags:
                if tag.axis not in axes:
                    raise ValueError(f"binding {bind.id}: unknown axis {tag.axis}")
                at = axes.index(tag.axis)
                if tag.value not in choices[at]:
                    raise ValueError(f"binding {bind.id}: unknown choice {tag}")
                tags.append(SolverPoint(at, choices[at][tag.value]))
            deps = tuple(Dep(key(dep), optional=False) for dep in bind.deps)
            bindings.append(Binding(bound, kinds[bind.kind], tuple(tags), deps, NONE))
        roots = tuple(Root(key(root), optional=False) for root in self.roots)
        problem = Problem(
            axes=tuple(len(self.axes[axis]) for axis in axes),
            keys=len(keys),
            bindings=tuple(bindings),
            is_set=tuple(at in sets for at in range(len(keys))),
            provided=(False,) * len(keys),
            fallback=(NONE,) * len(keys),
            roots=roots,
        )
        return Translation(problem, compile(problem), keys, key_index, axes, choices)


@dataclass(frozen=True, slots=True)
class GenOptions:
    """The shape of random models."""

    sets: bool
    mutators: bool
    max_keys: int
    max_axes: int


def generate(rng: random.Random, id: str, options: GenOptions) -> Model:
    """
    Builds a random acyclic model.

    Two shapes that upstream accepts are left out on purpose, because the solver defines them
    differently: set elements that share one implementation, and mutators of a key that may have
    no definition. Every mutated key has an untagged definition.
    """
    axis_names = [f"x{at}" for at in range(1 + rng.randrange(options.max_axes))]
    pool = {axis: [f"v{at}" for at in range(2 + rng.randrange(2))] for axis in axis_names}

    def tags(probability: float) -> tuple[Point, ...]:
        return tuple(
            Point(axis, rng.choice(pool[axis])) for axis in axis_names if rng.random() < probability
        )

    keys = 2 + rng.randrange(options.max_keys - 1)
    is_set = [options.sets and rng.random() < 0.25 for _ in range(keys)]

    def name(at: int) -> str:
        return f"s{at}" if is_set[at] else f"k{at}"

    def deps(at: int) -> tuple[str, ...]:
        return tuple(name(later) for later in range(at + 1, keys) if rng.random() < 0.35)

    model = Model(id=id, axes={}, sets=[], binds=[], roots=[])

    def bind(prefix: str, kind: BindKind, at: int, tagged: float | None) -> None:
        bind_tags = () if tagged is None else tags(tagged)
        model.binds.append(
            Bind(f"{prefix}{len(model.binds) + 1}", kind, name(at), bind_tags, deps(at))
        )

    for at in range(keys):
        if is_set[at]:
            model.sets.append(name(at))
            for _ in range(rng.randrange(4)):
                bind("e", BindKind.SET_ELEMENT, at, 0.35)
        elif options.mutators and rng.random() < 0.25:
            bind("b", BindKind.PLAIN, at, None)
            for _ in range(rng.randrange(3)):  # tagged alternatives beside the default
                bind("b", BindKind.PLAIN, at, 0.45)
            for _ in range(1 + rng.randrange(2)):
                bind("m", BindKind.MUTATOR, at, 0.3)
        else:
            for _ in range(rng.randrange(5)):
                bind("b", BindKind.PLAIN, at, 0.45)
    model.roots.append(name(0))
    if keys > 2 and rng.random() < 0.3:
        model.roots.append(name(1))
    for made in model.binds:
        for tag in made.tags:
            declare(model, tag.axis, tag.value)
    return model


def declare(model: Model, axis: str, *values: str) -> None:
    """Adds choices to an axis of the model, which stays sorted."""
    model.axes[axis] = sorted({*model.axes.get(axis, []), *values})
