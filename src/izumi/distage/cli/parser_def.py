"""The declaration of the options of an application or of a role, and the check of arguments
against it."""

from dataclasses import dataclass
from typing import ClassVar, Self

from izumi.distage.cli.arg_def import ArgDef
from izumi.distage.cli.args import EntrypointArgs
from izumi.distage.cli.errors import ParserDefinitionError, UsageError
from izumi.distage.cli.quote import go_quote


@dataclass(frozen=True, slots=True, init=False)
class ParserDef:
    """The options that an application or a role accepts, in the order of declaration:

        listen = arg("listen", "address to listen on", "<host:port>", short="l")
        verbose = flag("verbose", "log every request", short="v")
        options = ParserDef(listen, verbose)

    The `ArgDef` values are then used to read parsed arguments:

        found = args.find_value(listen)

    A `ParserDef` does not change after it is made. `ParserDef.EMPTY` declares no options.
    """

    _args: tuple[ArgDef, ...]

    EMPTY: ClassVar[Self]

    def __init__(self, *args: ArgDef) -> None:
        """Collect the options.

        Raises `ParserDefinitionError`, with every problem found, for a name that two options
        share.
        """
        problems: list[str] = []
        for i, new in enumerate(args):
            for other in args[:i]:
                for name in (new.long, new.short):
                    if name is not None and other.matches(name):
                        problems.append(f"the option name {go_quote(name)} is declared twice")
        if problems:
            raise ParserDefinitionError(tuple(problems))
        object.__setattr__(self, "_args", args)

    def enumerate(self) -> tuple[ArgDef, ...]:
        """Return the declared options in the order of their declaration."""
        return self._args

    def is_empty(self) -> bool:
        """Tell whether no option is declared."""
        return not self._args

    def find(self, name: str) -> ArgDef | None:
        """Return the declared option that has the given name, or `None`."""
        return next((a for a in self._args if a.matches(name)), None)

    def check(self, args: EntrypointArgs, *, free_args_allowed: bool) -> None:
        """Compare parsed arguments with the declared options.

        Raises `UsageError` for options that are not declared, an option that needs a value and
        has none, a flag that was given a value, and free arguments where none are accepted.

        `parse` cannot know that an option is a flag: `-verbose input.txt` reads as the option
        `verbose` with the value `input.txt`. `check` reports that as a flag that was given a
        value; a free argument after a flag is written after `--`.
        """
        problems: list[str] = []
        for f in args.flags:
            found = self.find(f.name)
            if found is None:
                problems.append(f"unknown option {go_quote(f.name)}")
            elif found.takes_value:
                problems.append(f"the option {found} needs a value")
        for v in args.values:
            found = self.find(v.name)
            if found is None:
                problems.append(f"unknown option {go_quote(v.name)}")
            elif not found.takes_value:
                problems.append(
                    f"the flag {found} takes no value, but was given {go_quote(v.value)}; "
                    'write free arguments after "--"'
                )
        if args.free_args and not free_args_allowed:
            problems.append(f"unexpected arguments: {' '.join(args.free_args)}")
        if problems:
            raise UsageError(tuple(problems))


ParserDef.EMPTY = ParserDef()


@dataclass(frozen=True, slots=True)
class GlobalArgsSchema:
    """The options of the application itself, for the help. `doc` precedes the options and
    `notes` follow them; either may be `None`, and an empty text counts as none."""

    parser: ParserDef
    doc: str | None
    notes: str | None


@dataclass(frozen=True, slots=True)
class RoleParserSchema:
    """The command line of one role, for the help. `id` is the name of the role. `doc` precedes
    the options and `notes` follow them; either may be `None`, and an empty text counts as none.
    `free_args_allowed` tells whether the role accepts free arguments."""

    id: str
    parser: ParserDef
    doc: str | None
    notes: str | None
    free_args_allowed: bool


@dataclass(frozen=True, slots=True)
class ParserSchema:
    """The whole command line of an application, for the help."""

    global_args_schema: GlobalArgsSchema
    descriptors: tuple[RoleParserSchema, ...]
