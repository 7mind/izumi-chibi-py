"""
The shop of `examples/shop` as a role application: its wiring, its roles launched in the process
of the tests, and the program `python -m examples.shop` stopped by a signal.
"""

from __future__ import annotations

import http.client
import io
import signal
import subprocess
import sys
import threading
import urllib.parse
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import pytest

from examples.shop.launcher import LAUNCHER
from izumi.distage import ProvisioningError
from izumi.distage.roles import RoleAppError
from tests.docs.shop_support import payment_service
from tests.docs.support import ROOT

# How long a test waits for the program, in seconds.
PATIENCE = 30.0
AT_NOON = "at 2026-12-06T12:00:00+00:00"


@dataclass(frozen=True, slots=True)
class Launched:
    """What a launch printed, what it logged, and what it raised, if anything."""

    out: str
    log: str
    error: Exception | None

    def failure(self) -> str:
        assert self.error is not None, f"the launch succeeded:\n{self.out}\n{self.log}"
        return str(self.error)


def launch(*args: str) -> Launched:
    """Launch the shop with a command line, in this process, without waiting for a signal."""
    out, log = io.StringIO(), io.StringIO()
    error: Exception | None = None
    try:
        LAUNCHER.run(args, stdout=out, stderr=log, exit_immediately=True)
    except Exception as failure:
        error = failure
    return Launched(out.getvalue(), log.getvalue(), error)


def launched(*args: str) -> Launched:
    """Launch the shop and expect the launch to succeed."""
    result = launch(*args)
    assert result.error is None, f"{result.error!r}\n{result.log}"
    return result


def test_every_role_can_be_assembled_under_every_activation() -> None:
    """Nothing is constructed to find that out."""
    report = LAUNCHER.check()
    report.raise_if_failed()
    assert report.examined > 0


def test_seed_places_the_orders_of_its_arguments() -> None:
    result = launched(":seed", "alice:100", "bob:200")
    assert result.out == (
        f"order seed-1 for alice: 100 paid (recorded-1) {AT_NOON}\n"
        f"order seed-2 for bob: 200 paid (recorded-2) {AT_NOON}\n"
    )
    # the components log through the handler of the launch, each under its own name
    assert "INFO examples.shop.shop.audited: charged alice 100: recorded-1\n" in result.log
    assert "INFO izumi.distage.roles: Task finished task=seed\n" in result.log
    # the task needs the order service and nothing of the API or of the file repository
    assert "data directory" not in result.log

    # an option of the role, and an order that is none
    assert launched(":seed", "--prefix=demo", "--", "carol:5").out == (
        f"order demo-1 for carol: 5 paid (recorded-1) {AT_NOON}\n"
    )
    refused = launch(":seed", "carol")
    assert isinstance(refused.error, RoleAppError)
    assert refused.failure() == (
        "the task :seed failed: ValueError: carol is not an order: customer:amount expected"
    )


def test_health_runs_the_checks_of_the_assembly_that_the_command_line_selects() -> None:
    assert launched(":health").out == "repository: ok\n"

    # production storage: the application makes a data directory, checks it and removes it
    result = launched("-u", "repo:prod", ":health")
    assert result.out == "data directory: ok\nrepository: ok\n"
    created = result.log.index("data directory created")
    assert result.log.index("data directory removed") > created

    # the real world: the payment service is an option of the application
    with payment_service() as payments:
        result = launched("-u", "world:real", f"--payments-url={payments.url}", ":health")
        assert result.out == "payments: ok\nrepository: ok\n"

        payments.healthy = False
        result = launch("-u", "world:real", "-p", payments.url, ":health")
        assert result.out == (
            "payments: the payment service answered 500: out of order\nrepository: ok\n"
        )
        assert result.failure() == (
            "the task :health failed: RuntimeError: the application is not healthy"
        )


def test_a_data_directory_of_the_surroundings_is_named_on_the_command_line(tmp_path: Path) -> None:
    provided = ("-u", "repo:prod", "-u", "scene:provided", f"--data-dir={tmp_path}")
    result = launched(*provided, ":seed", "dan:7", ":health")
    assert result.out == (
        f"order seed-1 for dan: 7 paid (recorded-1) {AT_NOON}\ndata directory: ok\nrepository: ok\n"
    )
    assert "data directory created" not in result.log

    # the order outlives the application
    again = launch(*provided, ":seed", "dan:7")
    assert again.out == ""
    assert again.failure() == "the task :seed failed: OrderExistsError: order seed-1 exists already"

    # without the option the assembly cannot be constructed, and says which option it lacks
    lacking = launch("-u", "repo:prod", "-u", "scene:provided", ":health")
    assert isinstance(lacking.error, ProvisioningError)
    assert "LookupError: this assembly needs the option --data-dir" in lacking.failure()


@pytest.mark.parametrize(
    ("args", "message"),
    [
        ((), "no roles selected to launch"),
        ((":shop",), "unknown roles: shop"),
        (("-u", "repo:staging", ":health"), 'unknown choice "staging" of the axis'),
        (("--verbose", ":health"), "the arguments before the first role"),
        ((":health", "now"), "the arguments of the role :health"),
        ((":api", "--port=1"), "the arguments of the role :api"),
        ((":seed", "--force", "--", "a:1"), "the arguments of the role :seed"),
    ],
)
def test_a_mistake_on_the_command_line_is_refused_before_anything_is_constructed(
    args: tuple[str, ...], message: str
) -> None:
    result = launch(*args)
    assert isinstance(result.error, RoleAppError)
    assert message in result.failure()
    assert result.out == ""
    assert result.log == ""


