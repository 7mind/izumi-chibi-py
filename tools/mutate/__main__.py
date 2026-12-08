"""
Checks that the tests notice a fixed list of single changes to the library.

Every mutant replaces one fragment of one file. It is applied to a copy of the project in a
temporary directory, never to the working tree, and the tests named for it are run there. A mutant
that the tests still pass with has survived; a mutant whose code does not import proves nothing
and is invalid. Both make the command fail.

    uv run python -m tools.mutate              # all mutants
    uv run python -m tools.mutate --run rule   # the mutants whose name contains "rule"
    uv run python -m tools.mutate --jobs 8     # at most 8 mutants at a time
"""

import argparse
import enum
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Final, assert_never

from tools.mutate.mutants import MUTANTS, Mutant

# What the tests need of the project, relative to its root: the tests of the documents read the
# README, the documents and the examples.
COPIED: Final = ("src", "tests", "pyproject.toml", "README.md", "docs", "examples")
SOURCES: Final = "src"
# Not copied: caches of the working tree would hide a mutant or cost time, and drafts are local.
IGNORED: Final = ("__pycache__", ".*", "*.pyc", "drafts")

# The exit codes of pytest.
PYTEST_PASSED: Final = 0
PYTEST_FAILED: Final = 1

# A run that takes longer says nothing: a mutant must fail a test, not hang one.
TIMEOUT_SECONDS: Final = 300
# How much of the output of a run is shown for a mutant that is not killed.
SHOWN_LINES: Final = 12


class Result(enum.Enum):
    """What the tests made of one mutant."""

    KILLED = enum.auto()
    """A test failed."""
    SURVIVED = enum.auto()
    """Every test passed."""
    INVALID = enum.auto()
    """The mutated code does not compile or import, the tests could not be collected, or the run
    did not end in time."""


@dataclass(frozen=True, slots=True)
class Run:
    """One run of pytest."""

    exit_code: int | None
    """`None` when the run was stopped after `TIMEOUT_SECONDS`."""
    output: str


@dataclass(frozen=True, slots=True)
class Judged:
    """A mutant and what the tests made of it."""

    mutant: Mutant
    result: Result
    detail: str
    """For an invalid mutant, why it is invalid."""


class MutateError(Exception):
    """The run cannot say anything about the mutants; the message says why."""


def project_root() -> Path:
    """The directory of the project: the one that holds `pyproject.toml`, above this file."""
    root = Path(__file__).resolve().parents[2]
    assert (root / "pyproject.toml").is_file(), f"{root} is not the root of the project"
    return root


def copy_project(root: Path, to: Path) -> None:
    """Copies what the tests need into the directory `to`, which must not exist."""
    to.mkdir()
    ignore = shutil.ignore_patterns(*IGNORED)
    for name in COPIED:
        source = root / name
        if source.is_dir():
            shutil.copytree(source, to / name, ignore=ignore)
        else:
            shutil.copy2(source, to / name)


