"""The parser of a command line, a port of the parser of the distage role launcher."""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from izumi.distage.cli.args import EntrypointArgs, RawFlag, RawValue, RoleAppArgs, RoleArgs
from izumi.distage.cli.errors import CliError

EXAMPLE: Final = """General commandline format:

  [OPTION...] [ROLE...]

    OPTION is one of the following:

      --flag-name
      --value-name=value
      -flag
      -shortname value

    ROLE is :role-name [OPTION...] [--] [<role-argument>...]

Example:

  -with-flag --option=value :my-role
  -with-flag --option=value :my-role --role-config=myconfig.json :other-role
  -with-flag --option=value :first-role --role-config=myconfig.json -- --role-option=value role args here \\
    :convert -- input.txt output.jpg

Try ':help' to get application specific help"""
"""Describes the format of a command line, for messages about a malformed one."""

_ROLE_PREFIX: Final = ":"
_LONG_PREFIX: Final = "--"
_SHORT_PREFIX: Final = "-"
_VALUE_SEPARATOR: Final = "="


class DuplicatedRolesError(CliError):
    """Roles that are named more than once on a command line.

    `roles` are the names in question, sorted by code point; `parsed` is the whole command line as parsed.
    """

    def __init__(self, roles: tuple[str, ...], parsed: RoleAppArgs) -> None:
        assert roles == tuple(sorted(set(roles))), "the duplicated roles are distinct and sorted"
        super().__init__("duplicated roles: " + ", ".join(roles))
        self.roles = roles
        self.parsed = parsed


@dataclass(slots=True)
class _Section:
    """The arguments between two roles, as given."""

    role: str
    args: list[str]


def _role_id(arg: str) -> str | None:
    """Return the name of the role that the argument starts, or `None`."""
    if len(arg) > 1 and arg.startswith(_ROLE_PREFIX):
        return arg[1:]
    return None


def _split_sections(args: Sequence[str]) -> tuple[list[str], list[_Section]]:
    """Cut the command line at the arguments that start a role."""
    primary: list[str] = []
    sections: list[_Section] = []
    for arg in args:
        role = _role_id(arg)
        if role is not None:
            sections.append(_Section(role, []))
        elif sections:
            sections[-1].args.append(arg)
        else:
            primary.append(arg)
    return primary, sections


def _parse_sub_args(args: Sequence[str]) -> EntrypointArgs:
    """Parse the arguments of the application or of one role."""
    flags: list[RawFlag] = []
    values: list[RawValue] = []
    free_args: list[str] = []
    open_flag: str | None = None  # a flag that the next argument may turn into a value
    dont_parse = False  # after "--"

    def close_flag() -> None:
        nonlocal open_flag
        if open_flag is not None:
            flags.append(RawFlag(open_flag))
            open_flag = None

    for arg in args:
        if dont_parse:
            free_args.append(arg)
        elif arg == _LONG_PREFIX:
            close_flag()
            dont_parse = True
        elif arg.startswith(_LONG_PREFIX):
            close_flag()
            name, separator, value = arg[len(_LONG_PREFIX) :].partition(_VALUE_SEPARATOR)
            if separator:
                values.append(RawValue(name, value))
            else:
                open_flag = name
        elif arg.startswith(_SHORT_PREFIX):
            close_flag()
            open_flag = arg[len(_SHORT_PREFIX) :]
        elif open_flag is not None:
            values.append(RawValue(open_flag, arg))
            open_flag = None
        else:
            free_args.append(arg)
    close_flag()
    return EntrypointArgs(
        raw=tuple(args), flags=tuple(flags), values=tuple(values), free_args=tuple(free_args)
    )


def parse(args: Sequence[str]) -> RoleAppArgs:
    """Split a command line (without the program name) into the arguments of the application and
    of each role.

    Raises `DuplicatedRolesError`, which carries the parsed arguments, for a role that is named
    more than once.
    """
    primary, sections = _split_sections(args)
    parsed = RoleAppArgs(
        global_parameters=_parse_sub_args(primary),
        roles=tuple(
            RoleArgs(role=section.role, role_parameters=_parse_sub_args(section.args))
            for section in sections
        ),
    )
    counts = Counter(role.role for role in parsed.roles)
    duplicated = tuple(sorted(role for role, count in counts.items() if count > 1))
    if duplicated:
        raise DuplicatedRolesError(duplicated, parsed)
    return parsed
