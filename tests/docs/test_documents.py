"""
The documents show what the library does: every Python block of the README and of docs/ runs, and
every quotation of a file and of an output is exact. `tests/docs/support.py` describes the markers.
"""

from __future__ import annotations

import pytest

from tests.docs.support import (
    ROOT,
    Block,
    Counts,
    Role,
    Script,
    anchors,
    blocks,
    counts,
    documents,
    local_links,
    run,
    scripts,
)

# What every document holds. A block that stops being run, or an output that stops being compared,
# changes these numbers.
EXPECTED = {
    "README.md": Counts(run=18, fragments=2, quotes=2, outputs=17),
    "docs/activation-semantics.md": Counts(run=2, fragments=0, quotes=0, outputs=2),
    "docs/architecture.md": Counts(run=0, fragments=0, quotes=0, outputs=0),
    "docs/design-decisions.md": Counts(run=0, fragments=0, quotes=0, outputs=0),
    "docs/migration-0.2.md": Counts(run=15, fragments=11, quotes=0, outputs=14),
    "docs/roles.md": Counts(run=9, fragments=2, quotes=0, outputs=9),
    "docs/upstream-reference.md": Counts(run=0, fragments=0, quotes=0, outputs=0),
}

_SCRIPTS = [script for document in documents() for script in scripts(document)]
_BLOCKS = [block for document in documents() for block in blocks(document)]


def test_every_document_is_listed_with_its_counts() -> None:
    assert {document: counts(document) for document in documents()} == EXPECTED


@pytest.mark.parametrize("script", _SCRIPTS, ids=lambda script: script.where)
def test_a_python_block_runs_and_prints_what_the_document_says(script: Script) -> None:
    printed = run(script)
    for part, output, shown in zip(script.parts, printed, script.outputs, strict=True):
        if shown is not None:
            assert output == shown.text, f"{shown.where} is not the output of {part.where}"


@pytest.mark.parametrize(
    "block", [block for block in _BLOCKS if block.role is Role.QUOTE], ids=lambda block: block.where
)
def test_a_quotation_equals_the_file(block: Block) -> None:
    assert block.quoted is not None
    assert block.text == (ROOT / block.quoted).read_text(encoding="utf-8"), (
        f"{block.where} does not quote {block.quoted} as it is"
    )


@pytest.mark.parametrize(
    "block",
    [block for block in _BLOCKS if block.role is Role.FRAGMENT],
    ids=lambda block: block.where,
)
def test_a_fragment_is_valid_python(block: Block) -> None:
    compile(block.text, block.where, "exec")


@pytest.mark.parametrize("document", documents())
def test_every_link_into_the_repository_leads_somewhere(document: str) -> None:
    for path, anchor in local_links(document):
        assert (ROOT / path).exists(), f"{document} links to {path}, which does not exist"
        if anchor:
            assert anchor in anchors(path), f"{document} links to {path}#{anchor}: no such heading"
