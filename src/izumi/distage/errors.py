"""
Every error that `izumi.distage` raises, and the issues that planning reports.

`DistageError`, `DefinitionError` and `ActivationError` are defined with the keys and the axes
they are about and are exported here with the rest. `VerificationError` is defined with the report
it carries, in `izumi.distage.verify`.
"""

from __future__ import annotations

import enum
from collections.abc import Sequence
from dataclasses import dataclass
from typing import assert_never

from izumi.distage.axis import Activation, ActivationError, Axis
from izumi.distage.bindings import (
    Binding,
    FactoryImpl,
    FunctoidImpl,
    RefImpl,
    ResourceImpl,
    SubcontextImpl,
    ValueImpl,
)
from izumi.distage.keys import DefinitionError, DIKey, DistageError

__all__ = [
    "ActivationError",
    "DefinitionError",
    "DistageError",
    "FactoryArgumentError",
    "Issue",
    "IssueKind",
    "LocatorClosedError",
    "MissingInstanceError",
    "PlanningError",
    "ProvisioningError",
    "ReleaseError",
    "SubcontextError",
]


class IssueKind(enum.Enum):
    """What is wrong with a dependency graph."""

    # a component is needed and no binding of its key applies
    MISSING_BINDING = "missing binding"
    # several bindings of a key apply and none of them is more specific than all the others, or
    # the activation leaves open the axis that would decide between them
    CONFLICTING_BINDINGS = "conflicting bindings"
    # a set element or a modification is conditional on an axis for which the activation has no
    # choice, so it is not known whether it takes part
    UNSET_AXIS = "condition on an unset axis"
    # modifications apply to a key that no binding makes
    MODIFICATION_WITHOUT_BINDING = "modification without a binding"
    # components depend on each other in a circle
    DEPENDENCY_CYCLE = "dependency cycle"

    def __str__(self) -> str:
        return self.value


def _keys_string(keys: Sequence[DIKey[object]]) -> str:
    return " -> ".join(str(key) for key in keys)


@dataclass(frozen=True, slots=True)
class Issue:
    """
    One defect of a dependency graph, found by planning or by verification.

    `key` is the key at fault and `path` leads to it from a root: every key depends on the next.
    `bindings` are the bindings concerned: the candidates in conflict, the element or the
    modification on an unset axis, the modifications without a binding, the bindings that form a
    cycle, or, for a missing binding, the bindings that need the key. `axis` is the unset axis of
    an `UNSET_AXIS` issue. `cycle` lists the keys of a `DEPENDENCY_CYCLE`: every key depends on the
    next and the last on the first.
    """

    kind: IssueKind
    key: DIKey[object]
    path: tuple[DIKey[object], ...]
    bindings: tuple[Binding, ...]
    axis: type[Axis] | None
    cycle: tuple[DIKey[object], ...]

    def __post_init__(self) -> None:
        # snapshots: a list that the caller keeps must not change the issue later
        object.__setattr__(self, "path", tuple(self.path))
        object.__setattr__(self, "bindings", tuple(self.bindings))
        object.__setattr__(self, "cycle", tuple(self.cycle))
        assert (self.kind is IssueKind.UNSET_AXIS) == (self.axis is not None), (
            "exactly an UNSET_AXIS issue names an axis"
        )
        assert (self.kind is IssueKind.DEPENDENCY_CYCLE) == bool(self.cycle), (
            "exactly a DEPENDENCY_CYCLE issue lists a cycle"
        )

    def __str__(self) -> str:
        """Render the issue over several lines."""
        lines = [f"{self.kind}: {self.key}"]
        if len(self.path) > 1:
            lines.append(f"    path: {_keys_string(self.path)}")
        match self.kind:
            case IssueKind.MISSING_BINDING:
                label = "needed by"
            case IssueKind.CONFLICTING_BINDINGS:
                label = "candidates"
            case IssueKind.UNSET_AXIS:
                assert self.axis is not None
                lines.append(f"    axis without a choice: {self.axis.axis_name()}")
                label = "conditional"
            case IssueKind.MODIFICATION_WITHOUT_BINDING:
                label = "modifications"
            case IssueKind.DEPENDENCY_CYCLE:
                lines.append(f"    cycle: {_keys_string((*self.cycle, self.cycle[0]))}")
                label = "bindings"
            case _:
                assert_never(self.kind)
        if self.bindings:
            lines.append(f"    {label}:")
            lines.extend(f"        {binding}" for binding in self.bindings)
        return "\n".join(lines)


class PlanningError(DistageError):
    """No plan could be made for a module under an activation; `issues` lists every defect found."""

    activation: Activation
    roots: tuple[DIKey[object], ...]
    issues: tuple[Issue, ...]

    def __init__(
        self,
        activation: Activation,
        roots: Sequence[DIKey[object]],
        issues: Sequence[Issue],
    ) -> None:
        assert len(issues) > 0, "a PlanningError without an issue"
        self.activation = activation
        self.roots = tuple(roots)
        self.issues = tuple(issues)
        noun = "issue" if len(self.issues) == 1 else "issues"
        head = f"planning failed under the activation {activation}: {len(self.issues)} {noun}"
        super().__init__("\n\n".join([head, *(str(issue) for issue in self.issues)]))


class ReleaseError(ExceptionGroup[Exception], DistageError):
    """
    The failures of release functions, raised together after every release has run:
    ``ReleaseError(message, failures)``.

    The parts that `split`, `subgroup` and ``except*`` take out of it are plain exception groups.
    """


class ProvisioningError(DistageError):
    """
    A plan could not be executed. Everything that had been acquired before the failure has been
    released by the time the error is raised.

    `key` is the key of the component that could not be made, and `binding` the binding whose
    provider failed: the definition, a modification or an element; `None` when no single binding
    is at fault. `cleanup` holds the failures of releasing what had been acquired, if any. The
    error is raised from the one of the provider, whose text is `reason`.
    """

    key: DIKey[object]
    binding: Binding | None
    cleanup: ReleaseError | None

    def __init__(
        self,
        key: DIKey[object],
        binding: Binding | None,
        reason: str,
        cleanup: ReleaseError | None,
    ) -> None:
        self.key = key
        self.binding = binding
        self.cleanup = cleanup
        provider: str | None
        implementation = None if binding is None else binding.implementation
        match implementation:
            case FunctoidImpl(functoid) | FactoryImpl(functoid):
                provider = functoid.name
            case ResourceImpl(lifecycle):
                provider = lifecycle.acquire.name
            case ValueImpl() | RefImpl() | SubcontextImpl() | None:
                provider = None
            case _:
                assert_never(implementation)
        if binding is None:
            message = f"cannot make {key}: {reason}"
        elif provider is None:
            message = f"cannot make {key} ({binding.origin}): {reason}"
        else:
            message = f"cannot make {key} with {provider} ({binding.origin}): {reason}"
        if cleanup is not None:
            message += f"; releasing what had been acquired also failed: {cleanup}"
        super().__init__(message)


class MissingInstanceError(DistageError, LookupError):
    """A locator, and its parents, have no component of the key."""

    key: DIKey[object]

    def __init__(self, key: DIKey[object]) -> None:
        self.key = key
        super().__init__(f"no instance of {key}")


class LocatorClosedError(DistageError):
    """A locator was used after it was closed."""


class FactoryArgumentError(DistageError):
    """A factory was called with too many, unknown, repeated or missing arguments."""


class SubcontextError(DistageError):
    """A local dependency of a subcontext is not declared, was given twice, or is missing."""
