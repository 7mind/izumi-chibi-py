"""The syntax of `RoleAppMain.check`: which roles to verify, and which activations to leave out."""

from __future__ import annotations

from collections.abc import Sequence

from izumi.distage.axis import Axis
from izumi.distage.cli.quote import quote
from izumi.distage.errors import DefinitionError
from izumi.distage.origin import Origin
from izumi.distage.roles.activation import parse_choices
from izumi.distage.roles.errors import RoleAppError
from izumi.distage.roles.info import RoleBinding, role_list

_ALL = "*"
_EXCLUDED = "-"
_ROLE_PREFIX = ":"
_COMBINATIONS = "|"


def _refused(problem: str) -> DefinitionError:
    return DefinitionError([problem], origin=Origin.of_caller(), key=None)


def _invalid(selection: str) -> DefinitionError:
    return _refused(
        f"invalid role selection {quote(selection)}; the syntax is "
        '"*" for all roles, "role1 role2" for some, "* -role1 -role2" for all but some'
    )


def select_roles(selection: str, available: Sequence[RoleBinding]) -> tuple[RoleBinding, ...]:
    """
    Apply a selection to the roles of an application: ``*`` or nothing for all roles,
    ``role1 role2`` for these, ``* -role1 -role2`` for all but these. A role may be written with
    its colon.

    Raises `DefinitionError` for another syntax, for roles that the application does not have,
    and for a selection that leaves no role.
    """
    tokens = selection.split() or [_ALL]
    excluding = tokens[0] == _ALL
    if excluding:
        named = [token[len(_EXCLUDED) :] for token in tokens[1:]]
        if any(not token.startswith(_EXCLUDED) or token == _EXCLUDED for token in tokens[1:]):
            raise _invalid(selection)
    else:
        named = [token.removeprefix(_ROLE_PREFIX) for token in tokens]
        if any(token.startswith(_EXCLUDED) or token == _ALL for token in tokens):
            raise _invalid(selection)
    known = {role.descriptor.id for role in available}
    unknown = [id for id in dict.fromkeys(named) if id not in known]
    if unknown:
        raise _refused(
            f"unknown roles in the selection {quote(selection)}: {', '.join(unknown)}\n\n"
            f"{role_list(available)}"
        )
    selected = tuple(role for role in available if (role.descriptor.id in named) != excluding)
    if not selected:
        raise _refused(
            f"the selection {quote(selection)} leaves no role to check\n\n{role_list(available)}"
        )
    return selected


def parse_exclusions(text: str, axes: Sequence[type[Axis]]) -> tuple[tuple[Axis, ...], ...]:
    """
    Read combinations of choices that are not to be verified: the combinations are separated by
    ``|`` and the choices of one combination, written ``axis:choice``, by spaces. An empty
    combination is passed over.

    Raises `DefinitionError` for a choice that cannot be understood.
    """
    exclusions: list[tuple[Axis, ...]] = []
    for part in text.split(_COMBINATIONS):
        points = part.split()
        if not points:
            continue
        try:
            exclusions.append(parse_choices(points, axes))
        except RoleAppError as error:
            raise _refused(f"the excluded activation {quote(part.strip())}: {error}") from error
    return tuple(exclusions)