def run_tests(copy: Path, targets: tuple[str, ...]) -> Run:
    """Runs pytest on the targets in a copy of the project, against the sources of that copy."""
    environment = dict(os.environ)
    # the sources of the copy come before the installed package, which is the working tree
    environment["PYTHONPATH"] = str(copy / SOURCES)
    # A cached module is taken for current when the size and the second of the last change of its
    # source agree, as they can for a mutant.
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    command = [sys.executable, "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider", *targets]
    try:
        done = subprocess.run(
            command,
            cwd=copy,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return Run(None, f"no result after {TIMEOUT_SECONDS} seconds")
    return Run(done.returncode, done.stdout)


def first_lines(text: str, count: int) -> str:
    """The first lines of a text, indented."""
    lines = text.strip().splitlines()[:count]
    return "\n".join("    " + line for line in lines)


def stale(root: Path, mutants: tuple[Mutant, ...]) -> list[str]:
    """Says which mutants do not apply: the code may have moved on since the list was written."""
    problems: list[str] = []
    texts: dict[str, str] = {}
    for mutant in mutants:
        path = root / mutant.file
        if not path.is_file():
            problems.append(f"{mutant.name}: there is no file {mutant.file}")
            continue
        if mutant.file not in texts:
            texts[mutant.file] = path.read_text(encoding="utf-8")
        count = texts[mutant.file].count(mutant.old)
        if count != 1:
            problems.append(
                f"{mutant.name}: the fragment occurs {count} times in {mutant.file}, "
                f"expected once:\n{mutant.old}"
            )
        if mutant.old == mutant.new:
            problems.append(f"{mutant.name}: the replacement equals the fragment")
    return problems


def judge(copy: Path, mutant: Mutant) -> Judged:
    """Applies one mutant to a copy, runs its tests and restores the copy."""
    path = copy / mutant.file
    original = path.read_text(encoding="utf-8")
    assert original.count(mutant.old) == 1, f"{mutant.name}: checked before any mutant was run"
    mutated = original.replace(mutant.old, mutant.new)
    try:
        compile(mutated, mutant.file, "exec")
    except SyntaxError as error:
        return Judged(mutant, Result.INVALID, f"    does not compile: {error}")
    path.write_text(mutated, encoding="utf-8")
    try:
        run = run_tests(copy, mutant.tests)
    finally:
        path.write_text(original, encoding="utf-8")
    if run.exit_code == PYTEST_PASSED:
        return Judged(mutant, Result.SURVIVED, "")
    if run.exit_code == PYTEST_FAILED:
        return Judged(mutant, Result.KILLED, "")
    # an error of collection, of the command line or of pytest itself, or no result in time
    return Judged(mutant, Result.INVALID, first_lines(run.output, SHOWN_LINES))


def default_jobs() -> int:
    """The number of processors that this process may use."""
    if sys.version_info >= (3, 13):
        count = os.process_cpu_count()
    else:
        count = os.cpu_count()
    return count or 1


def run(selection: str, jobs: int) -> int:
    """Judges the selected mutants, prints one line for each and the totals; returns the exit code."""
    selected = tuple(mutant for mutant in MUTANTS if selection in mutant.name)
    if not selected:
        raise MutateError(f"no mutant matches {selection!r}")
    names = [mutant.name for mutant in MUTANTS]
    repeated = sorted({name for name in names if names.count(name) > 1})
    if repeated:
        raise MutateError("names that several mutants have:\n" + "\n".join(repeated))
    root = project_root()
    # every mutant must apply before any is run
    problems = stale(root, selected)
    if problems:
        raise MutateError(f"{len(problems)} mutants do not apply:\n\n" + "\n\n".join(problems))

    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="distage-mutants-") as work:
        copies: queue.SimpleQueue[Path] = queue.SimpleQueue()
        workers = min(jobs, len(selected))
        for number in range(workers):
            copy = Path(work) / str(number)
            copy_project(root, copy)
            copies.put(copy)

        def clean_run(suite: tuple[str, ...]) -> Run:
            copy = copies.get()
            try:
                return run_tests(copy, suite)
            finally:
                copies.put(copy)

        def judged_on_a_copy(mutant: Mutant) -> Judged:
            copy = copies.get()
            try:
                return judge(copy, mutant)
            finally:
                copies.put(copy)

        with ThreadPoolExecutor(max_workers=workers) as pool:
            # the unmodified copy must pass, otherwise a failing test says nothing about a mutant
            suites = tuple(dict.fromkeys(mutant.tests for mutant in selected))
            for suite, clean in zip(suites, pool.map(clean_run, suites), strict=True):
                if clean.exit_code != PYTEST_PASSED:
                    raise MutateError(
                        f"the tests {' '.join(suite)} fail without any mutant:\n{clean.output}"
                    )
            judged = list(pool.map(judged_on_a_copy, selected))

    counts = dict.fromkeys(Result, 0)
    for one in judged:
        counts[one.result] += 1
        match one.result:
            case Result.KILLED:
                print(f"killed    {one.mutant.name}")
            case Result.SURVIVED:
                print(f"SURVIVED  {one.mutant.name}")
            case Result.INVALID:
                print(f"INVALID   {one.mutant.name}\n{one.detail}")
            case _:
                assert_never(one.result)
    survived, invalid = counts[Result.SURVIVED], counts[Result.INVALID]
    print(f"{time.monotonic() - started:.0f} seconds on {workers} processes")
    print(
        f"{len(judged)} mutants: {counts[Result.KILLED]} killed, "
        f"{survived} survived, {invalid} invalid"
    )
    return 1 if survived + invalid > 0 else 0


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="python -m tools.mutate",
        description="Check that the tests notice a fixed list of single changes to the library.",
    )
    parser.add_argument(
        "--run", default="", metavar="TEXT", help="only the mutants whose name contains TEXT"
    )
    parser.add_argument(
        "--jobs",
        type=int,
        default=default_jobs(),
        metavar="N",
        help="how many mutants run at a time (default: the number of processors)",
    )
    arguments = parser.parse_args()
    if arguments.jobs < 1:
        parser.error("--jobs must be at least 1")
    try:
        return run(arguments.run, arguments.jobs)
    except MutateError as error:
        print(f"mutate: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
