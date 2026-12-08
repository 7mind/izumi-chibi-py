"""The command line of a role application: parser, declarations, check and help."""

import dataclasses
from collections.abc import Callable, Sequence

import pytest

from izumi.distage import cli
from izumi.distage.cli import (
    ArgDef,
    DuplicatedRolesError,
    EntrypointArgs,
    ParserDef,
    ParserDefinitionError,
    ParserSchema,
    RawFlag,
    RawValue,
    RoleAppArgs,
    RoleArgs,
    RoleParserSchema,
    UsageError,
    arg,
    flag,
    parse,
)
from izumi.distage.cli.quote import quote


def ep(
    raw: Sequence[str],
    flags: Sequence[str] = (),
    values: Sequence[tuple[str, str]] = (),
    free: Sequence[str] = (),
) -> EntrypointArgs:
    return EntrypointArgs(
        raw=tuple(raw),
        flags=tuple(RawFlag(f) for f in flags),
        values=tuple(RawValue(n, v) for n, v in values),
        free_args=tuple(free),
    )


def role(name: str, parameters: EntrypointArgs = EntrypointArgs.EMPTY) -> RoleArgs:
    return RoleArgs(role=name, role_parameters=parameters)


# Transcribed from upstream CliParserTest (izumi 27fc6cf7,
# fundamentals/fundamentals-platform/src/test/scala/izumi/fundamentals/platform/cli/CliParserTest.scala).
UPSTREAM_GLOBAL = ep(
    ["--help", "--x=y", "--logs=json"],
    flags=["help"],
    values=[("x", "y"), ("logs", "json")],
)
UPSTREAM_CASES = [
    (
        ["--help", "--x=y", "--logs=json", ":role1", "--config=xxx", "arg1", "arg2", ":role2"],
        RoleAppArgs(
            UPSTREAM_GLOBAL,
            (
                role(
                    "role1",
                    ep(
                        ["--config=xxx", "arg1", "arg2"],
                        values=[("config", "xxx")],
                        free=["arg1", "arg2"],
                    ),
                ),
                role("role2"),
            ),
        ),
    ),
    (
        [
            "--help",
            "--x=y",
            "--logs=json",
            ":role1",
            "--config=xxx",
            "arg1",
            "arg2",
            "--yyy=zzz",
            ":role2",
        ],
        RoleAppArgs(
            UPSTREAM_GLOBAL,
            (
                role(
                    "role1",
                    ep(
                        ["--config=xxx", "arg1", "arg2", "--yyy=zzz"],
                        values=[("config", "xxx"), ("yyy", "zzz")],
                        free=["arg1", "arg2"],
                    ),
                ),
                role("role2"),
            ),
        ),
    ),
    (
        [
            "--help",
            "--x=y",
            "--logsjson",
            ":role1",
            "--",
            "--config=xxx",
            "arg1",
            "arg2",
            "--yyy=zzz",
            ":role2",
        ],
        RoleAppArgs(
            ep(
                ["--help", "--x=y", "--logsjson"],
                flags=["help", "logsjson"],
                values=[("x", "y")],
            ),
            (
                role(
                    "role1",
                    ep(
                        ["--", "--config=xxx", "arg1", "arg2", "--yyy=zzz"],
                        free=["--config=xxx", "arg1", "arg2", "--yyy=zzz"],
                    ),
                ),
                role("role2"),
            ),
        ),
    ),
    (
        ["-x", "-aa", "bb", "-x", ":role1", "-x", "-x", "y", "-x", "--xx=yy"],
        RoleAppArgs(
            ep(["-x", "-aa", "bb", "-x"], flags=["x", "x"], values=[("aa", "bb")]),
            (
                role(
                    "role1",
                    ep(
                        ["-x", "-x", "y", "-x", "--xx=yy"],
                        flags=["x", "x"],
                        values=[("x", "y"), ("xx", "yy")],
                    ),
                ),
            ),
        ),
    ),
    (
        [":init", "./tmp"],
        RoleAppArgs(EntrypointArgs.EMPTY, (role("init", ep(["./tmp"], free=["./tmp"])),)),
    ),
    (
        [":init", "--target=./tmp"],
        RoleAppArgs(
            EntrypointArgs.EMPTY,
            (role("init", ep(["--target=./tmp"], values=[("target", "./tmp")])),),
        ),
    ),
    (
        [":init", "-t", "./tmp"],
        RoleAppArgs(
            EntrypointArgs.EMPTY,
            (role("init", ep(["-t", "./tmp"], values=[("t", "./tmp")])),),
        ),
    ),
]


