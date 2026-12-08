"""Tests that mutants of the command line asked for (see tools/mutate)."""

from izumi.distage import cli
from izumi.distage.cli import GlobalArgsSchema, ParserDef, ParserSchema


def test_the_help_trims_what_java_trims_and_keeps_other_white_space_of_unicode() -> None:
    # java.lang.String.trim removes the characters up to U+0020 and nothing else: a no-break
    # space and an em space stay, U+0000 goes, which str.strip() would treat the other way round
    doc = "\x00 \u00a0about\u2003 \x01"
    schema = ParserSchema(GlobalArgsSchema(ParserDef.EMPTY, doc, None), ())

    assert cli.make_docs(schema, colors=False) == "\u00a0about\u2003\n\n"
