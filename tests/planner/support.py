"""Helpers of the tests of planning and verification."""

import enum
import inspect
import typing
from dataclasses import dataclass
from typing import Any, assert_never

from izumi.distage import (
    Activation,
    Axis,
    Binding,
    BindingKind,
    DIKey,
    Functoid,
    Injector,
    Issue,
    Module,
    ModuleDef,
    Plan,
    PlannerInput,
    PlanningError,
    Roots,
    StandardAxis,
    StepKind,
)
from izumi.distage.locator import Locator
from tests.conformance.model import BindKind, Model

Repo = StandardAxis.Repo
World = StandardAxis.World
Mode = StandardAxis.Mode


class Scene(Axis):
    Managed = enum.auto()
    Provided = enum.auto()


# ---- the fixtures of Gore's tests ----


class DSN(str):
    pass


class Logger:
    pass


class Repository:
    pass


class PgRepo(Repository):
    def __init__(self, dsn: DSN) -> None:
        self.dsn = dsn


class DummyRepo(Repository):
    pass


class Service:
    def __init__(self, repo: Repository, log: Logger) -> None:
        self.repo = repo
        self.log = log


class Plugin:
    pass


class AuditPlugin(Plugin):
    def __init__(self, log: Logger) -> None:
        self.log = log


# ---- helpers ----


def as_type(form: object) -> type[Any]:
    """Pass a type form that type checkers do not accept as a `type[T]`."""
    return typing.cast(type[Any], form)


def key(form: object, name: str | None = None) -> DIKey[object]:
    """The key of a type form, as a key of anything."""
    return DIKey.of(as_type(form), name)


def s(name: str) -> DIKey[object]:
    """The key of the string component with that name."""
    return DIKey.of(str, name)


def here(offset: int) -> int:
    """Return the number of the line it is called on, plus `offset`."""
    frame = inspect.currentframe()
    assert frame is not None and frame.f_back is not None
    return frame.f_back.f_lineno + offset


class Calls:
    """Counts the calls of the providers of a test: planning and verification make none."""

    def __init__(self) -> None:
        self.count = 0

    def provider(self, value: str) -> Functoid[str]:
        """A functoid without parameters that counts its calls."""

        def provide() -> str:
            self.count += 1
            return value

        return Functoid.of(provide)

    def modifier(self) -> Functoid[str]:
        """A functoid that receives a string and returns it, and counts its calls."""

        def modify(component: str) -> str:
            self.count += 1
            return component

        return Functoid.of(modify)


def ran(*arguments: object) -> AssertionError:
    """What the providers of these tests raise with their arguments: nothing may run them."""
    return AssertionError(f"a provider ran during planning or verification, with {arguments}")


def never() -> str:
    """A constructor that must not run: planning works on declarations alone."""
    raise ran()


def needing(*deps: str) -> Functoid[str]:
    """A functoid that must not run and depends on the named string components."""
    return Functoid.of(never).add_dependency(*(s(dep) for dep in deps))


def bind(module: ModuleDef, name: str, *deps: str) -> None:
    """Bind the named string to a constructor that must not run and depends on the named strings."""
    module.make(str).named(name).using().functoid(needing(*deps))


def strings(*specs: str) -> ModuleDef:
    """
    A module of named strings: every specification is ``name`` or ``name:dep,dep``, bound in the
    given order to constructors that must not run.
    """
    module = ModuleDef()
    for spec in specs:
        name, _, deps = spec.partition(":")
        bind(module, name, *(dep for dep in deps.split(",") if dep))
    return module


def planned(
    module: Module | ModuleDef,
    activation: Activation,
    *roots: DIKey[object] | type[object],
    injector: Injector | None = None,
) -> Plan:
    """Plan the roots; a failure of planning fails the test."""
    used = Injector() if injector is None else injector
    return used.plan(PlannerInput([module], Roots.target(*roots), activation))


def issues_of(
    module: Module | ModuleDef,
    activation: Activation,
    *roots: DIKey[object] | type[object],
    injector: Injector | None = None,
) -> tuple[Issue, ...]:
    """Plan the roots, expect planning to fail, and return its issues."""
    used = Injector() if injector is None else injector
    try:
        plan = used.plan(PlannerInput([module], Roots.target(*roots), activation))
    except PlanningError as error:
        return error.issues
    raise AssertionError(f"planning succeeded:\n{plan}")


def step_names(plan: Plan) -> str:
    """The names of the keys of the steps, in order."""
    return " ".join(str(step.key.name) for step in plan.steps)


