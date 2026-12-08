"""Plans: which binding makes every component that the roots need, and in which order."""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import assert_never

from izumi.distage.axis import Activation, choices_string
from izumi.distage.bindings import (
    Binding,
    FactoryImpl,
    FunctoidImpl,
    Implementation,
    RefImpl,
    ResourceImpl,
    SubcontextImpl,
    ValueImpl,
    implementation_string,
)
from izumi.distage.functoid import Param
from izumi.distage.keys import DIKey

# Indentation of the text of a plan: one level per step, two per plan of a subcontext.
_INDENT = "  "


class StepKind(enum.Enum):
    """What a step of a plan does."""

    # runs the selected binding and then the modifications
    MAKE = "make"
    # runs the element bindings and collects their results into a set
    SET = "set"
    # takes the component from outside the plan: from the parent locator, or, in the plan of a
    # subcontext, from the locator that holds the subcontext
    IMPORT = "import"
    # stands for a local dependency of a subcontext: the caller of a run supplies it
    LOCAL = "local"

    def __str__(self) -> str:
        return self.value


class Source(enum.Enum):
    """Where the argument of a parameter comes from when a plan is executed."""

    # the component of the key of the parameter, which an earlier step made
    COMPONENT = enum.auto()
    # nothing: the parameter is optional and its key has no component under this plan
    ABSENT = enum.auto()
    # a logger named after the callable that receives it
    LOGGER = enum.auto()
    # the caller of the factory supplies it
    ASSISTED = enum.auto()
    # the component that a modification modifies, as it is so far
    SELF = enum.auto()


@dataclass(frozen=True, slots=True)
class Argument:
    """One parameter of a call and where its argument comes from."""

    param: Param
    source: Source


@dataclass(frozen=True, slots=True)
class Call:
    """
    One binding as a plan uses it.

    `arguments` has one entry per parameter of the functoid or of the lifecycle of the binding, in
    their order, and is empty for values, references and subcontexts.
    """

    binding: Binding
    arguments: tuple[Argument, ...]

    def __post_init__(self) -> None:
        # a snapshot: a list that the caller keeps must not change the call later
        object.__setattr__(self, "arguments", tuple(self.arguments))

    @property
    def is_async(self) -> bool:
        """Whether executing the call needs an event loop."""
        implementation = self.binding.implementation
        match implementation:
            case FunctoidImpl(functoid):
                return functoid.is_async
            case ResourceImpl(lifecycle):
                return lifecycle.is_async
            case ValueImpl() | RefImpl() | FactoryImpl() | SubcontextImpl() | None:
                # a factory and a subcontext are made at once; what they make later is theirs
                return False
            case _:
                assert_never(implementation)


@dataclass(frozen=True, slots=True)
class Step:
    """
    One operation of a plan: it gives one key its component.

    `definition` is the selected binding of a MAKE step and `modifications` are applied to its
    result in their order. `elements` make the members of the set of a SET step, in the order of
    their definition; a weak reference whose target nothing else needs is not a member and is not
    listed. `dependencies` are the keys the step needs; their steps come earlier in the plan. For
    the step of a subcontext they are what its runs take from this plan, and `subplan` is the plan
    of one run: its roots are what a run produces, its IMPORT steps are taken from this plan and
    its LOCAL steps from the caller of the run.
    """

    key: DIKey[object]
    kind: StepKind
    definition: Call | None
    modifications: tuple[Call, ...]
    elements: tuple[Call, ...]
    dependencies: tuple[DIKey[object], ...]
    subplan: Plan | None

    def __post_init__(self) -> None:
        # snapshots: a list that the caller keeps must not change the step later
        object.__setattr__(self, "modifications", tuple(self.modifications))
        object.__setattr__(self, "elements", tuple(self.elements))
        object.__setattr__(self, "dependencies", tuple(self.dependencies))
        assert (self.kind is StepKind.MAKE) == (self.definition is not None), (
            f"exactly a MAKE step has a definition: {self.kind} {self.key}"
        )
        assert self.kind is StepKind.MAKE or not self.modifications, (
            f"only a MAKE step has modifications: {self.kind} {self.key}"
        )
        assert self.kind is StepKind.SET or not self.elements, (
            f"only a SET step has elements: {self.kind} {self.key}"
        )
        assert self.kind is StepKind.MAKE or self.subplan is None, (
            f"only a MAKE step has a subplan: {self.kind} {self.key}"
        )

    def calls(self) -> tuple[Call, ...]:
        """The calls that executing the step makes, in their order."""
        made = () if self.definition is None else (self.definition,)
        return (*made, *self.modifications, *self.elements)


