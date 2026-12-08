"""
What a launch does when something fails: every row of the table of failures, with plain roles and
with asynchronous ones, and the order of the stops and the releases.
"""

import pytest

from izumi.distage import (
    DIKey,
    Functoid,
    Lifecycle,
    ModuleDef,
    PlanningError,
    ProvisioningError,
    ReleaseError,
)
from izumi.distage.roles import (
    RoleAppError,
    RoleAppFailures,
    RoleAppMain,
    RoleKind,
    RoleService,
    RoleTag,
)
from tests.roles.support import (
    Flavour,
    Journal,
    NothingToStop,
    Unprintable,
    UnprintableRoleError,
    depending,
    descriptor,
    fail,
    launch,
    must_launch,
    refused,
    s,
)


def leaky(module: ModuleDef, journal: Journal, name: str, *deps: DIKey[object]) -> None:
    """Bind the named string to a resource whose release records itself and fails."""

    def release(value: str) -> None:
        journal.add(f"close {value}")
        raise OSError(f"cannot close {value}")

    module.make(str).named(name).using().from_resource(
        depending(Lifecycle.make(lambda: name, release), *deps)
    )


def test_a_constructor_that_fails_ends_the_launch_and_releases(flavour: Flavour) -> None:
    journal = Journal()
    boom = ValueError("boom")

    def broken() -> int:
        raise boom

    module = ModuleDef()
    flavour.resource(module, journal, "r")
    module.make(int).using().functoid(Functoid.of(broken).add_dependency(s("r")))
    flavour.task(module, journal, "needs-int", DIKey.of(int))

    result = refused(RoleAppMain(module), [":needs-int"], "cannot make int", "ValueError: boom")

    # the error of provisioning, unchanged: with the key and the binding
    error = result.raised(ProvisioningError)
    assert error.key == DIKey.of(int) and error.binding is not None
    assert error.__cause__ is boom
    assert journal.events == ["open r", "close r"]
    assert "Going to run tasks" not in result.stderr
    assert "Application finished" not in result.stderr


def test_a_plan_that_cannot_be_made_ends_the_launch_before_anything_is_constructed(
    flavour: Flavour,
) -> None:
    journal = Journal()
    module = ModuleDef()
    flavour.resource(module, journal, "r")
    flavour.task(module, journal, "needs-nothing-bound", s("r"), DIKey.of(bool))

    result = refused(RoleAppMain(module), [":needs-nothing-bound"], "missing binding: bool")

    assert isinstance(result.error, PlanningError)
    assert journal.events == []


def test_a_task_that_fails_runs_no_further_task_and_starts_no_service(flavour: Flavour) -> None:
    journal = Journal()
    boom = ValueError("boom")
    module = ModuleDef()
    flavour.resource(module, journal, "r")
    flavour.task(module, journal, "t1", s("r"))
    flavour.task(module, journal, "bad", work=lambda _: fail(boom)())
    flavour.task(module, journal, "t3")
    flavour.service(module, journal, "s")

    result = launch(RoleAppMain(module), ":t1", ":bad", ":t3", ":s")

    error = result.raised(RoleAppError)
    assert type(error) is RoleAppError
    assert str(error) == "the task :bad failed: ValueError: boom"
    assert error.__cause__ is boom
    assert journal.events == ["open r", "task t1()", "task bad()", "close r"]
    assert "Task finished task=t1" in result.stderr
    assert "Task finished task=bad" not in result.stderr
    assert result.stderr.endswith("Application finished\n")


