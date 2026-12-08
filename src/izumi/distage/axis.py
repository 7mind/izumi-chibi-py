"""Axes, their choices, and activations."""

from __future__ import annotations

import enum
from collections.abc import Iterable
from dataclasses import dataclass

from izumi.distage.keys import DefinitionError
from izumi.distage.origin import Origin

# Characters that separate axes and choices where they are written as text ("repo:prod, mode:test").
_RESERVED_IN_AXIS_NAME = ":, "


class ActivationError(DefinitionError):
    """An activation that cannot be used: a value that is no choice, or two choices of one axis."""

    def _subject(self) -> str:
        return "invalid activation: "


class Axis(enum.Enum):
    """
    Base of all axes. An axis is a subclass of `Axis`; its members are the choices, and the list is
    closed::

        class Repo(Axis):
            Prod = enum.auto()
            Dummy = enum.auto()

    An axis is identified by its class: choices of two axes are different even when their member
    names are equal. An axis needs at least one member, and its members need distinct values and
    names that differ in more than case (`enum.auto()` gives distinct values). It must not mix in
    a data type (``class Region(str, Axis)``): its members would be compared by value. A faulty
    axis is refused when it is first used in a definition or an activation.
    """

    @classmethod
    def axis_name(cls) -> str:
        """The name of the axis: the class name in lower case. A subclass may override it."""
        return cls.__name__.lower()

    @property
    def choice_name(self) -> str:
        """The name of the choice: the member name in lower case."""
        return self.name.lower()

    def __str__(self) -> str:
        """Render the choice as ``axis:choice``, for example ``repo:prod``."""
        return f"{type(self).axis_name()}:{self.choice_name}"


class StandardAxis:
    """The axes that most applications share."""

    class Mode(Axis):
        """Production or test."""

        Prod = enum.auto()
        Test = enum.auto()

    class Repo(Axis):
        """A real repository or an in-memory one."""

        Prod = enum.auto()
        Dummy = enum.auto()

    class World(Axis):
        """The real outside world or a mocked one."""

        Real = enum.auto()
        Mock = enum.auto()


def axis_problems(axis: object) -> tuple[str, ...]:
    """Say what is wrong with the declaration of an axis; nothing for a usable axis."""
    if not (isinstance(axis, type) and issubclass(axis, Axis)):
        return (f"{axis!r} is not an axis: an axis is a subclass of Axis",)
    if axis is Axis:
        return ("Axis itself is not an axis: an axis is a subclass of Axis with members",)
    problems: list[str] = []
    name = axis.axis_name()
    qualified = f"{axis.__module__}.{axis.__qualname__}"
    if name == "":
        problems.append(f"the axis {qualified} has an empty name")
    if any(character in name for character in _RESERVED_IN_AXIS_NAME):
        problems.append(f"the axis name \"{name}\" must not contain ':', ',' or a space")
    if axis.__eq__ is not object.__eq__ or axis.__hash__ is not enum.Enum.__hash__:
        # Choices are kept in frozensets: members that are equal to their values, or to members
        # of another axis with the same value, would be lost there.
        foreign = [
            base.__name__
            for base in axis.__mro__
            if base is not object and not issubclass(base, enum.Enum)
        ]
        cause = f"mixes in the data type {foreign[0]}" if foreign else "defines __eq__ or __hash__"
        problems.append(
            f'the axis "{name}" {cause}, so its choices are compared by value: '
            "an axis is a plain subclass of Axis"
        )
    members = list(axis)
    if not members:
        problems.append(f'the axis "{name}" ({qualified}) has no choices')
    aliases = sorted(alias for alias, member in axis.__members__.items() if alias != member.name)
    if aliases:
        problems.append(
            f'the axis "{name}" has members with equal values ({", ".join(aliases)}): '
            "every choice needs a value of its own, as enum.auto() gives"
        )
    by_choice_name: dict[str, Axis] = {}
    for member in members:
        first = by_choice_name.setdefault(member.choice_name, member)
        if first is not member:
            problems.append(
                f'the axis "{name}" lists the choice "{member.choice_name}" twice '
                f"({first.name} and {member.name})"
            )
    return tuple(problems)


def choices_problems(choices: Iterable[object]) -> tuple[str, ...]:
    """
    Say what is wrong with a conjunction of choices: a value that is not a member of an axis, a
    faulty axis, or two different choices of one axis. Nothing for a usable conjunction.
    """
    problems: list[str] = []
    by_axis: dict[type[Axis], Axis] = {}
    for choice in choices:
        if not isinstance(choice, Axis):
            problems.append(f"{choice!r} is not a choice: a choice is a member of an axis")
            continue
        axis = type(choice)
        if axis not in by_axis:
            problems.extend(axis_problems(axis))
        first = by_axis.setdefault(axis, choice)
        if first is not choice:
            problems.append(
                f'two choices of the axis "{axis.axis_name()}": '
                f'"{first.choice_name}" and "{choice.choice_name}"'
            )
    return tuple(problems)


def choices_string(choices: Iterable[Axis]) -> str:
    """Render choices as ``axis:choice, axis:choice`` in the order of the text."""
    return ", ".join(sorted(str(choice) for choice in choices))


@dataclass(frozen=True, slots=True, init=False, repr=False)
class Activation:
    """
    A selection of choices on some or all axes: ``Activation(Repo.Prod, Mode.Test)``.

    An axis without a choice stays open. Constructing an activation raises `ActivationError` for an
    argument that is not a member of an axis, for an axis whose declaration is faulty, and for two
    different choices of one axis; the same choice given twice is harmless.
    """

    choices: frozenset[Axis]

    def __init__(self, *choices: Axis) -> None:
        problems = choices_problems(choices)
        if problems:
            raise ActivationError(problems, origin=Origin.of_caller(), key=None)
        object.__setattr__(self, "choices", frozenset(choices))

    @staticmethod
    def empty() -> Activation:
        """The activation without choices: every axis is open."""
        return Activation()

    def choice_of[A: Axis](self, axis: type[A]) -> A | None:
        """Return the choice of the given axis, or `None` if the axis is open."""
        problems = axis_problems(axis)
        if problems:
            raise ActivationError(problems, origin=Origin.of_caller(), key=None)
        for choice in self.choices:
            if isinstance(choice, axis):
                return choice
        return None

    def with_choices(self, *choices: Axis) -> Activation:
        """Return the activation with further choices; a choice replaces the one of its axis."""
        added = Activation(*choices)
        replaced = added.axes()
        kept = [choice for choice in self.choices if type(choice) not in replaced]
        return Activation(*kept, *added.choices)

    def axes(self) -> frozenset[type[Axis]]:
        """The axes that have a choice."""
        return frozenset(type(choice) for choice in self.choices)

    def __str__(self) -> str:
        """Render the choices sorted, as ``mode:test, repo:prod``; ``(empty)`` without choices."""
        return choices_string(self.choices) if self.choices else "(empty)"

    def __repr__(self) -> str:
        return f"Activation({choices_string(self.choices)})"
