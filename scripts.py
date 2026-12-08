#!/usr/bin/env python3
"""
Development scripts of chibi-izumi.

Run: uv run python scripts.py <command>
"""

import subprocess
import sys
from collections.abc import Callable

# The interpreters that the package supports; `matrix` runs the tests on each of them.
SUPPORTED_PYTHONS = ("3.12", "3.13", "3.14")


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
    """Run the test suite on every supported interpreter, each in an environment of its own."""
    return run_all(
        [
            (
                ["uv", "run", "--isolated", "--python", version, "pytest", "-q"],
                f"tests on Python {version}",
            )
            for version in SUPPORTED_PYTHONS
        ]
    )


def run_lint() -> int:
    """Run the linter and the formatter check."""
    return run_all(
        [
            (["uv", "run", "ruff", "check", "."], "ruff check"),
            (["uv", "run", "ruff", "format", "--check", "."], "ruff format"),
        ]
    )


def run_typecheck() -> int:
    """Run mypy on the sources and the tests for the oldest and the newest supported Python, and
    pyright on the sources.

    What a checker infers depends on the Python it targets: from 3.13 on, for example, a frozen
    dataclass gets a __replace__ method that makes its type parameters invariant.
    """
    oldest, newest = SUPPORTED_PYTHONS[0], SUPPORTED_PYTHONS[-1]
    return run_all(
        [
            (
                ["uv", "run", "mypy", "--python-version", oldest, "src", "tests"],
                f"mypy for Python {oldest}",
            ),
            (
                ["uv", "run", "mypy", "--python-version", newest, "src", "tests"],
                f"mypy for Python {newest}",
            ),
            (["uv", "run", "pyright"], "pyright"),
        ]
    )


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
    "check": check_all,
}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        print(f"usage: python scripts.py <{'|'.join(COMMANDS)}>")
        sys.exit(2)
    sys.exit(COMMANDS[sys.argv[1]]())
