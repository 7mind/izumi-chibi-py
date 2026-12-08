"""A small notation for hand-written models and problems. Test support."""

from izumi.distage._solver import (
    NONE,
    Binding,
    Compiled,
    Dep,
    Kind,
    Point,
    Problem,
    Root,
    Solution,
    compile,
)
from tests.conformance import model as named
from tests.conformance.protocol import UPSTREAM_REFUSES, upstream_view

# ---- models with names, as the Go tests write them ----


def points(text: str) -> tuple[named.Point, ...]:
    """Reads "axis:value axis:value"."""
    return tuple(named.Point(*item.split(":")) for item in text.split())


def activation(text: str) -> named.Activation:
    return {point.axis: point.value for point in points(text)}


def definition(id: str, key: str, tags: str, *deps: str) -> named.Bind:
    return named.Bind(id, named.BindKind.PLAIN, key, points(tags), deps)


def mutator(id: str, key: str, tags: str, *deps: str) -> named.Bind:
    return named.Bind(id, named.BindKind.MUTATOR, key, points(tags), deps)


def element(id: str, key: str, tags: str, *deps: str) -> named.Bind:
    return named.Bind(id, named.BindKind.SET_ELEMENT, key, points(tags), deps)


def model(roots: str, sets: str, *binds: named.Bind) -> named.Model:
    """Builds a model whose axes have exactly the choices that its bindings mention."""
    built = named.Model(id="m", axes={}, sets=sets.split(), binds=list(binds), roots=roots.split())
    for bind in binds:
        for tag in bind.tags:
            named.declare(built, tag.axis, tag.value)
    return built


def plan(built: named.Model, text: str) -> tuple[named.Translation, Solution]:
    """Plans a model under an activation written as text."""
    chosen = activation(text)
    # a choice that the bindings do not mention is still a choice of the axis
    for axis, value in chosen.items():
        if axis in built.axes:
            named.declare(built, axis, value)
    translation = built.translate()
    return translation, translation.compiled.solve(translation.activation(chosen))


def render(built: named.Model, translation: named.Translation, solution: Solution) -> str:
    """Prints a solution compactly: "FAIL", or "key=id" selections, "set=[a+b]" and "import:key"
    in sorted order."""
    view = upstream_view(built, translation, solution)
    if view == UPSTREAM_REFUSES:
        return "FAIL"
    parts: list[str] = []
    for section in view.removeprefix("OK ").split():
        name, _, body = section.partition("=")
        if not body:
            continue
        if name == "imports":
            parts.extend(f"import:{item}" for item in body.split(","))
        else:
            parts.extend(body.split(";"))
    return " ".join(sorted(parts))


# ---- problems on integers, for what the models cannot say ----


def need(key: int) -> Dep:
    return Dep(key, optional=False)


def want(key: int) -> Dep:
    """An optional dependency."""
    return Dep(key, optional=True)


def at(axis: int, choice: int) -> Point:
    return Point(axis, choice)


def define(key: int, *deps: Dep, tags: tuple[Point, ...] = ()) -> Binding:
    return Binding(key, Kind.DEFINE, tags, deps, NONE)


def mutate(key: int, *deps: Dep, tags: tuple[Point, ...] = ()) -> Binding:
    return Binding(key, Kind.MUTATE, tags, deps, NONE)


def member(key: int, *deps: Dep, tags: tuple[Point, ...] = ()) -> Binding:
    return Binding(key, Kind.ELEMENT, tags, deps, NONE)


def weak(key: int, target: int, tags: tuple[Point, ...] = ()) -> Binding:
    return Binding(key, Kind.WEAK_ELEMENT, tags, (), target)


def problem(
    keys: int,
    roots: tuple[Dep, ...],
    *bindings: Binding,
    axes: tuple[int, ...] = (),
    sets: tuple[int, ...] = (),
    provided: tuple[int, ...] = (),
    fallback: tuple[tuple[int, int], ...] = (),
) -> Compiled:
    """
    Compiles a problem. The sets are the keys that have elements and the keys listed in `sets`;
    `fallback` holds pairs of a key and the key that stands in for it.
    """
    element_kinds = (Kind.ELEMENT, Kind.WEAK_ELEMENT)
    set_keys = {*sets, *(binding.key for binding in bindings if binding.kind in element_kinds)}
    stand_ins = dict(fallback)
    return compile(
        Problem(
            axes=axes,
            keys=keys,
            bindings=bindings,
            is_set=tuple(key in set_keys for key in range(keys)),
            provided=tuple(key in provided for key in range(keys)),
            fallback=tuple(stand_ins.get(key, NONE) for key in range(keys)),
            roots=tuple(Root(root.key, root.optional) for root in roots),
        )
    )
