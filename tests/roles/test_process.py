"""
The example application as a real process, ``python -m tests.roles.app``: what it prints, how
signals end it, and its exit status.
"""

import signal
import subprocess
import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

from tests.roles.support import PATIENCE

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="the event loop of this platform has no add_signal_handler"
)

# The directory from which the tests are importable as the package `tests`.
ROOT = Path(__file__).resolve().parents[2]
STOP_SIGNALS = [signal.SIGINT, signal.SIGTERM]
FAILURE = 1


class Program:
    """A running launch of the example application."""

    def __init__(self, process: subprocess.Popen[str]) -> None:
        self.process = process
        self.printed: list[str] = []

    def expect(self, line: str) -> None:
        """Read the standard output up to and including the given line."""
        assert self.process.stdout is not None
        while True:
            read = self.process.stdout.readline()
            assert read != "", f"the program ended before it printed {line!r}: {self.printed}"
            self.printed.append(read.rstrip("\n"))
            if self.printed[-1] == line:
                return

    def end(self) -> tuple[int, list[str], str]:
        """Wait for the end; return the exit status, all it printed, and its standard error."""
        out, err = self.process.communicate(timeout=PATIENCE)
        self.printed.extend(out.splitlines())
        return self.process.returncode, self.printed, err


@contextmanager
def shop(*args: str) -> Iterator[Program]:
    """Run the example application with the given command line, and never longer than a test waits."""
    process = subprocess.Popen(
        [sys.executable, "-m", "tests.roles.app", *args],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    watchdog = threading.Timer(PATIENCE, process.kill)
    watchdog.start()
    try:
        yield Program(process)
    finally:
        watchdog.cancel()
        process.kill()
        process.communicate()


@pytest.mark.parametrize("number", STOP_SIGNALS, ids=lambda number: number.name)
def test_a_signal_stops_the_services_releases_and_exits_with_status_0(
    number: signal.Signals,
) -> None:
    with shop("-u", "repo:prod", ":migrate", "42", ":api", "--listen=:8080") as program:
        program.expect("serve postgres on :8080")
        program.process.send_signal(number)
        status, printed, log = program.end()

    assert status == 0, log
    assert printed == [
        "connect to postgres",
        "migrate postgres to version 42",
        "serve postgres on :8080",
        "stop serving",
        "disconnect from postgres",
    ]
    assert f"WARNING izumi.distage.roles: Termination requested signal={number.name}\n" in log
    assert log.endswith("INFO izumi.distage.roles: Application finished\n")
    assert "Traceback" not in log


@pytest.mark.parametrize("number", STOP_SIGNALS, ids=lambda number: number.name)
def test_a_signal_before_the_tasks_are_done_exits_with_status_1(number: signal.Signals) -> None:
    with shop("-u", "repo:prod", ":slow-task", ":migrate", "42", ":api") as program:
        program.expect("the slow task runs")
        program.process.send_signal(number)
        status, printed, log = program.end()

    assert status == FAILURE, log
    # the task that ran was not interrupted, the next one did not start, the database is released
    assert printed == [
        "connect to postgres",
        "the slow task runs",
        "the slow task is done",
        "disconnect from postgres",
    ]
    assert log.endswith(f"interrupted before the task :migrate: received {number.name}\n")
    assert "Traceback" not in log


@pytest.mark.parametrize("number", STOP_SIGNALS, ids=lambda number: number.name)
def test_a_signal_while_the_services_start_exits_with_status_0(number: signal.Signals) -> None:
    with shop("-u", "repo:prod", ":api", ":slow-service", ":worker") as program:
        program.expect("the slow service starts")
        program.process.send_signal(number)
        status, printed, log = program.end()

    assert status == 0, log
    # no further service starts; those that run are stopped in reverse
    assert printed == [
        "connect to postgres",
        "serve postgres on the default address",
        "the slow service starts",
        "the slow service runs",
        "the slow service stops",
        "stop serving",
        "disconnect from postgres",
    ]


@pytest.mark.parametrize("number", STOP_SIGNALS, ids=lambda number: number.name)
def test_a_second_signal_has_its_default_effect(number: signal.Signals) -> None:
    with shop(":stubborn") as program:
        program.expect("stubborn runs")
        program.process.send_signal(number)
        program.expect("stubborn does not stop")
        program.process.send_signal(number)
        status, _, log = program.end()

    if number is signal.SIGTERM:
        # the process is ended by the signal
        assert status == -signal.SIGTERM, log
    else:
        # Python turns the interrupt into KeyboardInterrupt, which ends the program
        assert status not in (0, FAILURE), log
        assert "KeyboardInterrupt" in log


def test_a_launch_without_services_exits_with_status_0() -> None:
    with shop(":migrate", "7", ":help") as program:
        status, printed, log = program.end()

    assert status == 0, log
    assert printed[0] == "migrate memory to version 7"
    assert printed[1] == "shop"
    assert ":migrate <args>" in printed


def test_a_task_that_fails_exits_with_status_1() -> None:
    with shop("-ll", "error", ":broken") as program:
        status, printed, log = program.end()

    assert status == FAILURE
    assert printed == []
    assert log == "the task :broken failed: RuntimeError: out of stock\n"


def test_an_unknown_role_exits_with_status_1() -> None:
    with shop(":migrate", ":nope") as program:
        status, printed, log = program.end()

    assert status == FAILURE
    assert printed == []
    assert log.startswith(
        "unknown roles: nope\n\nAvailable roles:\n[ ] all-roles, service AllRoles"
    )
