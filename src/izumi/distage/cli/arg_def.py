"""The declaration of one option."""

from dataclasses import dataclass

from izumi.distage.cli.errors import ParserDefinitionError
from izumi.distage.cli.quote import quote

_FORBIDDEN_IN_NAME = "= \t\n"


def _name_problem(kind: str, name: str) -> str | None:
    if name.startswith("-"):
        return f"the {kind} name {quote(name)} of an option must be given without dashes"
    if any(ch in _FORBIDDEN_IN_NAME for ch in name):
        return f"the {kind} name {quote(name)} of an option must not contain '=' or a space"
    return None


@dataclass(frozen=True, slots=True)
class ArgDef:
    """One declared option; make it with `arg` or `flag`.

    `long` is the name of the option and `short` an optional second name. Both are given without
    dashes, and either matches whatever number of dashes the command line has. An empty `short` is
    no short name, as it is in Go, and is stored as `None`. `doc` describes the option in the
    help; an empty `doc` renders as an empty line. `value_doc` describes the value of an option
    that takes one, as in `<path>`; it is `None` for a flag.

    Raises `ParserDefinitionError`, with every problem found, for a missing or malformed name and
    for a short name equal to the long one.
    """

    long: str
    short: str | None
    doc: str
    value_doc: str | None

    def __post_init__(self) -> None:
        if self.short == "":
            object.__setattr__(self, "short", None)
        problems: list[str] = []
        if self.long == "":
            problems.append("an option needs a name")
        for kind, name in (("long", self.long), ("short", self.short)):
            if name is not None and (problem := _name_problem(kind, name)) is not None:
                problems.append(problem)
        if self.short is not None and self.short == self.long:
            problems.append(f"the option {quote(self.long)} has the same short and long name")
        if problems:
            raise ParserDefinitionError(tuple(problems))

    @property
    def takes_value(self) -> bool:
        """Tell an option with a value from a flag."""
        return self.value_doc is not None

    def matches(self, name: str) -> bool:
        """Tell whether a name from the command line is a name of the option."""
        return name == self.long or (self.short is not None and name == self.short)

    def __str__(self) -> str:
        """The names of the option as the help renders them: `-s, --long`, or `-s, -long` for a
        flag."""
        long = ("--" if self.takes_value else "-") + self.long
        if self.short is None:
            return long
        return f"-{self.short}, {long}"


def arg(name: str, doc: str, value_doc: str, *, short: str | None = None) -> ArgDef:
    """Declare an option that takes a value: `--name=value` or `-short value`.

    `value_doc` describes the value in the help, as in `<path>` or `{text|json}`.
    Raises `ParserDefinitionError` for a missing or malformed name.
    """
    return ArgDef(long=name, short=short, doc=doc, value_doc=value_doc)


def flag(name: str, doc: str, *, short: str | None = None) -> ArgDef:
    """Declare an option without a value: `-name` or `-short`.

    Raises `ParserDefinitionError` for a missing or malformed name.
    """
    return ArgDef(long=name, short=short, doc=doc, value_doc=None)
