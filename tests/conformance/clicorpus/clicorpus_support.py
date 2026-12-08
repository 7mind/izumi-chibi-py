"""Test support for the recorded answers of the upstream command-line parser: the loader of the
corpus, the canonical form of a parse, and the schemas of the recorded help."""

import gzip
import hashlib
from dataclasses import dataclass
from pathlib import Path

from izumi.distage import cli

CORPUS_PATH = Path(__file__).with_name("upstream-1.2.25.txt.gz")
CORPUS_SHA256 = "6282c2c9104988ed92373329cc49491ebcd23e33a97c7100afa63d02aa2e93b4"

# The names of the help schemas that the Scala driver knows.
DOC_NAMES = ("launcher", "empty", "global-doc", "roles-only", "whitespace", "options-no-doc")

_EMPTY_ENCODED = "."
_NO_ITEMS = "-"


def corpus_digest() -> str:
    return hashlib.sha256(CORPUS_PATH.read_bytes()).hexdigest()


def _encode(text: str) -> str:
    if text == "":
        return _EMPTY_ENCODED
    return text.encode("utf-8").hex()


def _decode(text: str) -> str:
    if text == _EMPTY_ENCODED:
        return ""
    return bytes.fromhex(text).decode("utf-8")


def _list(items: list[str]) -> str:
    return ",".join(items) if items else _NO_ITEMS


def _entrypoint(args: cli.EntrypointArgs) -> str:
    raw = _list([_encode(a) for a in args.raw])
    flags = _list([_encode(f.name) for f in args.flags])
    values = _list([_encode(v.name) + ":" + _encode(v.value) for v in args.values])
    free = _list([_encode(a) for a in args.free_args])
    return f"r={raw};f={flags};v={values};a={free}"


def canon_parsed(parsed: cli.RoleAppArgs) -> str:
    """Render a parsed command line as the Scala driver renders an upstream answer."""
    out = "OK " + _entrypoint(parsed.global_parameters)
    for role in parsed.roles:
        out += " | " + _encode(role.role) + " " + _entrypoint(role.role_parameters)
    return out


def canon(args: list[str]) -> str:
    """Render the outcome of `cli.parse` as the Scala driver renders an upstream answer."""
    try:
        return canon_parsed(cli.parse(args))
    except cli.DuplicatedRolesError as e:
        return "ERR " + _list([_encode(role) for role in e.roles])


@dataclass(frozen=True, slots=True)
class Case:
    """One recorded answer of the upstream parser; `upstream` is in the form of `canon`."""

    args: list[str]
    upstream: str


@dataclass(frozen=True, slots=True)
class Corpus:
    """A recorded run of the driver: header lines, command lines with answers, and the text of
    the help for each named schema."""

    header: list[str]
    cases: list[Case]
    docs: dict[str, str]


def load() -> Corpus:
    """Read the corpus: comment lines, then one `P <args> => <answer>` or `D <name> <text>` per
    line."""
    header: list[str] = []
    cases: list[Case] = []
    docs: dict[str, str] = {}
    with gzip.open(CORPUS_PATH, "rt", encoding="utf-8", newline="\n") as lines:
        for n, line in enumerate(lines, start=1):
            line = line.removesuffix("\n")
            if line.startswith("# "):
                header.append(line[2:])
            elif line.startswith("P "):
                encoded, separator, answer = line[2:].partition(" => ")
                assert separator, f"line {n}: no answer in {line!r}"
                args = [] if encoded == _NO_ITEMS else [_decode(t) for t in encoded.split(",")]
                cases.append(Case(args, answer))
            elif line.startswith("D "):
                name, separator, encoded = line[2:].partition(" ")
                assert separator, f"line {n}: no text in {line!r}"
                docs[name] = _decode(encoded)
            else:
                raise AssertionError(f"line {n}: unexpected line {line!r}")
    return Corpus(header, cases, docs)


def doc_schemas() -> dict[str, cli.ParserSchema]:
    """The schemas that the Scala driver builds for the upstream help formatter."""
    launcher = cli.ParserDef(
        cli.arg(
            "log-level-root",
            "root log level",
            "{trace|debug|info|warn|error|critical}",
            short="ll",
        ),
        cli.arg("log-format", "log format", "{text|json}", short="lf"),
        cli.flag("debug-dump-graph", "dump DI graph for debugging"),
        cli.arg("use", "activate a choice on functionality axis", "<axis>:<choice>", short="u"),
    )
    convert = cli.ParserDef(
        cli.arg("quality", "output quality", "<0..100>", short="q"),
        cli.flag("force", "overwrite the output", short="f"),
        cli.arg("format", "output format", "{jpg|png}"),
        cli.flag("quiet", "print nothing"),
    )
    multiline = cli.ParserDef(
        cli.arg("alpha", "first line\nsecond line", "<v>", short="a"),
        cli.flag("beta", ""),
    )

    base_doc = (
        "izumi/distage role application launcher\n\nGeneral commandline format:\n\n"
        "  * launcher [launcher options] [:role-name [role options] -- <role-args>]"
    )
    notes = (
        "Notes:\n\n  * Example:\n\n    launcher :help :my-role -- my-role-arg :role2\n\n"
        "Available functionality choices:\n  - repo:\n    - prod\n    - dummy"
    )
    no_global = cli.GlobalArgsSchema(cli.ParserDef.EMPTY, None, None)

    return {
        "launcher": cli.ParserSchema(
            cli.GlobalArgsSchema(launcher, base_doc, notes),
            (
                cli.RoleParserSchema(
                    "convert",
                    convert,
                    "convert images",
                    "Notes:\n\n  * the input is not modified",
                    True,
                ),
                cli.RoleParserSchema(
                    "help", cli.ParserDef.EMPTY, "show commandline help", None, False
                ),
                cli.RoleParserSchema("bare", cli.ParserDef.EMPTY, None, None, False),
                cli.RoleParserSchema("args-only", cli.ParserDef.EMPTY, None, None, True),
            ),
        ),
        "empty": cli.ParserSchema(no_global, ()),
        "global-doc": cli.ParserSchema(
            cli.GlobalArgsSchema(cli.ParserDef.EMPTY, "just a doc", None), ()
        ),
        "roles-only": cli.ParserSchema(
            no_global,
            (
                cli.RoleParserSchema("a", convert, None, None, False),
                cli.RoleParserSchema("b", cli.ParserDef.EMPTY, "b doc", "b notes", True),
            ),
        ),
        "whitespace": cli.ParserSchema(
            cli.GlobalArgsSchema(
                multiline, "\n\n  doc with\n\n  blank lines \n\n", "\tnotes\twith tabs\t\n"
            ),
            (cli.RoleParserSchema("w", multiline, "  d  ", "n\n\nn2", True),),
        ),
        "options-no-doc": cli.ParserSchema(
            cli.GlobalArgsSchema(convert, None, "notes only"),
            (cli.RoleParserSchema("z", cli.ParserDef.EMPTY, None, "only notes", False),),
        ),
    }