@dataclass(frozen=True, slots=True)
class Plan:
    """
    The decision how to construct the roots of a module under an activation: which binding makes
    every component that is needed, and in which order.

    `steps` are in the order of their execution: every step comes after the steps it depends on,
    and among the steps that could come next, the one whose binding the module defines first is
    taken; what comes from outside precedes everything. `roots` are the keys the plan was made
    for, as far as it has them: an optional root without a component is not listed.

    A plan is immutable and independent of the injector that made it, except that its IMPORT steps
    must be in the parent locator of the injector that executes it. It can be inspected, rendered
    and executed any number of times; every execution creates its own components.
    """

    roots: tuple[DIKey[object], ...]
    activation: Activation
    steps: tuple[Step, ...]
    _index: dict[DIKey[object], int] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        # snapshots: a list that the caller keeps must not change the plan later
        object.__setattr__(self, "roots", tuple(self.roots))
        object.__setattr__(self, "steps", tuple(self.steps))
        index = {step.key: at for at, step in enumerate(self.steps)}
        assert len(index) == len(self.steps), "a plan has one step per key"
        for at, step in enumerate(self.steps):
            for dependency in step.dependencies:
                assert index.get(dependency, at) < at, (
                    f"the step of {step.key} does not come after the step of {dependency}"
                )
        object.__setattr__(self, "_index", index)

    def keys(self) -> tuple[DIKey[object], ...]:
        """The keys of the steps, in the order of execution."""
        return tuple(step.key for step in self.steps)

    def step(self, key: DIKey[object]) -> Step | None:
        """The step that gives the key its component, if the plan has one."""
        at = self._index.get(key)
        return None if at is None else self.steps[at]

    def imports(self) -> tuple[DIKey[object], ...]:
        """The keys that the plan takes from outside."""
        return tuple(step.key for step in self.steps if step.kind is StepKind.IMPORT)

    @property
    def is_async(self) -> bool:
        """Whether some call of this plan needs an event loop. The plans of subcontexts do not count."""
        return any(call.is_async for step in self.steps for call in step.calls())

    def __str__(self) -> str:
        """
        Render the plan, one step per line, with modifications, elements and the plans of
        subcontexts indented.
        """
        head = f"plan for {_keys_string(self.roots)} under the activation {self.activation}"
        return "\n".join([head, *self._lines(_INDENT)])

    def _lines(self, indent: str) -> list[str]:
        lines: list[str] = []
        for step in self.steps:
            inner = indent + _INDENT
            match step.kind:
                case StepKind.IMPORT | StepKind.LOCAL:
                    lines.append(f"{indent}{step.kind} {step.key}")
                case StepKind.SET:
                    lines.append(f"{indent}set {step.key}")
                    lines.extend(f"{inner}+ {_body(element)}" for element in step.elements)
                case StepKind.MAKE:
                    assert step.definition is not None
                    lines.append(f"{indent}make {step.key} := {_body(step.definition)}")
                    if step.subplan is not None:
                        roots = _keys_string(step.subplan.roots)
                        lines.append(f"{inner}each run, for {roots}:")
                        # the depth of this recursion is the nesting of subcontexts
                        lines.extend(step.subplan._lines(inner + _INDENT))
                    lines.extend(f"{inner}modify by {_body(by)}" for by in step.modifications)
                case _:
                    assert_never(step.kind)
        return lines

    def to_dot(self) -> str:
        """
        Render the dependency graph of the plan in the Graphviz language: a node per step and an
        edge from every step to each step it depends on. Roots are bold, imports dashed.
        """
        lines = ["digraph plan {", "  rankdir=LR;", '  node [shape=box, fontname="monospace"];']
        roots = set(self.roots)
        for at, step in enumerate(self.steps):
            label = [str(step.key)]
            match step.kind:
                case StepKind.IMPORT:
                    label.append("(imported)")
                case StepKind.LOCAL:
                    label.append("(local)")
                case StepKind.SET:
                    label.append(f"({len(step.elements)} elements)")
                case StepKind.MAKE:
                    assert step.definition is not None
                    binding = step.definition.binding
                    assert binding.implementation is not None
                    label.append(_short(binding.implementation))
                    if binding.tags:
                        label.append("{" + choices_string(binding.tags) + "}")
                case _:
                    assert_never(step.kind)
            attributes = ""
            if step.key in roots:
                attributes = ", style=bold"
            elif step.kind is StepKind.IMPORT:
                attributes = ", style=dashed"
            text = "\\n".join(part.replace("\\", "\\\\").replace('"', '\\"') for part in label)
            lines.append(f'  n{at} [label="{text}"{attributes}];')
        for at, step in enumerate(self.steps):
            lines.extend(f"  n{at} -> n{self._index[needed]};" for needed in step.dependencies)
        lines.append("}")
        return "\n".join(lines) + "\n"


def _keys_string(keys: tuple[DIKey[object], ...]) -> str:
    return ", ".join(str(key) for key in keys) or "(nothing)"


def _short(implementation: Implementation) -> str:
    """Name what a binding does without its parameters, for the node of a graph."""
    match implementation:
        case ValueImpl():
            return "value"
        case FunctoidImpl(functoid):
            return functoid.name
        case ResourceImpl(lifecycle):
            return f"resource {lifecycle.acquire.name}"
        case RefImpl(target):
            return f"ref {target}"
        case FactoryImpl(functoid):
            return f"factory {functoid.name}"
        case SubcontextImpl():
            return "subcontext"
        case _:
            assert_never(implementation)


def _body(call: Call) -> str:
    """Render what a call does, the condition of its binding and where the binding is defined."""
    binding = call.binding
    assert binding.implementation is not None, f"the declaration of {binding.key} is not a call"
    parts = [implementation_string(binding.implementation)]
    if binding.tags:
        parts.append("{" + choices_string(binding.tags) + "}")
    parts.append(f"({binding.origin})")
    return " ".join(parts)