@pytest.mark.parametrize(("args", "want"), UPSTREAM_CASES)
def test_upstream_cli_parser_test(args: list[str], want: RoleAppArgs) -> None:
    assert parse(args) == want


def test_upstream_single_dash_forms() -> None:
    assert parse(["-x"]).global_parameters.flags == (RawFlag("x"),)
    assert parse(["-x", "value"]).global_parameters.values == (RawValue("x", "value"),)
    assert parse(["--x=value"]).global_parameters.values == (RawValue("x", "value"),)


def test_a_role_starts_wherever_its_name_stands_also_after_the_separator() -> None:
    got = parse([":a", "--", "x", ":b", "y"])
    assert [r.role for r in got.roles] == ["a", "b"]
    assert got.roles[0].role_parameters.free_args == ("x",)
    assert got.roles[1].role_parameters.free_args == ("y",)


def test_a_lone_colon_is_an_argument_and_a_role_name_may_contain_colons() -> None:
    got = parse([":", ":a:b", ":"])
    assert got.global_parameters.free_args == (":",)
    assert got.roles[0].role == "a:b"
    assert got.roles[0].role_parameters.free_args == (":",)


def test_a_flag_followed_by_a_word_takes_the_word_as_its_value() -> None:
    got = parse(["--name", "value", "-a=b", "free"])
    assert got.global_parameters.values == (RawValue("name", "value"), RawValue("a=b", "free"))
    assert got.global_parameters.free_args == ()


def test_free_arguments_and_options_interleave_and_a_final_flag_stays_a_flag() -> None:
    got = parse(["one", "-f", "--g", "--h=1", "two", "-k"]).global_parameters
    assert got.free_args == ("one", "two")
    assert got.flags == (RawFlag("f"), RawFlag("g"), RawFlag("k"))
    assert got.values == (RawValue("h", "1"),)


def test_the_first_equals_sign_splits_and_names_and_values_may_be_empty() -> None:
    got = parse(["--a=b=c", "--=v", "--x=", "-"]).global_parameters
    assert got.values == (RawValue("a", "b=c"), RawValue("", "v"), RawValue("x", ""))
    assert got.flags == (RawFlag(""),)


def test_an_empty_command_line_has_no_arguments_and_no_roles() -> None:
    got = parse([])
    assert got.roles == ()
    assert got.global_parameters == EntrypointArgs.EMPTY


def test_the_arguments_are_kept_as_they_were_given() -> None:
    got = parse(["-a", ":r", "--", "-b"])
    assert got.global_parameters.raw == ("-a",)
    assert got.roles[0].role_parameters.raw == ("--", "-b")


def test_parse_does_not_change_its_input() -> None:
    args = ["-a", ":r", "--", "-b"]
    parse(args)
    assert args == ["-a", ":r", "--", "-b"]


def test_duplicated_roles_are_reported_sorted_with_the_parsed_arguments() -> None:
    with pytest.raises(DuplicatedRolesError) as caught:
        parse([":b", "-x", ":a", ":b", ":c", ":a", ":a"])
    error = caught.value
    assert error.roles == ("a", "b")
    assert str(error) == "duplicated roles: a, b"
    assert [r.role for r in error.parsed.roles] == ["b", "a", "b", "c", "a", "a"]
    assert error.parsed.roles[0].role_parameters.flags == (RawFlag("x"),)


def test_the_errors_of_the_command_line_have_a_common_base() -> None:
    assert issubclass(DuplicatedRolesError, cli.CliError)
    assert issubclass(UsageError, cli.CliError)
    assert issubclass(ParserDefinitionError, cli.CliError)


