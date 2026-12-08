#!/usr/bin/env python3
"""
Development scripts of chibi-izumi.

Run: uv run python scripts.py <command>
"""

import subprocess
import sys
import tarfile
import tempfile
import zipfile
from collections.abc import Callable
from pathlib import Path

# The interpreters that the package supports; `matrix` runs the tests on each of them.
SUPPORTED_PYTHONS = ("3.12", "3.13", "3.14")

# What mypy checks.
TYPECHECKED = ("src", "tests", "tools", "examples")

# What a source distribution may hold, as paths below its top directory. Anything else in it is a
# file of the checkout that was packed by accident.
SDIST_ALLOWED = (
    "src/",
    "tests/",
    "docs/",
    "examples/",
    "tools/",
    "README.md",
    "LICENSE",
    "pyproject.toml",
    "PKG-INFO",
    ".gitignore",
)
# What must not be in a source distribution although its directory is allowed.
SDIST_FORBIDDEN = ("docs/drafts/",)
# What a wheel must hold besides its metadata directory.
WHEEL_PACKAGE = "izumi/"
WHEEL_REQUIRED = "izumi/distage/py.typed"


def run_command(cmd: list[str], description: str) -> bool:
    """Run a command and report whether it succeeded."""
    print(f"\n== {description}: {' '.join(cmd)}", flush=True)
    try:
        subprocess.run(cmd, check=True)
    except subprocess.CalledProcessError as e:
        print(f"FAILED: {description} (exit code {e.returncode})")
        return False
    except FileNotFoundError:
        print(f"FAILED: {description} (command not found: {cmd[0]})")
        return False
    print(f"passed: {description}")
    return True


def run_all(checks: list[tuple[list[str], str]]) -> int:
    results = [run_command(cmd, description) for cmd, description in checks]
    return 0 if all(results) else 1


def run_tests() -> int:
    """Run the test suite on the interpreter of the project environment."""
    return run_all([(["uv", "run", "pytest", "-q"], "tests")])


def run_matrix() -> int:
    """Run the test suite and pyright on every supported interpreter, each in an environment of
    its own.

    pyright checks for the interpreter of the environment it runs in: code behind a check of
    sys.version_info is analysed only for the versions that take that branch. Giving it another
    version than that of its environment does not work for a version that lacks a module of the
    standard library: pyright then reads the sources of the interpreter instead of stubs.
    """
    checks: list[tuple[list[str], str]] = []
    for version in SUPPORTED_PYTHONS:
        isolated = ["uv", "run", "--isolated", "--python", version]
        checks.append(([*isolated, "pytest", "-q"], f"tests on Python {version}"))
        checks.append(([*isolated, "pyright"], f"pyright on Python {version}"))
    return run_all(checks)


def run_lint() -> int:
    """Run the linter and the formatter check."""
    return run_all(
        [
            (["uv", "run", "ruff", "check", "."], "ruff check"),
            (["uv", "run", "ruff", "format", "--check", "."], "ruff format"),
        ]
    )


def run_typecheck() -> int:
    """Run mypy on the sources, the tests, the tools and the examples for the oldest and the
    newest supported Python, and pyright on the sources for the Python of this environment.

    What a checker infers depends on the Python it targets: from 3.13 on, for example, a frozen
    dataclass gets a __replace__ method that makes its type parameters invariant. mypy takes the
    version as an option; pyright is run on every supported interpreter by `matrix` and by the CI.
    """
    mypy = [
        (
            ["uv", "run", "mypy", "--python-version", version, *TYPECHECKED],
            f"mypy for Python {version}",
        )
        for version in (SUPPORTED_PYTHONS[0], SUPPORTED_PYTHONS[-1])
    ]
    return run_all([*mypy, (["uv", "run", "pyright"], "pyright")])


def unexpected_sdist_members(names: list[str]) -> list[str]:
    """Return the members of a source distribution that it should not hold."""
    unexpected: list[str] = []
    for name in names:
        _, _, path = name.partition("/")
        if not path:
            continue
        allowed = any(path == entry or path.startswith(entry) for entry in SDIST_ALLOWED)
        forbidden = any(path.startswith(entry) for entry in SDIST_FORBIDDEN)
        if forbidden or not allowed:
            unexpected.append(name)
    return unexpected


def unexpected_wheel_members(names: list[str]) -> list[str]:
    """Return the members of a wheel that are neither the package nor its metadata."""
    return [
        name for name in names if not name.startswith(WHEEL_PACKAGE) and ".dist-info/" not in name
    ]


def run_dist() -> int:
    """Build the distributions into a temporary directory and check what they hold."""
    with tempfile.TemporaryDirectory() as out:
        if not run_command(["uv", "build", "--out-dir", out], "build"):
            return 1
        sdists = list(Path(out).glob("*.tar.gz"))
        wheels = list(Path(out).glob("*.whl"))
        if len(sdists) != 1 or len(wheels) != 1:
            print(f"FAILED: expected one sdist and one wheel, found {sdists} and {wheels}")
            return 1
        with tarfile.open(sdists[0]) as archive:
            sdist_names = archive.getnames()
        with zipfile.ZipFile(wheels[0]) as archive:
            wheel_names = archive.namelist()
    problems = [f"the sdist holds {name}" for name in unexpected_sdist_members(sdist_names)]
    problems += [f"the wheel holds {name}" for name in unexpected_wheel_members(wheel_names)]
    if WHEEL_REQUIRED not in wheel_names:
        problems.append(f"the wheel lacks {WHEEL_REQUIRED}")
    for problem in problems:
        print(f"FAILED: {problem}")
    if problems:
        return 1
    print(
        f"passed: distributions ({len(sdist_names)} files in the sdist, {len(wheel_names)} in the wheel)"
    )
    return 0


def run_mutants() -> int:
    """Check that the tests notice every mutant of the fixed list; see tools/mutate/README.md."""
    return run_all([(["uv", "run", "python", "-m", "tools.mutate"], "mutants")])


def check_all() -> int:
    """Run every check."""
    checks: list[tuple[str, Callable[[], int]]] = [
        ("tests", run_tests),
        ("lint", run_lint),
        ("typecheck", run_typecheck),
    ]
    results = {name: check() == 0 for name, check in checks}
    print("\n== summary")
    for name, passed in results.items():
        print(f"{name:<12} {'passed' if passed else 'FAILED'}")
    return 0 if all(results.values()) else 1


COMMANDS: dict[str, Callable[[], int]] = {
    "test": run_tests,
    "matrix": run_matrix,
    "lint": run_lint,
    "typecheck": run_typecheck,
    "dist": run_dist,
    "mutants": run_mutants,
    "check": check_all,
}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        print(f"usage: python scripts.py <{'|'.join(COMMANDS)}>")
        sys.exit(2)
    sys.exit(COMMANDS[sys.argv[1]]())
