"""
The numbers that the README states under "How it was checked" are those of the tests: each is a
constant that a test asserts, or the length of a list that a command works through.
"""

from __future__ import annotations

from tests.conformance import test_replay
from tests.conformance.clicorpus import test_clicorpus
from tests.docs.support import ROOT
from tests.docs.test_documents import EXPECTED
from tests.planner import test_corpus
from tests.provision import test_failure_injection
from tests.solver import test_verify
from tools.mutate.mutants import MUTANTS

HEADING = "## How it was checked"


def section(document: str, heading: str) -> str:
    """The text of a section of a document: from its heading to the next heading of that level."""
    text = (ROOT / document).read_text(encoding="utf-8")
    start = text.index(f"\n{heading}\n")
    level = heading.split(" ", 1)[0]
    end = text.find(f"\n{level} ", start + 1)
    return text[start : len(text) if end == -1 else end]


def row(table: str, first_cell: str) -> str:
    """The row of a Markdown table that begins with the given cell."""
    rows = [line for line in table.split("\n") if line.startswith(f"| {first_cell} |")]
    assert len(rows) == 1, f"{len(rows)} rows begin with {first_cell!r}"
    return rows[0]


def test_the_readme_states_the_numbers_that_the_tests_assert() -> None:
    table = section("README.md", HEADING)
    stated = {
        "Selection of bindings": (
            test_replay.CASES,
            test_replay.IDENTICAL,
            test_replay.MODULE_WIDE_REFUSALS,
        ),
        "Verification": (test_verify.ORACLE_PROBLEMS_DEFAULT,),
        "Releases": (
            test_failure_injection.PLANS_AT_LEAST,
            test_failure_injection.FAILURES_AT_LEAST,
        ),
        "Command-line parser": (
            test_clicorpus.EXPECTED_COMMAND_LINES,
            test_clicorpus.EXPECTED_SCHEMAS,
        ),
        "The tests themselves": (len(MUTANTS),),
        "These documents": (sum(counts.run for counts in EXPECTED.values()),),
    }
    for first_cell, numbers in stated.items():
        line = row(table, first_cell)
        for number in numbers:
            assert f" {number:,} " in line, f"the row {first_cell!r} does not state {number:,}"


def test_the_two_replays_of_the_corpus_assert_the_same_numbers() -> None:
    assert (test_corpus.CASES, test_corpus.IDENTICAL, test_corpus.MODULE_WIDE_REFUSALS) == (
        test_replay.CASES,
        test_replay.IDENTICAL,
        test_replay.MODULE_WIDE_REFUSALS,
    )
