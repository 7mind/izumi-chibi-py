"""
Bindings and modules.

A module holds bindings and the binding of a subcontext holds a module, so the two are defined
together.
"""

from __future__ import annotations

import enum
import typing
from dataclasses import dataclass
from typing import Protocol, assert_never

from izumi.distage.axis import Axis, choices_problems, choices_string
from izumi.distage.functoid import Functoid
from izumi.distage.keys import DefinitionError, DIKey
from izumi.distage.lifecycle import Lifecycle
from izumi.distage.origin import Origin


class BindingKind(enum.Enum):
    """What a binding does to its key."""

    # provides the component of the key
    MAKE = "make"
    # declares that the key is a set, assembled from the element bindings that are active
    SET = "set"
    # adds one element to a set
    ELEMENT = "element"
    # transforms the component of the key after it was made
    MODIFY = "modify"

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class ValueImpl:
    """The component is a value that exists already."""

    value: object


@dataclass(frozen=True, slots=True)
class FunctoidImpl:
    """The component is the result of a functoid; for a modification, the functoid transforms it."""

    functoid: Functoid[object]


@dataclass(frozen=True, slots=True)
class ResourceImpl:
    """The component is acquired, and released when its locator is closed."""

    lifecycle: Lifecycle[object]


@dataclass(frozen=True, slots=True)
class RefImpl:
    """
    The component is that of another key. A weak reference, which only an element of a set can be,
    is a member of the set only if something else needs the component.
    """

    target: DIKey[object]
    weak: bool


@dataclass(frozen=True, slots=True)
class FactoryImpl:
    """The component is a ``Factory[X]`` around a functoid; `product` is the type form ``X``."""

    functoid: Functoid[object]
    product: object


@dataclass(frozen=True, slots=True)
class SubcontextImpl:
    """
    The component is a ``Subcontext[T]``: `module` describes one run, `local_keys` are supplied by
    the caller of every run, and `result` is the key of what a run produces.
    """

    module: Module
    local_keys: tuple[DIKey[object], ...]
    result: DIKey[object]

    def __post_init__(self) -> None:
        # a snapshot: a list that the caller keeps must not change the implementation later
        object.__setattr__(self, "local_keys", tuple(self.local_keys))


type Implementation = (
    ValueImpl | FunctoidImpl | ResourceImpl | RefImpl | FactoryImpl | SubcontextImpl
)


def implementation_string(implementation: Implementation) -> str:
    """
    Render what a binding does, as ``str(Binding)`` and the text of a plan show it: ``value``, the
    functoid with its parameters, ``resource ...``, ``ref Key``, ``factory ...`` or
    ``subcontext of Key``.
    """
    match implementation:
        case ValueImpl():
            return "value"
        case FunctoidImpl(functoid):
            return str(functoid)
        case ResourceImpl(lifecycle):
            return f"resource {lifecycle.acquire}"
        case RefImpl(target, weak):
            return f"weak ref {target}" if weak else f"ref {target}"
        case FactoryImpl(functoid):
            return f"factory {functoid}"
        case SubcontextImpl(_, local_keys, result):
            local = ", ".join(str(key) for key in local_keys)
            return f"subcontext of {result}" + (f" (local: {local})" if local else "")
        case _:
            assert_never(implementation)


@dataclass(frozen=True, slots=True, eq=False)
class Binding:
    """
    One definition of a module.

    A binding is identified by the definition it comes from and not by its content: two
    definitions that look the same are two bindings, and one definition that reaches a module
    several times, directly or through other modules, is one binding.

    `key` is the key the binding is for; for an element it is the key of the set. `tags` is the
    condition of the binding, a conjunction of choices: a binding without tags applies under every
    activation. `implementation` says what the binding does and is `None` exactly for the
    declaration of a set. `annotations` are values attached to the definition: planning ignores
    them, tools that read modules use them.
    """

    key: DIKey[object]
    kind: BindingKind
    tags: frozenset[Axis]
    implementation: Implementation | None
    origin: Origin
    annotations: tuple[object, ...]

    def __post_init__(self) -> None:
        declares_set = self.kind is BindingKind.SET
        assert declares_set == (self.implementation is None), (
            f"a {self.kind} binding of {self.key} "
            f"{'has' if declares_set else 'lacks'} an implementation"
        )
        # snapshots: a set or a list that the caller keeps must not change the binding later
        object.__setattr__(self, "tags", frozenset(self.tags))
        object.__setattr__(self, "annotations", tuple(self.annotations))

    def __str__(self) -> str:
        """Render the binding on one line: kind, key, ``{tags}``, what it does, ``(origin)``."""
        parts = [str(self.kind), str(self.key)]
        if self.tags:
            parts.append("{" + choices_string(self.tags) + "}")
        if self.implementation is not None:
            parts.append(":= " + implementation_string(self.implementation))
        parts.append(f"({self.origin})")
        return " ".join(parts)


class ModuleBuilder(Protocol):
    """Something that can be frozen into a module; `ModuleDef` is one."""

    def freeze(self) -> Module:
        """Return the module of what is defined so far."""
        ...