def test_a_service_that_fails_to_start_stops_those_that_run_in_reverse(flavour: Flavour) -> None:
    journal = Journal()
    boom = ValueError("boom")
    module = ModuleDef()
    flavour.resource(module, journal, "r")
    flavour.service(module, journal, "s1", s("r"))
    flavour.service(module, journal, "s2")
    flavour.service(module, journal, "bad", on_start=fail(boom))
    flavour.service(module, journal, "s4")

    # the launch does not wait either: the failure ends it
    result = launch(RoleAppMain(module), ":s1", ":s2", ":bad", ":s4", wait=True)

    error = result.raised(RoleAppError)
    assert str(error) == "the service :bad failed to start: ValueError: boom"
    assert error.__cause__ is boom
    assert journal.events == [
        "open r",
        "start s1()",
        "start s2()",
        "start bad()",
        "stop s2",
        "stop s1",
        "close r",
    ]
    assert "Waiting for termination" not in result.stderr


def test_a_service_that_fails_to_stop_does_not_keep_the_others_from_stopping(
    flavour: Flavour,
) -> None:
    journal = Journal()
    boom, oops = ValueError("boom"), KeyError("oops")
    module = ModuleDef()
    flavour.resource(module, journal, "r")
    flavour.service(module, journal, "s1", on_stop=fail(boom))
    flavour.service(module, journal, "s2", s("r"))
    flavour.service(module, journal, "s3", on_stop=fail(oops))

    result = launch(RoleAppMain(module), ":s1", ":s2", ":s3")

    # every failure is reported, in the order in which the services were stopped
    failures = result.raised(RoleAppFailures)
    assert isinstance(failures, RoleAppError)
    assert [str(failure) for failure in failures.exceptions] == [
        "the service :s3 failed to stop: KeyError: 'oops'",
        "the service :s1 failed to stop: ValueError: boom",
    ]
    assert [failure.__cause__ for failure in failures.exceptions] == [oops, boom]
    assert failures.message == (
        "the service :s3 failed to stop: KeyError: 'oops'\n"
        "the service :s1 failed to stop: ValueError: boom"
    )
    assert journal.events == [
        "open r",
        "start s1()",
        "start s2()",
        "start s3()",
        "stop s3",
        "stop s2",
        "stop s1",
        "close r",
    ]
    # the log tells which services stopped and which did not
    for line in [
        "ERROR izumi.distage.roles: Role failed to stop role=s3 error=\"KeyError: 'oops'\"\n",
        "INFO izumi.distage.roles: Role stopped role=s2\n",
        'ERROR izumi.distage.roles: Role failed to stop role=s1 error="ValueError: boom"\n',
    ]:
        assert line in result.stderr
    assert "Role stopped role=s1" not in result.stderr
    assert "Role stopped role=s3" not in result.stderr


def test_one_failure_of_a_stop_is_raised_as_it_is(flavour: Flavour) -> None:
    journal = Journal()
    module = ModuleDef()
    flavour.service(module, journal, "s1", on_stop=fail(ValueError("boom")))

    error = launch(RoleAppMain(module), ":s1").raised(RoleAppError)

    assert type(error) is RoleAppError
    assert str(error) == "the service :s1 failed to stop: ValueError: boom"


def test_a_failed_start_and_a_failed_stop_are_raised_together(flavour: Flavour) -> None:
    journal = Journal()
    module = ModuleDef()
    flavour.service(module, journal, "s1", on_stop=fail(ValueError("stuck")))
    flavour.service(module, journal, "s2", on_start=fail(ValueError("boom")))

    failures = launch(RoleAppMain(module), ":s1", ":s2").raised(RoleAppFailures)

    assert [str(failure) for failure in failures.exceptions] == [
        "the service :s2 failed to start: ValueError: boom",
        "the service :s1 failed to stop: ValueError: stuck",
    ]
    assert journal.events == ["start s1()", "start s2()", "stop s1"]


def test_a_service_that_has_nothing_to_stop_returns_no_function(flavour: Flavour) -> None:
    journal = Journal()
    module = ModuleDef()
    flavour.service(module, journal, "s")
    tag = RoleTag(descriptor("n"), RoleKind.SERVICE)
    module.make(RoleService).named("n").annotated(tag).using().value(NothingToStop(journal, "n"))

    result = must_launch(RoleAppMain(module), ":s", ":n")

    assert journal.events == ["start s()", "start n", "stop s"]
    assert "Role stopped role=n" not in result.stderr


