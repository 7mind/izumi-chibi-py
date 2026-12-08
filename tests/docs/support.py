"""
Reading the Markdown documents and running what they show.

A fenced block of a document is one of these, according to its language and to the HTML comment
on the line directly before its opening fence (the marker):

| Language | Marker | The block |
| --- | --- | --- |
| python | none | is run on its own, as a script |
| python | `<!-- continues -->` | is run after the Python block before it, in the same namespace |
| python | `<!-- fragment -->` | is not run; it must be valid syntax |
| any | `<!-- quotes PATH -->` | equals the file at PATH, relative to the repository |
| text | `<!-- output -->` | equals what the Python block before it printed |
| not python | none | is not checked |

Anything else is refused, so that a misspelt marker does not turn a checked block into prose.
"""

from __future__ import annotations

import contextlib
import enum
import io
import logging
import re
import sys
import types
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent

# The file name that the code of a block is compiled under: positions of definitions that an
# output shows read `example.py:12`, with the line counted from the start of the script.
SCRIPT_NAME = "example.py"

_FENCE = re.compile(r"^```(\w*)\s*$")
_MARKER = re.compile(r"^<!--\s*(.*?)\s*-->$")
_QUOTES = re.compile(r"^quotes (\S+)$")
_LINK = re.compile(r"\]\(([^)\s]+)\)")
_HEADING = re.compile(r"^#+ +(.*?)\s*$")
_REMOTE = ("http://", "https://", "mailto:")


class Role(enum.Enum):
    """What the tests do with a block."""

    RUN = enum.auto()
    CONTINUE = enum.auto()
    FRAGMENT = enum.auto()
    QUOTE = enum.auto()
    OUTPUT = enum.auto()
    PLAIN = enum.auto()


@dataclass(frozen=True, slots=True)
class Block:
    """A fenced block: where it is, what it holds and what the tests do with it."""

    document: str
    line: int
    language: str
    role: Role
    quoted: str | None
    text: str

    @property
    def where(self) -> str:
        return f"{self.document}:{self.line}"


@dataclass(frozen=True, slots=True)
class Counts:
    """How many blocks of a document the tests run, skip and compare."""

    run: int
    fragments: int
    quotes: int
    outputs: int


def documents() -> list[str]:
    """The documents that are checked: the README and everything in docs/, relative to the root."""
    found = ["README.md", *sorted(f"docs/{path.name}" for path in (ROOT / "docs").glob("*.md"))]
    return [document for document in found if (ROOT / document).is_file()]


def _role(document: str, line: int, language: str, marker: str | None) -> tuple[Role, str | None]:
    where = f"{document}:{line}"
    if marker is not None:
        quotes = _QUOTES.match(marker)
        if quotes is not None:
            return Role.QUOTE, quotes.group(1)
    if language == "python":
        if marker is None:
            return Role.RUN, None
        if marker == "continues":
            return Role.CONTINUE, None
        if marker == "fragment":
            return Role.FRAGMENT, None
        raise ValueError(f"{where}: unknown marker {marker!r} before a python block")
    if marker is None:
        return Role.PLAIN, None
    if marker == "output" and language == "text":
        return Role.OUTPUT, None
    raise ValueError(f"{where}: unknown marker {marker!r} before a {language or 'plain'} block")


def blocks(document: str) -> list[Block]:
    """The fenced blocks of a document, in order."""
    lines = (ROOT / document).read_text(encoding="utf-8").split("\n")
    found: list[Block] = []
    at = 0
    while at < len(lines):
        opening = _FENCE.match(lines[at])
        if opening is None:
            at += 1
            continue
        marked = _MARKER.match(lines[at - 1]) if at > 0 else None
        end = at + 1
        while end < len(lines) and lines[end] != "```":
            end += 1
        if end == len(lines):
            raise ValueError(f"{document}:{at + 1}: the block is not closed")
        language = opening.group(1)
        role, quoted = _role(
            document, at + 1, language, None if marked is None else marked.group(1)
        )
        text = "".join(f"{line}\n" for line in lines[at + 1 : end])
        found.append(Block(document, at + 1, language, role, quoted, text))
        at = end + 1
    return found