def test_example_is_the_format_of_a_command_line() -> None:
    assert cli.EXAMPLE.startswith("General commandline format:\n\n  [OPTION...] [ROLE...]\n")
    assert "role args here \\\n    :convert -- input.txt output.jpg\n" in cli.EXAMPLE
    assert cli.EXAMPLE.endswith("Try ':help' to get application specific help")


def test_help_with_colors_highlights_names() -> None:
    options = ParserDef(arg("port", "the port", "<n>", short="p"), flag("quiet", "say nothing"))
    schema = ParserSchema(
        cli.GlobalArgsSchema(ParserDef.EMPTY, None, None),
        (RoleParserSchema("serve", options, None, None, True),),
    )
    assert cli.make_docs(schema, colors=True) == (
        "\x1b[32m\x1b[1m:serve\x1b[0m\x1b[33m [options]\x1b[0m\x1b[35m <args>\x1b[0m\n\n"
        "  Options:\n  \n    \x1b[33m-p\x1b[0m <n>, \x1b[33m--port\x1b[0m=<n>\n"
        "        the port\n    \n    \x1b[33m-quiet\x1b[0m\n        say nothing\n"
    )


def test_an_empty_doc_or_notes_is_no_doc_or_notes_in_the_help() -> None:
    options = ParserDef(flag("quiet", "say nothing"))

    def schema(doc: str | None, notes: str | None) -> ParserSchema:
        return ParserSchema(
            cli.GlobalArgsSchema(options, doc, notes),
            (RoleParserSchema("r", options, doc, notes, False),),
        )

    assert cli.make_docs(schema("", ""), colors=False) == cli.make_docs(
        schema(None, None), colors=False
    )


LISTEN = arg("listen", "address", "<addr>", short="l")
VERBOSE = flag("verbose", "more output", short="v")
PLAIN = flag("plain", "no short name")


def test_parser_def_enumerates_options_in_the_order_of_declaration() -> None:
    definition = ParserDef(LISTEN, VERBOSE, PLAIN)
    assert not definition.is_empty()
    assert definition.enumerate() == (LISTEN, VERBOSE, PLAIN)
    assert definition.find("l") == LISTEN
    assert definition.find("verbose") == VERBOSE
    assert definition.find("x") is None


def test_the_empty_definition_declares_nothing() -> None:
    assert ParserDef.EMPTY.is_empty()
    assert ParserDef.EMPTY.enumerate() == ()
    assert ParserDef.EMPTY.find("x") is None
    assert ParserDef().is_empty()
    ParserDef.EMPTY.check(EntrypointArgs.EMPTY, free_args_allowed=False)


def test_an_option_matches_its_long_and_short_names_only() -> None:
    assert LISTEN.matches("listen")
    assert LISTEN.matches("l")
    assert not LISTEN.matches("li")
    assert PLAIN.matches("plain")
    assert not PLAIN.matches("")


def test_an_option_is_named_as_the_help_names_it() -> None:
    assert str(LISTEN) == "-l, --listen"
    assert str(VERBOSE) == "-v, -verbose"
    assert str(PLAIN) == "-plain"


def test_options_are_read_from_parsed_arguments() -> None:
    args = parse(["-l", "a", "--verbose", "--listen=b", "-x", "c", "-v"]).global_parameters
    assert args.find_value(LISTEN) == RawValue("l", "a")
    assert args.find_values(LISTEN) == (RawValue("l", "a"), RawValue("listen", "b"))
    assert args.find_value(VERBOSE) is None
    assert args.has_flag(VERBOSE)
    assert not args.has_flag(PLAIN)
    assert not args.has_flag(LISTEN)
    assert args.find_values(PLAIN) == ()


def test_an_empty_short_name_is_no_short_name() -> None:
    declared = flag("plain", "doc", short="")
    assert declared.short is None
    assert declared == ArgDef(long="plain", short=None, doc="doc", value_doc=None)
    assert not declared.matches("")
    assert str(declared) == "-plain"
    assert flag("x", "doc", short=None) == flag("x", "doc")


