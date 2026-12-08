"""The help text of an application."""

from typing import Final

from izumi.distage.cli.arg_def import ArgDef
from izumi.distage.cli.parser_def import ParserDef, ParserSchema, RoleParserSchema

# ANSI escape sequences, as scala.Console has them.
_ANSI_RESET: Final = "\x1b[0m"
_ANSI_BOLD: Final = "\x1b[1m"
_ANSI_GREEN: Final = "\x1b[32m"
_ANSI_YELLOW: Final = "\x1b[33m"
_ANSI_MAGENTA: Final = "\x1b[35m"

# What java.lang.String.trim removes: the characters up to U+0020, at both ends.
_JAVA_TRIM_CHARS: Final = "".join(chr(code) for code in range(ord(" ") + 1))

_OPTIONS_INDENT: Final = 2
_GLOBAL_DOC_INDENT: Final = 0
_ROLE_DOC_INDENT: Final = 2
_OPTION_LIST_INDENT: Final = 2
_OPTION_DOC_INDENT: Final = "    "


def make_docs(schema: ParserSchema, *, colors: bool) -> str:
    """Render the help of an application: the options of the application, then one section per
    role in the given order. With `colors`, names are highlighted with ANSI escape sequences.

    The text is that of the distage role launcher, byte for byte, which includes lines that
    consist of indentation only.
    """
    g = schema.global_args_schema
    out = ""
    main = _format_parser(g.parser, g.doc, g.notes, _OPTIONS_INDENT, _GLOBAL_DOC_INDENT, colors)
    if main:
        out += main + "\n\n"
    return out + "\n".join(_format_role_help(d, colors) for d in schema.descriptors)


def _paint(text: str, colors: bool, *codes: str) -> str:
    if not colors:
        return text
    return "".join(codes) + text + _ANSI_RESET


def _format_role_help(role: RoleParserSchema, colors: bool) -> str:
    out = _paint(f":{role.id}", colors, _ANSI_GREEN, _ANSI_BOLD)
    if not role.parser.is_empty():
        out += _paint(" [options]", colors, _ANSI_YELLOW)
    if role.free_args_allowed:
        out += _paint(" <args>", colors, _ANSI_MAGENTA)
    out += "\n"
    doc = _format_parser(
        role.parser, role.doc, role.notes, _OPTIONS_INDENT, _ROLE_DOC_INDENT, colors
    )
    if doc:
        out += "\n" + doc + "\n"
    return out


def _shift(text: str, delta: int) -> str:
    """Indent every line, empty ones too."""
    pad = " " * delta
    return "\n".join(pad + line for line in text.split("\n"))


def _trim(text: str) -> str:
    return text.strip(_JAVA_TRIM_CHARS)


def _format_parser(
    parser: ParserDef,
    doc: str | None,
    notes: str | None,
    options_shift: int,
    doc_shift: int,
    colors: bool,
) -> str:
    parts: list[str] = []
    if doc:
        parts.append(_shift(_trim(doc), doc_shift))
    if not parser.is_empty():
        options = "\n\n".join(_format_arg(a, colors) for a in parser.enumerate())
        text = "Options:\n\n" + _shift(options, _OPTION_LIST_INDENT) + "\n"
        parts.append(_shift(_trim(text), options_shift))
    if notes:
        parts.append(_shift(_trim(notes), doc_shift))
    return "\n\n".join(parts)


def _format_arg(arg: ArgDef, colors: bool) -> str:
    usage = _format_info(False, arg, colors)
    if arg.short is not None:
        usage = _format_info(True, arg, colors) + ", " + usage
    return usage + "\n" + _OPTION_DOC_INDENT + arg.doc


def _format_info(short: bool, arg: ArgDef, colors: bool) -> str:
    prefix = "-"
    if short:
        assert arg.short is not None, "the short form of an option without a short name"
        name = arg.short
    else:
        name = arg.long
        if arg.takes_value:
            prefix = "--"
    base = _paint(prefix + name, colors, _ANSI_YELLOW)
    if not arg.takes_value:
        return base
    assert arg.value_doc is not None, "an option with a value has a doc of the value"
    return base + (" " if short else "=") + arg.value_doc
