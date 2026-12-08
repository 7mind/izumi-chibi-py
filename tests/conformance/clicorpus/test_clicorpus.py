"""Replay of the recorded answers of the upstream parser and help formatter."""

import re

import pytest

from izumi.distage import cli
from tests.conformance.clicorpus.support import (
    CORPUS_SHA256,
    DOC_NAMES,
    Corpus,
    canon,
    corpus_digest,
    doc_schemas,
    load,
)

EXPECTED_COMMAND_LINES = 34_425
EXPECTED_SCHEMAS = 6
MAX_REPORTED_MISMATCHES = 5
ANSI_SEQUENCE = re.compile("\x1b\\[[0-9]+m")


@pytest.fixture(scope="module")
def corpus() -> Corpus:
    return load()


def test_the_corpus_is_the_recorded_file() -> None:
    assert corpus_digest() == CORPUS_SHA256


def test_the_corpus_has_the_expected_extent(corpus: Corpus) -> None:
    assert len(corpus.cases) == EXPECTED_COMMAND_LINES
    assert len(corpus.docs) == EXPECTED_SCHEMAS
    assert corpus.header[0] == "command-line parser conformance corpus"
    assert corpus.header[1] == "oracle: io.7mind.izumi:fundamentals-platform_2.13:1.2.25"


def test_the_corpus_covers_roles_and_duplicated_roles(corpus: Corpus) -> None:
    answers = [case.upstream for case in corpus.cases]
    assert any(answer.startswith("ERR ") for answer in answers)
    assert any(" | " in answer for answer in answers)


def test_every_command_line_parses_as_upstream_parses_it(corpus: Corpus) -> None:
    mismatches: list[tuple[list[str], str, str]] = []
    for case in corpus.cases:
        got = canon(case.args)
        if got != case.upstream:
            mismatches.append((case.args, case.upstream, got))
    assert mismatches[:MAX_REPORTED_MISMATCHES] == []


def test_the_help_is_upstreams_byte_for_byte(corpus: Corpus) -> None:
    schemas = doc_schemas()
    assert len(schemas) == EXPECTED_SCHEMAS
    assert set(schemas) == set(DOC_NAMES) == set(corpus.docs)
    for name in DOC_NAMES:
        assert cli.make_docs(schemas[name], colors=False) == corpus.docs[name], name


def test_the_recorded_help_is_what_the_tests_think_it_is(corpus: Corpus) -> None:
    assert (
        "  Options:\n  \n    -ll {trace|debug|info|warn|error|critical}, "
        "--log-level-root={trace|debug|info|warn|error|critical}\n        root log level\n"
    ) in corpus.docs["launcher"]


def test_colors_change_only_the_escape_sequences() -> None:
    for name, schema in doc_schemas().items():
        plain = cli.make_docs(schema, colors=False)
        colored = cli.make_docs(schema, colors=True)
        assert ANSI_SEQUENCE.sub("", colored) == plain, name
        assert "\x1b" not in plain, name
