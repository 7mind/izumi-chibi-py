"""How the failures of one launch are collected and raised."""

import pytest

from izumi.distage import DistageError, ReleaseError
from izumi.distage.roles import RoleAppError, RoleAppFailures
from izumi.distage.roles.errors import Failures, failure_text, joined
from tests.roles.support import Halt


def test_nothing_recorded_raises_nothing() -> None:
    failures = Failures.none()

    assert not failures
    failures.raise_if_any()


def test_one_failure_is_raised_as_it_is() -> None:
    boom = ValueError("boom")
    failures = Failures.none()
    failures.add(boom)

    assert failures
    with pytest.raises(ValueError) as raised:
        failures.raise_if_any()
    assert raised.value is boom


def test_several_failures_are_raised_together_in_their_order() -> None:
    first, second = RoleAppError("the task :t failed: KeyError: 'x'"), ValueError("boom")
    release = ReleaseError("release of str@r: OSError: full", [OSError("full")])
    failures = Failures.none()
    for failure in (first, second, release):
        failures.add(failure)

    with pytest.raises(RoleAppFailures) as raised:
        failures.raise_if_any()

    assert raised.value.exceptions == (first, second, release)
    # an error of the library is a sentence already; a foreign one is named by its type
    assert raised.value.message == (
        "the task :t failed: KeyError: 'x'\n"
        "ValueError: boom\n"
        "release of str@r: OSError: full (1 sub-exception)"
    )
    assert isinstance(raised.value, RoleAppError) and isinstance(raised.value, DistageError)
    # what is taken out of the group is a plain group
    matched, rest = raised.value.split(ValueError)
    assert type(matched) is ExceptionGroup and type(rest) is ExceptionGroup


def test_an_interruption_continues_with_what_failed_besides_as_notes() -> None:
    halt = Halt("stop")
    failures = Failures.none()
    failures.add(ValueError("before"))
    failures.add(halt)
    failures.add(KeyboardInterrupt())
    failures.add(RoleAppError("the service :s failed to stop: OSError: stuck"))

    assert failures
    with pytest.raises(Halt) as raised:
        failures.raise_if_any()

    assert raised.value is halt
    assert halt.__notes__ == [
        "interrupted again: KeyboardInterrupt",
        "failed as well: ValueError: before",
        "failed as well: the service :s failed to stop: OSError: stuck",
    ]


def test_an_interruption_alone_is_something() -> None:
    failures = Failures.none()
    failures.add(Halt())

    assert failures
    with pytest.raises(Halt):
        failures.raise_if_any()


def test_an_error_of_a_role_names_what_failed_and_keeps_the_cause() -> None:
    boom = KeyError("missing")

    error = RoleAppError.caused("the task :t failed", boom)

    assert str(error) == "the task :t failed: KeyError: 'missing'"
    assert error.__cause__ is boom
    nested = RoleAppError.caused("the task :all-tasks failed", error)
    assert str(nested) == "the task :all-tasks failed: the task :t failed: KeyError: 'missing'"
    assert failure_text(ValueError()) == "ValueError"


def test_joining_needs_a_failure() -> None:
    with pytest.raises(AssertionError):
        joined([])