def test_an_option_with_an_empty_doc_renders_an_empty_doc_line() -> None:
    options = ParserDef(flag("a", ""), flag("b", "about b"))
    schema = ParserSchema(cli.GlobalArgsSchema(options, None, None), ())
    assert cli.make_docs(schema, colors=False) == (
        "  Options:\n  \n    -a\n        \n    \n    -b\n        about b\n\n"
    )


@pytest.mark.parametrize(
    ("problem", "declare"),
    [
        ("an option needs a name", lambda: flag("", "")),
        (
            'the long name "--port" of an option must be given without dashes',
            lambda: arg("--port", "", ""),
        ),
        (
            'the short name "-p" of an option must be given without dashes',
            lambda: arg("port", "", "", short="-p"),
        ),
        (
            "the long name \"a=b\" of an option must not contain '=' or a space",
            lambda: flag("a=b", ""),
        ),
        (
            "the short name \"a b\" of an option must not contain '=' or a space",
            lambda: flag("ab", "", short="a b"),
        ),
        (
            "the long name \"a\\tb\" of an option must not contain '=' or a space",
            lambda: flag("a\tb", ""),
        ),
        ('the option "x" has the same short and long name', lambda: flag("x", "", short="x")),
        (
            'the option name "port" is declared twice',
            lambda: ParserDef(arg("port", "", ""), flag("port", "")),
        ),
        (
            'the option name "p" is declared twice',
            lambda: ParserDef(arg("port", "", "", short="p"), flag("path", "", short="p")),
        ),
        (
            'the option name "u" is declared twice',
            lambda: ParserDef(arg("use", "", "", short="u"), flag("u", "")),
        ),
    ],
)
def test_a_mistake_in_a_declaration_raises_where_it_is_made(
    problem: str, declare: Callable[[], object]
) -> None:
    with pytest.raises(ParserDefinitionError) as caught:
        declare()
    assert problem in caught.value.problems
    assert str(caught.value) == "\n".join(caught.value.problems)


def test_every_problem_of_a_declaration_is_reported() -> None:
    with pytest.raises(ParserDefinitionError) as caught:
        flag("-a b", "", short="=c")
    assert caught.value.problems == (
        'the long name "-a b" of an option must be given without dashes',
        "the short name \"=c\" of an option must not contain '=' or a space",
    )
    with pytest.raises(ParserDefinitionError) as caught:
        ParserDef(arg("a", "", "", short="b"), flag("a", "", short="b"), flag("b", ""))
    assert caught.value.problems == (
        'the option name "a" is declared twice',
        'the option name "b" is declared twice',
        'the option name "b" is declared twice',
        'the option name "b" is declared twice',
    )


def test_an_option_takes_a_value_exactly_when_it_has_a_value_doc() -> None:
    assert LISTEN.takes_value
    assert not VERBOSE.takes_value
    assert arg("x", "doc", "").takes_value


def test_the_data_cannot_be_changed() -> None:
    definition = ParserDef(LISTEN)
    parsed = parse([":r", "-x"])
    for value, field in (
        (LISTEN, "long"),
        (definition, "_args"),
        (parsed, "roles"),
        (parsed.roles[0], "role"),
        (parsed.global_parameters, "raw"),
        (RawFlag("x"), "name"),
        (RawValue("x", "y"), "value"),
        (EntrypointArgs.EMPTY, "free_args"),
        (cli.GlobalArgsSchema(definition, None, None), "doc"),
    ):
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(value, field, value)
    assert not hasattr(definition, "__dict__")
    assert not hasattr(definition, "add")
    assert not hasattr(definition, "append")


def test_parsed_sequences_are_tuples() -> None:
    parsed = parse(["-a", "b", "--c=d", "e", ":r"])
    for field in dataclasses.fields(EntrypointArgs):
        assert isinstance(getattr(parsed.global_parameters, field.name), tuple)
    assert isinstance(parsed.roles, tuple)


