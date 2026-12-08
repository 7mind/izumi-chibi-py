"""The result of parsing: the arguments of the application and of each role."""

from dataclasses import dataclass
from typing import ClassVar, Self

from izumi.distage.cli.arg_def import ArgDef


@dataclass(frozen=True, slots=True)
class RawFlag:
    """An option without a value. `name` is what followed the dashes: both `-v` and `--v` give
    the name `v`."""

    name: str


@dataclass(frozen=True, slots=True)
class RawValue:
    """An option with a value."""

    name: str
    value: str


@dataclass(frozen=True, slots=True)
class EntrypointArgs:
    """The arguments of the application or of one role.

    `raw` are the arguments as they were given. `flags` are the options without a value, in
    order; a flag given twice is listed twice. `values` are the options with a value, in order.
    `free_args` are the arguments that are not options.
    """

    raw: tuple[str, ...]
    flags: tuple[RawFlag, ...]
    values: tuple[RawValue, ...]
    free_args: tuple[str, ...]

    EMPTY: ClassVar[Self]

    def find_value(self, parameter: ArgDef) -> RawValue | None:
        """Return the first value of the option, or `None` if it was not given with one."""
        return next((v for v in self.values if parameter.matches(v.name)), None)

    def find_values(self, parameter: ArgDef) -> tuple[RawValue, ...]:
        """Return every value of the option, in order."""
        return tuple(v for v in self.values if parameter.matches(v.name))

    def has_flag(self, parameter: ArgDef) -> bool:
        """Tell whether the option was given as a flag."""
        return any(parameter.matches(f.name) for f in self.flags)


EntrypointArgs.EMPTY = EntrypointArgs(raw=(), flags=(), values=(), free_args=())


@dataclass(frozen=True, slots=True)
class RoleArgs:
    """The arguments of one role; `role` is its name, without the colon."""

    role: str
    role_parameters: EntrypointArgs


@dataclass(frozen=True, slots=True)
class RoleAppArgs:
    """A parsed command line: the arguments of the application and those of each role, in the
    order of the command line."""

    global_parameters: EntrypointArgs
    roles: tuple[RoleArgs, ...]
