"""The errors of the command line."""


class CliError(Exception):
    """The base of the errors that this package raises."""


class UsageError(CliError):
    """Arguments that a `ParserDef` does not allow.

    `problems` are the findings, in the order: about flags, about values, about free arguments.
    The message is the problems, one per line.
    """

    def __init__(self, problems: tuple[str, ...]) -> None:
        assert problems, "a usage error has at least one problem"
        super().__init__("\n".join(problems))
        self.problems = problems


class ParserDefinitionError(CliError):
    """A mistake in the declaration of options: a missing or malformed name, or a name that two
    options share.

    `problems` are all the mistakes found in the declaration. The message is the problems, one per
    line.
    """

    def __init__(self, problems: tuple[str, ...]) -> None:
        assert problems, "a definition error has at least one problem"
        super().__init__("\n".join(problems))
        self.problems = problems
