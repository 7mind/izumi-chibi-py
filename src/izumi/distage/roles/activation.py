"""The choices of a command line: ``-u axis:choice``."""

from __future__ import annotations

from collections.abc import Sequence

from izumi.distage.axis import Activation, Axis
from izumi.distage.cli.quote import quote
from izumi.distage.roles.errors import RoleAppError
from izumi.distage.roles.info import format_axes

_SEPARATOR = ":"


def _choice_names(axis: type[Axis]) -> str:
    return ", ".join(choice.choice_name for choice in axis)


def _axis_named(name: str, axes: Sequence[type[Axis]]) -> type[Axis]:
    found = [axis for axis in axes if axis.axis_name().lower() == name]
    if len(found) == 1:
        return found[0]
    if found:
        raise RoleAppError(
            f"ambiguous axis {quote(name)}: {len(found)} axes of the application have that name "
            "when it is written in lower case"
        )
    if not axes:
        raise RoleAppError(f"unknown axis {quote(name)}: the application has no axes")
    raise RoleAppError(f"unknown axis {quote(name)}; the application has {format_axes(axes)}")


def _choice_named(name: str, axis: type[Axis]) -> Axis:
    found = [choice for choice in axis if choice.choice_name.lower() == name.lower()]
    if len(found) == 1:
        return found[0]
    if found:
        raise RoleAppError(
            f"ambiguous choice {quote(name)} of the axis {quote(axis.axis_name())}: "
            f"{len(found)} of its choices have that name when it is written in lower case"
        )
    raise RoleAppError(
        f"unknown choice {quote(name)} of the axis {quote(axis.axis_name())} "
        f"(choices: {_choice_names(axis)})"
    )


def parse_choices(values: Sequence[str], axes: Sequence[type[Axis]]) -> tuple[Axis, ...]:
    """
    Turn texts of the form ``axis:choice`` into choices of the given axes, each choice once, in
    the order of the texts. The axis is matched by `Axis.axis_name` and the choice by
    `Axis.choice_name`. Both are compared in lower case on both sides, so an axis that overrides
    them with names in mixed case is matched whatever the case of the text.

    Raises `RoleAppError` for a text of another form, an unknown axis, an unknown choice, and
    for two different choices of one axis.
    """
    chosen: dict[type[Axis], list[Axis]] = {}
    for value in values:
        axis_name, separator, choice_name = value.partition(_SEPARATOR)
        if not separator or axis_name == "" or choice_name == "":
            raise RoleAppError(
                f"invalid axis choice {quote(value)}: "
                "the syntax is axisName:axisChoice, as in repo:prod"
            )
        axis = _axis_named(axis_name.lower(), axes)
        choice = _choice_named(choice_name, axis)
        given = chosen.setdefault(axis, [])
        if choice not in given:
            given.append(choice)
    conflicts = [
        f"{axis.axis_name()}: {', '.join(choice.choice_name for choice in given)}"
        for axis, given in chosen.items()
        if len(given) > 1
    ]
    if conflicts:
        raise RoleAppError(
            "conflicting choices, one choice can be activated on each axis: " + "; ".join(conflicts)
        )
    return tuple(given[0] for given in chosen.values())


def unset_axes(axes: Sequence[type[Axis]], activation: Activation) -> tuple[type[Axis], ...]:
    """Return the axes on which the activation has no choice."""
    chosen = activation.axes()
    return tuple(axis for axis in axes if axis not in chosen)