def counts(document: str) -> Counts:
    """Count the blocks of a document by what the tests do with them."""
    roles = [block.role for block in blocks(document)]
    return Counts(
        run=roles.count(Role.RUN) + roles.count(Role.CONTINUE),
        fragments=roles.count(Role.FRAGMENT),
        quotes=roles.count(Role.QUOTE),
        outputs=roles.count(Role.OUTPUT),
    )


@dataclass(frozen=True, slots=True)
class Script:
    """
    Python blocks that run as one script: a block and those that continue it. `outputs` has, for
    every block, the output block that follows it, if the document shows one.
    """

    parts: tuple[Block, ...]
    outputs: tuple[Block | None, ...]

    @property
    def where(self) -> str:
        return self.parts[0].where


def scripts(document: str) -> list[Script]:
    """The scripts of a document, in order."""
    found: list[tuple[list[Block], list[Block | None]]] = []
    last_python: Block | None = None
    for block in blocks(document):
        if block.role is Role.RUN:
            found.append(([block], [None]))
        elif block.role is Role.CONTINUE:
            if not found:
                raise ValueError(f"{block.where}: there is no block to continue")
            found[-1][0].append(block)
            found[-1][1].append(None)
        elif block.role is Role.OUTPUT:
            ran = last_python is not None and last_python.role in (Role.RUN, Role.CONTINUE)
            if not ran or found[-1][1][-1] is not None:
                raise ValueError(f"{block.where}: an output block follows a python block that runs")
            found[-1][1][-1] = block
        if block.language == "python" or block.role is Role.OUTPUT:
            last_python = block
    return [Script(tuple(parts), tuple(outputs)) for parts, outputs in found]


@contextlib.contextmanager
def _as_main(module: types.ModuleType) -> Iterator[None]:
    """
    Let a module be `__main__` and restore afterwards what a script may change for the process:
    the module table entry and the root logger.
    """
    root = logging.getLogger()
    main, handlers, level = sys.modules["__main__"], list(root.handlers), root.level
    sys.modules["__main__"] = module
    try:
        yield
    finally:
        sys.modules["__main__"] = main
        root.handlers[:] = handlers
        root.setLevel(level)


def run(script: Script) -> list[str]:
    """
    Run the blocks of a script one after another, as the module `__main__`, and return what each
    of them printed. Lines are counted through the whole script, as if the blocks were one file.
    """
    module = types.ModuleType("__main__")
    printed: list[str] = []
    lines_before = 0
    with _as_main(module):
        for part in script.parts:
            code = compile("\n" * lines_before + part.text, SCRIPT_NAME, "exec")
            lines_before += part.text.count("\n")
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                try:
                    exec(code, module.__dict__)
                except BaseException as error:
                    error.add_note(f"raised by the block at {part.where}")
                    raise
            printed.append(output.getvalue())
    return printed


def _prose(document: str) -> list[str]:
    """The lines of a document that are outside its fenced blocks."""
    lines = (ROOT / document).read_text(encoding="utf-8").split("\n")
    inside = False
    prose: list[str] = []
    for line in lines:
        if line.lstrip().startswith("```"):
            inside = not inside
        elif not inside:
            prose.append(line)
    return prose


def anchors(document: str) -> set[str]:
    """The anchors of the headings of a document, as GitHub derives them from the titles."""
    found: set[str] = set()
    for line in _prose(document):
        heading = _HEADING.match(line)
        if heading is not None:
            title = heading.group(1).lower().replace("`", "")
            kept = "".join(c for c in title if c.isalnum() or c in " -_")
            found.add(kept.replace(" ", "-"))
    return found


def local_links(document: str) -> list[tuple[str, str]]:
    """
    The links of a document that lead into the repository, each as the path of the file it names,
    relative to the root, and its anchor (empty without one).
    """
    here = (ROOT / document).parent
    found: list[tuple[str, str]] = []
    for line in _prose(document):
        for target in _LINK.findall(line):
            if target.startswith(_REMOTE):
                continue
            path, _, anchor = target.partition("#")
            file = (ROOT / document) if path == "" else (here / path)
            found.append((str(file.resolve().relative_to(ROOT)), anchor))
    return found
