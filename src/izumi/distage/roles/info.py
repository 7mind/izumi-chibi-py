"""What a launch knows about its application, and the discovery of the roles of a module."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import TextIO

from izumi.distage.axis import Axis
from izumi.distage.bindings import Binding, Module
from izumi.distage.cli.quote import quote
from izumi.distage.errors import DefinitionError
from izumi.distage.keys import DIKey
from izumi.distage.origin import Origin
from izumi.distage.roles.role import RoleDescriptor, RoleKind, RoleTag, is_bundled


@dataclass(frozen=True, slots=True)
class RoleBinding:
    """
    A role that a module declares.

    `key` is the key of the component that is the role. `origin` is where the role was declared;
    with several conditional bindings, the first. `bundled` tells the roles that come with the
    launcher from those of the application.
    """

    descriptor: RoleDescriptor
    kind: RoleKind
    key: DIKey[object]
    origin: Origin
    bundled: bool

    def __str__(self) -> str:
        return f"{self.descriptor.id}, {self.kind} {self.key}, defined at {self.origin}"


@dataclass(frozen=True, slots=True)
class RolesInfo:
    """
    The roles of the application and those of this launch. The launcher makes it available as a
    component.

    `available` are all roles of the application, sorted by id. `required` are the roles of this
    launch, in the order in which they were asked for.
    """

    available: tuple[RoleBinding, ...]
    required: tuple[RoleBinding, ...]

    def __str__(self) -> str:
        """List the available roles, one per line, with ``[+]`` in front of those that run."""
        required = {role.descriptor.id for role in self.required}
        return "\n".join(
            f"{'[+]' if role.descriptor.id in required else '[ ]'} {role}"
            for role in self.available
        )

    def find(self, id: str) -> RoleBinding | None:
        """Return the available role of an id, or `None`."""
        return next((role for role in self.available if role.descriptor.id == id), None)


def role_list(available: Iterable[RoleBinding]) -> str:
    """Render the roles of an application for the message about a role that it does not have."""
    lines = str(RolesInfo(tuple(available), ()))
    if lines == "":
        return "the application declares no roles"
    return "Available roles:\n" + lines


def format_axes(axes: Iterable[type[Axis]]) -> str:
    """Render axes with their choices as ``repo:(prod|dummy) world:(real|mock)``."""
    return " ".join(
        f"{axis.axis_name()}:({'|'.join(choice.choice_name for choice in axis)})" for axis in axes
    )


@dataclass(frozen=True, slots=True)
class ActivationInfo:
    """
    The axes of the application, in the order in which its module mentions them. The launcher
    makes it available as a component.
    """

    axes: tuple[type[Axis], ...]

    def __str__(self) -> str:
        """Render the axes with their choices as ``repo:(prod|dummy) world:(real|mock)``."""
        return format_axes(self.axes)


@dataclass(frozen=True, slots=True)
class AppInfo:
    """The name and the version of the running application, as far as it has them. The launcher
    makes it available as a component."""

    name: str | None
    version: str | None


@dataclass(frozen=True, slots=True)
class RoleOutput:
    """
    Where the roles of an application print what they are asked for, such as the text of
    ``:help``: the standard output of a program. The launcher makes it available as a component;
    its own log goes elsewhere. `colors` says that the stream shows colors: it is a terminal, the
    variable ``NO_COLOR`` is unset or empty, and ``TERM`` is not ``dumb``.
    """

    stream: TextIO
    colors: bool


@dataclass(frozen=True, slots=True)
class RoleVariant:
    """
    One binding of a role; a role has several when it is bound under several conditions.
    `position` numbers the bindings of roles in the order of the module.
    """

    role: RoleBinding
    position: int
    binding: Binding


def discover(module: Module) -> tuple[tuple[RoleBinding, ...], tuple[RoleVariant, ...]]:
    """
    List the roles that the bindings of a module declare, sorted by id, and every binding of a
    role in the order of the module.

    A role is identified by its id, and a role bound under several conditions is one role. Raises
    `DefinitionError`, with every problem found, for two different keys under one id and for a
    binding that is marked as a role twice.
    """
    by_id: dict[str, RoleBinding] = {}
    variants: list[RoleVariant] = []
    problems: list[str] = []
    for binding in module.bindings:
        tags = [value for value in binding.annotations if isinstance(value, RoleTag)]
        if not tags:
            continue
        if len(tags) > 1:
            problems.append(
                f"the binding of {binding.key} at {binding.origin} is marked as a role "
                f"{len(tags)} times: a binding is one role"
            )
            continue
        (tag,) = tags
        role = by_id.setdefault(
            tag.descriptor.id,
            RoleBinding(
                descriptor=tag.descriptor,
                kind=tag.kind,
                key=binding.key,
                origin=binding.origin,
                bundled=is_bundled(binding.key.tpe),
            ),
        )
        if role.key != binding.key:
            # Two components under one id would both be launched by it, or one of them silently
            # not at all.
            problems.append(
                f"role name clash: {quote(tag.descriptor.id)} is declared by {role.key} at "
                f"{role.origin} and by {binding.key} at {binding.origin}; "
                "every role needs a name of its own"
            )
            continue
        variants.append(RoleVariant(role, len(variants), binding))
    if problems:
        raise DefinitionError(problems, origin=None, key=None)
    return tuple(sorted(by_id.values(), key=lambda role: role.descriptor.id)), tuple(variants)
