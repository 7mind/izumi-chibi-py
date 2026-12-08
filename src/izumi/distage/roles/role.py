"""Roles: the components that a launch starts from the command line, and their declaration."""

from __future__ import annotations

import abc
import enum
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import ClassVar

from izumi.distage import cli
from izumi.distage.cli.quote import quote
from izumi.distage.dsl import ModuleDef
from izumi.distage.errors import DefinitionError
from izumi.distage.origin import Origin

# What stops a service: a function without parameters, plain or ``async def``.
type Stop = Callable[[], None] | Callable[[], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class RoleDescriptor:
    """
    The name of a role and its command line.

    `id` is the name: the role is launched with ``:id``. `doc` describes the role in the help
    and `notes` follow its options there. `options` are the options that the role accepts, and
    `free_args` says that it accepts free arguments. A launch refuses arguments of a role that its
    descriptor does not declare.

    Raises `DefinitionError` for an id that is empty, starts with a colon or contains white
    space: the command line could not name such a role.
    """

    id: str
    doc: str | None = None
    notes: str | None = None
    options: cli.ParserDef = cli.ParserDef.EMPTY
    free_args: bool = False

    def __post_init__(self) -> None:
        if self.id == "":
            problem = "a role needs a name: the id of its descriptor is empty"
        elif self.id.startswith(":") or any(character.isspace() for character in self.id):
            problem = (
                f"the role name {quote(self.id)} must not start with a colon or contain a space"
            )
        else:
            return
        raise DefinitionError([problem], origin=Origin.of_caller(), key=None)

    def schema(self) -> cli.RoleParserSchema:
        """The description of the role for the help."""
        return cli.RoleParserSchema(
            id=self.id,
            parser=self.options,
            doc=self.doc,
            notes=self.notes,
            free_args_allowed=self.free_args,
        )


class RoleTask(abc.ABC):
    """
    A role that does its work and ends: a migration, a report.

    A subclass names itself with the class attribute `descriptor`. The launcher constructs the
    role with its dependencies injected, like any component.
    """

    descriptor: ClassVar[RoleDescriptor]

    @abc.abstractmethod
    def start(self, args: cli.EntrypointArgs) -> None | Awaitable[None]:
        """
        Run the task with the arguments that followed its name on the command line. It may be a
        plain method or ``async def``. The launcher goes on when the task is done; an exception
        ends the application.
        """


class RoleService(abc.ABC):
    """
    A role that keeps running until the application is stopped: a server, a consumer.

    A subclass names itself with the class attribute `descriptor`. The launcher constructs the
    role with its dependencies injected, like any component.
    """

    descriptor: ClassVar[RoleDescriptor]

    @abc.abstractmethod
    def start(self, args: cli.EntrypointArgs) -> Stop | None | Awaitable[Stop | None]:
        """
        Start the service with the arguments that followed its name on the command line, and
        return once it runs: what takes long belongs in a task of the event loop or in a thread.
        It may be a plain method or ``async def``. The result is the function that stops the
        service, plain or ``async def`` too, or `None` when there is nothing to stop.
        """


class RoleKind(enum.Enum):
    """Tells a task from a service."""

    TASK = "task"
    SERVICE = "service"

    def __str__(self) -> str:
        return self.value


class Bundled:
    """
    Marks the roles that come with the launcher. They do not count as roles of the application:
    ``:all-tasks`` and ``:all-roles`` leave them out.
    """


def _is_subclass(candidate: object, base: type) -> bool:
    return isinstance(candidate, type) and issubclass(candidate, base)


def is_bundled(tpe: object) -> bool:
    """Whether the type form of a key is a role that comes with the launcher."""
    return _is_subclass(tpe, Bundled)


@dataclass(frozen=True, slots=True)
class RoleTag:
    """
    Marks the binding of a role: it is an annotation of the binding, which the launcher reads.

    `RoleModuleDef.make_role` declares a role that is made by its constructor. A role that needs
    tags, a name or another constructor is declared with the ordinary DSL::

        module.make(Api).annotated(RoleTag.of(Api)).tagged(Repo.Prod).using().func(make_api)
    """

    descriptor: RoleDescriptor
    kind: RoleKind

    @staticmethod
    def of(role: type[RoleTask | RoleService]) -> RoleTag:
        """
        Return the tag of a role class, from its `descriptor` and its base class.

        Raises `DefinitionError` when the class is not a subclass of exactly one of `RoleTask`
        and `RoleService`, or has no `descriptor`.
        """
        return _tag_of(role)


def _tag_of(role: object) -> RoleTag:
    is_task = _is_subclass(role, RoleTask)
    is_service = _is_subclass(role, RoleService)
    name = getattr(role, "__qualname__", repr(role))
    if is_task == is_service:
        what = "both a RoleTask and a RoleService" if is_task else "no role"
        raise DefinitionError(
            [f"{name} is {what}: a role is a subclass of exactly one of RoleTask and RoleService"],
            origin=Origin.of_caller(),
            key=None,
        )
    descriptor: object = getattr(role, "descriptor", None)
    if not isinstance(descriptor, RoleDescriptor):
        raise DefinitionError(
            [
                f"the role {name} has no descriptor: "
                "give the class the attribute `descriptor = RoleDescriptor(...)`"
            ],
            origin=Origin.of_caller(),
            key=None,
        )
    return RoleTag(descriptor, RoleKind.TASK if is_task else RoleKind.SERVICE)


class RoleModuleDef(ModuleDef):
    """A `ModuleDef` that declares roles besides the components they use."""

    def make_role[T: RoleTask | RoleService](self, cls: type[T]) -> None:
        """
        Declare a role: bind the class to its constructor and mark the binding with the
        `RoleTag` of the class.

        Raises `DefinitionError` when the class is not a subclass of exactly one of `RoleTask`
        and `RoleService`, or has no `descriptor`.
        """
        tag = _tag_of(cls)
        self.make(cls).annotated(tag).using().type(cls)