@pytest.fixture
def options() -> ParserDef:
    return ParserDef(LISTEN, VERBOSE)


def test_check_accepts_declared_options(options: ParserDef) -> None:
    ok = parse(["-l", "a", "--listen=b", "-v", "--verbose"]).global_parameters
    options.check(ok, free_args_allowed=False)


def test_check_accepts_free_arguments_where_they_are_allowed(options: ParserDef) -> None:
    options.check(parse(["-v", "--", "x", "y"]).global_parameters, free_args_allowed=True)


@pytest.mark.parametrize(
    ("args", "free_allowed", "problems"),
    [
        (["-x"], False, ['unknown option "x"']),
        (["--y=1"], False, ['unknown option "y"']),
        (["-l"], False, ["the option -l, --listen needs a value"]),
        (["--listen"], False, ["the option -l, --listen needs a value"]),
        (
            ["-v", "file"],
            True,
            [
                'the flag -v, -verbose takes no value, but was given "file"; write free arguments after "--"'
            ],
        ),
        (
            ["--verbose=1"],
            False,
            [
                'the flag -v, -verbose takes no value, but was given "1"; write free arguments after "--"'
            ],
        ),
        (["a", "b"], False, ["unexpected arguments: a b"]),
        (
            ["x", "-q", "--z=1", "-l"],
            False,
            [
                'unknown option "q"',
                "the option -l, --listen needs a value",
                'unknown option "z"',
                "unexpected arguments: x",
            ],
        ),
        (["--a\\b\n=1"], False, ['unknown option "a\\\\b\\n"']),
        (["--x=\t\u00e9\u00a0"], False, ['unknown option "x"']),
    ],
)
def test_check_reports_every_problem_in_go_s_words(
    options: ParserDef, args: list[str], free_allowed: bool, problems: list[str]
) -> None:
    with pytest.raises(UsageError) as caught:
        options.check(parse(args).global_parameters, free_args_allowed=free_allowed)
    assert caught.value.problems == tuple(problems)
    assert str(caught.value) == "\n".join(problems)


def test_check_quotes_values(options: ParserDef) -> None:
    with pytest.raises(UsageError) as caught:
        options.check(
            parse(["-v", 'a"b\t\u00e9\u00a0\x7f']).global_parameters, free_args_allowed=False
        )
    assert caught.value.problems == (
        'the flag -v, -verbose takes no value, but was given "a\\"b\\t\u00e9\u00a0\\x7f"; '
        'write free arguments after "--"',
    )


def test_check_names_bytes_that_are_not_utf8_by_their_value(options: ParserDef) -> None:
    undecodable = "\udc80x"  # what sys.argv holds for the bytes 0x80 0x78
    with pytest.raises(UsageError) as caught:
        options.check(parse([f"--{undecodable}=1"]).global_parameters, free_args_allowed=False)
    assert caught.value.problems == ('unknown option "\\x80x"',)


def test_quote_does_not_depend_on_the_unicode_tables_of_the_interpreter() -> None:
    # one expected string for every interpreter
    assert quote("\u1c89") == '"\u1c89"'  # assigned since Unicode 16, so unassigned on 3.12
    assert quote("\u0085") == '"\\u0085"'
    assert quote("\u200b") == '"\u200b"'
    assert quote("\udc80") == '"\\x80"'
    assert quote('"\\') == '"\\"\\\\"'


def test_quote_escapes_control_characters_and_lone_surrogates() -> None:
    assert quote("\a\b\f\n\r\t\v") == '"\\a\\b\\f\\n\\r\\t\\v"'
    assert quote("\x00\x1f\x7f") == '"\\x00\\x1f\\x7f"'
    assert quote("\u0080\u009f") == '"\\u0080\\u009f"'
    assert quote("\udcff") == '"\\xff"'
    assert quote("\ud800\udc7f") == '"\\ud800\\udc7f"'
    assert quote("plain \u00e9\U0001f600") == '"plain \u00e9\U0001f600"'
    assert quote("") == '""'
