"""The command line of an application that has several entrypoints, called roles.

This is a port of the parser of the distage role launcher; it gives the same results.

Syntax:

    [OPTION...] [ROLE...]

    OPTION is one of
      --flag-name
      --value-name=value
      -flag
      -name value

    ROLE is :role-name [OPTION...] [--] [<role-argument>...]

For example:

    app -u repo:dummy --log-format=json :api --listen=:8080 :convert -- input.txt output.jpg

What precedes the first role belongs to the application; every role has options and free
arguments of its own. A role may be named once.

The rules are few, and they are applied without knowing which options exist:

- An argument that starts with a colon and is longer than the colon starts a role, wherever it
  stands, also after `--`.
- `--name=value` is a value. `--name` and `-name` are flags.
- A flag followed by an argument that does not start with a dash becomes a value: `-name value`.
  This holds for `--name value` too, and it means that a flag cannot be followed directly by a
  free argument.
- `--` ends the options of a role: what follows, up to the next role, are free arguments.
- Anything else is a free argument.

`parse` applies these rules and nothing more. Which options an application or a role accepts is
declared with a `ParserDef`; `ParserDef.check` compares parsed arguments with it, and `make_docs`
renders the help.
"""

from izumi.distage.cli.arg_def import ArgDef, arg, flag
from izumi.distage.cli.args import EntrypointArgs, RawFlag, RawValue, RoleAppArgs, RoleArgs
from izumi.distage.cli.errors import CliError, ParserDefinitionError, UsageError
from izumi.distage.cli.format import make_docs
from izumi.distage.cli.parser import EXAMPLE, DuplicatedRolesError, parse
from izumi.distage.cli.parser_def import (
    GlobalArgsSchema,
    ParserDef,
    ParserSchema,
    RoleParserSchema,
)

__all__ = [
    "EXAMPLE",
    "ArgDef",
    "CliError",
    "DuplicatedRolesError",
    "EntrypointArgs",
    "GlobalArgsSchema",
    "ParserDef",
    "ParserDefinitionError",
    "ParserSchema",
    "RawFlag",
    "RawValue",
    "RoleAppArgs",
    "RoleArgs",
    "RoleParserSchema",
    "UsageError",
    "arg",
    "flag",
    "make_docs",
    "parse",
]
