"""The examples of the documentation of roles, run. Ported from the examples of the Go launcher."""

import enum
import io

from izumi.distage import Axis, Functoid, cli
from izumi.distage.roles import (
    RoleAppMain,
    RoleDescriptor,
    RoleKind,
    RoleModuleDef,
    RoleTag,
    RoleTask,
)
from tests.roles.app.shop import SHOP
from tests.roles.support import must_launch


def test_one_launch_runs_the_roles_that_its_command_line_names() -> None:
    # In a program this is `SHOP.main()`, and the command line is
    #     shop -u repo:prod :migrate 42 :api --listen=:8080
    out = io.StringIO()

    SHOP.run(
        ["-u", "repo:prod", ":migrate", "42", ":api", "--listen=:8080"],
        stdout=out,
        stderr=io.StringIO(),  # leave the log of the launcher out
        exit_immediately=True,  # do not wait for a signal
    )

    assert out.getvalue().splitlines() == [
        "connect to postgres",
        "migrate postgres to version 42",
        "serve postgres on :8080",
        "stop serving",
        "disconnect from postgres",
    ]


def test_the_default_activation_applies_where_the_command_line_is_silent() -> None:
    result = must_launch(SHOP, ":api", ":migrate", "7")

    assert result.stdout.splitlines() == [
        "migrate memory to version 7",
        "serve memory on the default address",
        "stop serving",
    ]


def test_the_example_is_wired() -> None:
    SHOP.check().raise_if_failed()


class Mail(Axis):
    Real = enum.auto()
    Nothing = enum.auto()


class Report(RoleTask):
    """A task that needs a mail server, which only one choice of an axis binds."""

    descriptor = RoleDescriptor("report")

    def __init__(self, smtp: str) -> None:
        self.smtp = smtp

    def start(self, args: cli.EntrypointArgs) -> None:
        pass


def test_check_finds_a_role_that_cannot_be_assembled_under_some_activation() -> None:
    module = RoleModuleDef()
    module.make(Report).annotated(RoleTag.of(Report)).using().functoid(
        Functoid.of(Report).annotate_arg("smtp", "smtp")
    )
    module.make(str).named("smtp").tagged(Mail.Real).using().value("smtp.internal:25")
    app = RoleAppMain(module)

    report = app.check()

    assert not report.ok
    summary = [f"{f.issue.kind} {f.issue.key} under {f.under}" for f in report.failures]
    assert summary == ["missing binding str@smtp under mail:nothing"]
    assert RoleTag.of(Report).kind is RoleKind.TASK
    # the application is not meant to run without mail
    assert app.check(exclude_activations="mail:nothing").ok


def test_a_component_ends_the_application_through_the_shutdown_initiator() -> None:
    # the launcher waits until the worker says it is done
    result = must_launch(SHOP, ":worker", wait=True)

    assert result.stdout.splitlines() == ["work", "stop"]