def as_module(part: Module | ModuleBuilder) -> Module:
    """Return the module itself, or the module that a builder is frozen into now."""
    if isinstance(part, Module):
        return part
    if isinstance(part, type) or not callable(getattr(part, "freeze", None)):
        hint = ": pass an instance, not the class" if isinstance(part, type) else ""
        raise DefinitionError(
            [f"{part!r} is neither a Module nor a ModuleDef{hint}"],
            origin=Origin.of_caller(),
            key=None,
        )
    frozen = typing.cast(object, part.freeze())
    if not isinstance(frozen, Module):
        raise DefinitionError(
            [f"freeze() of {part!r} returned {frozen!r}, which is not a Module"],
            origin=Origin.of_caller(),
            key=None,
        )
    return frozen


def _located(binding: Binding, problem: str) -> str:
    return f"{binding.origin}: binding of {binding.key}: {problem}"


def _problems(bindings: tuple[Binding, ...]) -> list[str]:
    """Say which bindings cannot be in one module, whatever the activation."""
    problems: list[str] = []
    single: dict[DIKey[object], Binding] = {}
    collected: dict[DIKey[object], Binding] = {}
    modified: dict[DIKey[object], Binding] = {}
    for binding in bindings:
        # sorted, since a frozenset has no order that is the same in every process
        tags = sorted(binding.tags, key=str)
        problems.extend(_located(binding, problem) for problem in choices_problems(tags))
        match binding.kind:
            case BindingKind.MAKE:
                single.setdefault(binding.key, binding)
            case BindingKind.SET | BindingKind.ELEMENT:
                collected.setdefault(binding.key, binding)
            case BindingKind.MODIFY:
                modified.setdefault(binding.key, binding)
            case _:
                assert_never(binding.kind)
        weak = isinstance(binding.implementation, RefImpl) and binding.implementation.weak
        if weak and binding.kind is not BindingKind.ELEMENT:
            problems.append(_located(binding, "a weak reference is only an element of a set"))
    for key, first in collected.items():
        if key in single:
            problems.append(
                _located(
                    single[key],
                    f"the key is bound as a single component here and as a set at {first.origin}",
                )
            )
        if key in modified:
            problems.append(
                _located(
                    modified[key],
                    f"a set cannot be modified (the set is declared at {first.origin}): "
                    "add an element instead",
                )
            )
    return problems


@dataclass(frozen=True, slots=True)
class Module:
    """
    An ordered collection of bindings. It describes a family of object graphs: which of its
    bindings take part depends on the activation and on the roots a plan is made for.

    A module is immutable and valid by construction. A binding that is given several times is
    taken once, at its first position. Constructing a module, also through `of`, ``+`` and
    `overridden_by`, raises `DefinitionError` with every problem it finds: a key that is bound both
    as a single component and as a set, a modification of a set, a weak reference that is not an
    element of a set, and a binding tagged with two choices of one axis or with a choice of a
    faulty axis.

    Two modules are equal iff they hold the same bindings in the same order.
    """

    bindings: tuple[Binding, ...]

    def __post_init__(self) -> None:
        unique = tuple(dict.fromkeys(self.bindings))
        problems = _problems(unique)
        if problems:
            raise DefinitionError(problems, origin=None, key=None)
        object.__setattr__(self, "bindings", unique)

    @staticmethod
    def empty() -> Module:
        """The module without bindings."""
        return Module(())

    @staticmethod
    def of(*parts: Module | ModuleBuilder) -> Module:
        """
        Build a module from modules and builders, in the given order. A builder is frozen at the
        call. Two different definitions of one key are both kept: which of them applies, or that
        they conflict, is decided when a plan is made.
        """
        return Module(tuple(binding for part in parts for binding in as_module(part).bindings))

    def __add__(self, other: Module | ModuleBuilder) -> Module:
        """Return the module of the bindings of both, those of the receiver first."""
        return Module.of(self, other)

    def overridden_by(self, over: Module | ModuleBuilder) -> Module:
        """
        Return the module in which the definitions of `over` replace those of the receiver.

        Replacement is by key: when `over` makes a key or declares it as a set, every MAKE and SET
        binding of the receiver for that key is dropped, with all its tagged variants. Elements
        and modifications are not replaced: those of `over` come after those of the receiver. A
        binding that both modules have stays where it is.
        """
        overriding = as_module(over).bindings
        kept_anyway = set(overriding)
        replaced = {
            binding.key
            for binding in overriding
            if binding.kind in (BindingKind.MAKE, BindingKind.SET)
        }
        kept = [
            binding
            for binding in self.bindings
            if binding in kept_anyway
            or binding.kind not in (BindingKind.MAKE, BindingKind.SET)
            or binding.key not in replaced
        ]
        return Module((*kept, *overriding))

    def keys(self) -> tuple[DIKey[object], ...]:
        """The keys that have a MAKE or a SET binding, each once, in the order of the bindings."""
        return tuple(
            dict.fromkeys(
                binding.key
                for binding in self.bindings
                if binding.kind in (BindingKind.MAKE, BindingKind.SET)
            )
        )

    def axes(self) -> tuple[type[Axis], ...]:
        """
        The axes that the bindings of the module, and of the modules of its subcontexts, are tagged
        with, each once, in the order of first occurrence.
        """
        axes: dict[type[Axis], None] = {}
        for binding in self.bindings:
            # sorted, since a frozenset has no order that is the same in every process
            for choice in sorted(binding.tags, key=str):
                axes.setdefault(type(choice))
            if isinstance(binding.implementation, SubcontextImpl):
                for axis in binding.implementation.module.axes():
                    axes.setdefault(axis)
        return tuple(axes)

    def __str__(self) -> str:
        """Render the module, one binding per line."""
        return "\n".join(str(binding) for binding in self.bindings)