def step_kinds(plan: Plan) -> str:
    """The steps as ``kind key|kind key``."""
    return "|".join(f"{step.kind} {step.key}" for step in plan.steps)


def keys_string(keys: tuple[DIKey[object], ...]) -> str:
    return " > ".join(str(named) for named in keys)


def tag_string(binding: Binding) -> str:
    return ", ".join(sorted(str(choice) for choice in binding.tags))


def input_of(
    module: Module | ModuleDef,
    *roots: DIKey[object] | type[object],
    activation: Activation | None = None,
) -> PlannerInput:
    return PlannerInput([module], Roots.target(*roots), activation)


class Outside(Locator):
    """A parent locator, as far as planning sees one: it has the given keys."""

    def __init__(self, *keys: DIKey[object] | type[object]) -> None:
        self._keys = {given if isinstance(given, DIKey) else key(given) for given in keys}

    def has(self, key: DIKey[object] | type[object], name: str | None = None) -> bool:
        wanted = key if isinstance(key, DIKey) else DIKey.of(key, name)
        return wanted in self._keys


class Everything(Locator):
    """A parent locator that has every key."""

    def has(self, key: DIKey[object] | type[object], name: str | None = None) -> bool:
        return (key, name) is not None


# ---- conformance models as modules ----


def make_axis(name: str, choices: list[str]) -> type[Axis]:
    """Declare an axis at run time."""
    declare: Any = Axis
    axis: type[Axis] = declare(name, choices)
    return axis


@dataclass(slots=True)
class BuiltModel:
    """A conformance model as a module of named string components."""

    module: Module
    ids: dict[Binding, str]
    keys: dict[str, DIKey[object]]
    axes: dict[str, type[Axis]]

    def roots(self, model: Model) -> Roots:
        return Roots.target(*(self.keys[root] for root in model.roots))

    def activation(self, activation: dict[str, str]) -> Activation:
        return Activation(*(self.axes[axis][value] for axis, value in activation.items()))


def build_model(model: Model, calls: Calls) -> BuiltModel:
    """
    Turn a conformance model into a module, with the DSL: plain bindings are constructors,
    mutators are modifications and set elements are elements. Every provider counts its calls.
    """
    axes = {name: make_axis(name, choices) for name, choices in model.axes.items()}
    sets = set(model.sets)

    def key_of(name: str) -> DIKey[object]:
        return key(set[str], name) if name in sets else s(name)

    definitions = ModuleDef()
    for name in model.sets:
        definitions.many(str).named(name)
    for bound in model.binds:
        tags = [axes[tag.axis][tag.value] for tag in bound.tags]
        deps = [key_of(dep) for dep in bound.deps]
        match bound.kind:
            case BindKind.PLAIN:
                provider = calls.provider(bound.id).add_dependency(*deps)
                definitions.make(str).named(bound.key).tagged(*tags).using().functoid(provider)
            case BindKind.MUTATOR:
                modifier = calls.modifier().add_dependency(*deps)
                definitions.modify(str).named(bound.key).tagged(*tags).by(modifier)
            case BindKind.SET_ELEMENT:
                provider = calls.provider(bound.id).add_dependency(*deps)
                definitions.many(str).named(bound.key).add_functoid(provider).tagged(*tags)
    module = definitions.freeze()
    made = [binding for binding in module.bindings if binding.kind is not BindingKind.SET]
    assert len(made) == len(model.binds)
    names = {bound.key for bound in model.binds} | set(model.roots)
    names |= {dep for bound in model.binds for dep in bound.deps}
    return BuiltModel(
        module=module,
        ids={binding: bound.id for binding, bound in zip(made, model.binds, strict=True)},
        keys={name: key_of(name) for name in names},
        axes=axes,
    )


def upstream_view(built: BuiltModel, plan: Plan) -> str:
    """Render a plan the way the oracle prints an upstream plan."""
    calls: list[str] = []
    sets: list[str] = []
    imports: list[str] = []
    for step in plan.steps:
        name = str(step.key.name)
        ids = sorted(built.ids[call.binding] for call in step.calls())
        match step.kind:
            case StepKind.MAKE:
                calls.append(f"{name}={'+'.join(ids)}")
            case StepKind.SET:
                sets.append(f"{name}=[{'+'.join(ids)}]")
            case StepKind.IMPORT:
                imports.append(name)
            case StepKind.LOCAL:
                raise AssertionError(f"a local step outside a subcontext: {step.key}")
            case _:
                assert_never(step.kind)
    return (
        f"OK calls={';'.join(sorted(calls))} sets={';'.join(sorted(sets))} "
        f"imports={','.join(sorted(imports))}"
    )