def test_a_release_that_fails_does_not_keep_the_others_from_running(flavour: Flavour) -> None:
    journal = Journal()
    module = ModuleDef()
    flavour.resource(module, journal, "first")
    leaky(module, journal, "leaky", s("first"))
    flavour.resource(module, journal, "last", s("leaky"))
    flavour.task(module, journal, "ok", s("last"))
    flavour.task(module, journal, "bad", work=lambda _: fail(ValueError("boom"))())
    flavour.service(module, journal, "s", on_stop=fail(ValueError("stuck")))
    app = RoleAppMain(module)

    # alone, the error of the release is what the launch fails with
    result = launch(app, ":ok")
    alone = result.raised(ReleaseError)
    assert "release of str@leaky: OSError: cannot close leaky" in str(alone)
    assert journal.events == [
        "open first",
        "open last",
        "task ok()",
        "close last",
        "close leaky",
        "close first",
    ]
    assert result.stderr.endswith("Application finished\n")

    # together with what else went wrong
    journal.reset()
    failures = launch(app, ":ok", ":bad").raised(RoleAppFailures)
    task, release = failures.exceptions
    assert str(task) == "the task :bad failed: ValueError: boom"
    assert isinstance(release, ReleaseError)
    assert failures.message.startswith(
        "the task :bad failed: ValueError: boom\nrelease of str@leaky: OSError: cannot close leaky"
    )
    assert journal.events[-3:] == ["close last", "close leaky", "close first"]

    journal.reset()
    failures = launch(app, ":ok", ":s").raised(RoleAppFailures)
    stop, release = failures.exceptions
    assert str(stop) == "the service :s failed to stop: ValueError: stuck"
    assert isinstance(release, ReleaseError)


@pytest.mark.parametrize(
    "unprintable", [Unprintable(), UnprintableRoleError()], ids=["foreign", "own"]
)
def test_an_exception_without_a_text_does_not_keep_the_other_services_from_stopping(
    flavour: Flavour, unprintable: Exception
) -> None:
    journal = Journal()
    module = ModuleDef()
    flavour.resource(module, journal, "r")
    flavour.service(module, journal, "earlier", s("r"))
    flavour.service(module, journal, "later", on_stop=fail(unprintable))

    result = launch(RoleAppMain(module), ":earlier", ":later")

    # the failure is reported by the type of what was raised
    error = result.raised(RoleAppError)
    assert type(error) is RoleAppError and error.__cause__ is unprintable
    assert str(error) == f"the service :later failed to stop: {type(unprintable).__name__}"
    assert journal.events == [
        "open r",
        "start earlier()",
        "start later()",
        "stop later",
        "stop earlier",
        "close r",
    ]
    assert f"Role failed to stop role=later error={type(unprintable).__name__}\n" in result.stderr


@pytest.mark.parametrize(
    "unprintable", [Unprintable(), UnprintableRoleError()], ids=["foreign", "own"]
)
def test_an_exception_without_a_text_is_reported_wherever_a_role_raises_it(
    flavour: Flavour, unprintable: Exception
) -> None:
    name = type(unprintable).__name__
    journal = Journal()
    module = ModuleDef()
    flavour.resource(module, journal, "r")
    flavour.task(module, journal, "t", s("r"), work=lambda _: fail(unprintable)())
    flavour.service(module, journal, "s", s("r"))
    flavour.service(module, journal, "bad", on_start=fail(unprintable))

    task = launch(RoleAppMain(module), ":t").raised(RoleAppError)
    assert str(task) == f"the task :t failed: {name}"
    start = launch(RoleAppMain(module), ":s", ":bad").raised(RoleAppError)
    assert str(start) == f"the service :bad failed to start: {name}"
    assert journal.events == [
        *("open r", "task t()", "close r"),
        *("open r", "start s()", "start bad()", "stop s", "close r"),
    ]