def test_help_lists_the_options_of_the_application_and_the_roles_with_theirs() -> None:
    out = launched(":help").out
    for part in (
        "shop example\n",
        "-d <dir>, --data-dir=<dir>\n        the data directory, with -u scene:provided",
        "  - repo: prod, dummy\n  - scene: managed, provided\n  - world: real, mock\n",
        ":api [options]\n\n  serve orders over HTTP until the application is stopped\n",
        "-l <host:port>, --listen=<host:port>",
        ":seed [options] <args>\n\n  place the orders given as customer:amount\n",
        ":health\n\n  run the health checks of this assembly once and fail if one fails\n",
        ":all-tasks <args>",
        ":all-roles <args>",
        ":help\n\n  show commandline help\n",
    ):
        assert part in out, f"the help lacks {part!r}:\n{out}"


def test_all_tasks_runs_every_task_with_its_own_arguments() -> None:
    """`:seed` accepts free arguments; `:health` takes none and ignores them."""
    assert launched(":all-tasks", "erin:9").out == (
        f"order seed-1 for erin: 9 paid (recorded-1) {AT_NOON}\nrepository: ok\n"
    )


def test_the_api_serves_orders_from_what_a_task_of_the_same_launch_left() -> None:
    """One plan for the launch: the task and the service share the repository."""
    result = launched(":seed", "alice:100", ":api", "--listen=127.0.0.1:0")
    lines = result.out.splitlines()
    assert lines[0] == f"order seed-1 for alice: 100 paid (recorded-1) {AT_NOON}"
    assert lines[1].startswith("listening on http://127.0.0.1:")
    assert (
        "INFO examples.shop.launcher.Api: the API stopped after 0 requests to place an order\n"
        in result.log
    )


# ---- the program ----


@contextmanager
def program(*args: str) -> Iterator[subprocess.Popen[str]]:
    """Run `python -m examples.shop` with a command line, never longer than a test waits."""
    process = subprocess.Popen(
        [sys.executable, "-m", "examples.shop", *args],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    watchdog = threading.Timer(PATIENCE, process.kill)
    watchdog.start()
    try:
        yield process
    finally:
        watchdog.cancel()
        process.kill()
        process.communicate()


def request(address: str, method: str, path: str, **form: str) -> tuple[int, str]:
    """Send a request to the API and return the status and the text of the answer."""
    where = urllib.parse.urlsplit(address)
    assert where.hostname is not None
    connection = http.client.HTTPConnection(where.hostname, where.port, timeout=PATIENCE)
    try:
        body = urllib.parse.urlencode(form) if form else None
        connection.request(method, path, body)
        response = connection.getresponse()
        return response.status, response.read().decode("utf-8")
    finally:
        connection.close()


@pytest.mark.skipif(
    sys.platform == "win32", reason="the event loop of this platform has no add_signal_handler"
)
@pytest.mark.parametrize("number", [signal.SIGINT, signal.SIGTERM], ids=lambda number: number.name)
def test_the_program_seeds_serves_and_is_stopped_by_a_signal(number: signal.Signals) -> None:
    """
    The program as a user runs it: one process seeds an order and then serves; a signal stops
    the service and releases what the application acquired, and the process ends with status 0.
    """
    command = ("-u", "repo:prod", ":seed", "alice:100", ":api", "--listen=127.0.0.1:0")
    with program(*command) as process:
        assert process.stdout is not None
        seeded = process.stdout.readline()
        listening = process.stdout.readline()
        assert seeded.startswith("order seed-1 for alice: 100 paid (recorded-1) at ")
        assert listening.startswith("listening on http://127.0.0.1:"), listening
        address = listening.removeprefix("listening on ").strip()

        placed = request(address, "POST", "/orders", id="o-1", customer="bob", amount="5")
        assert placed == (200, f"order o-1 for bob: 5 paid (recorded-2) {AT_NOON}\n")
        # the order that the task placed is in the repository that the service uses
        again = request(address, "POST", "/orders", id="seed-1", customer="bob", amount="5")
        assert again == (409, "order seed-1 exists already\n")
        assert request(address, "POST", "/orders", id="o-2") == (
            400,
            "an order needs id, customer and amount\n",
        )
        assert request(address, "GET", "/health") == (200, "data directory: ok\nrepository: ok\n")

        process.send_signal(number)
        out, log = process.communicate(timeout=PATIENCE)

    assert process.returncode == 0, log
    assert out == ""
    assert f"WARNING izumi.distage.roles: Termination requested signal={number.name}\n" in log
    assert (
        "INFO examples.shop.launcher.Api: the API stopped after 2 requests to place an order\n"
        in log
    )
    stopped = log.index("the API stopped")
    assert log.index("data directory removed") > stopped
    assert log.endswith("INFO izumi.distage.roles: Application finished\n")
    assert "Traceback" not in log
