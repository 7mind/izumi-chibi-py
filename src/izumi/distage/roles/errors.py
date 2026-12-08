"""The errors of a launch, and the collection of what goes wrong while a launch goes on."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from izumi.distage.errors import DistageError
from izumi.distage.locator import annotate, error_text


class RoleAppError(DistageError):
    """
    A launch that cannot go on: a command line that is refused, or a role that failed. The
    exception of a role is the ``__cause__``.
    """

    @staticmethod
    def caused(what: str, cause: Exception) -> RoleAppError:
        """Return the error ``what: cause`` with `cause` as its ``__cause__``."""
        error = RoleAppError(f"{what}: {failure_text(cause)}")
        error.__cause__ = cause
        return error


class RoleAppFailures(ExceptionGroup[Exception], RoleAppError):
    """
    Several failures of one launch, raised together: ``RoleAppFailures(message, failures)``. The
    message is the texts of the failures, one per line.

    The parts that `split`, `subgroup` and ``except*`` take out of it are plain exception groups.
    """


def failure_text(error: Exception) -> str:
    """
    Render a failure for the message of another one: the text of an error of this library, which
    is a sentence already, and otherwise the type of the exception with its text. This cannot
    fail: an exception whose text cannot be built is rendered by its type alone, so that
    reporting a failure never stops what stops the services.
    """
    if not isinstance(error, DistageError):
        return error_text(error)
    try:
        return str(error)
    except Exception:
        return type(error).__name__


@dataclass(slots=True, eq=False)
class Failures:
    """
    What went wrong so far, for work that goes on all the same: stopping the services that run
    and releasing what was acquired.

    `errors` are the failures, in order. `interruption` is the interrupt or the cancellation that
    arrived, if any: it is not a failure of the application and continues as what it is.
    """

    errors: list[Exception]
    interruption: BaseException | None

    @staticmethod
    def none() -> Failures:
        """Nothing went wrong yet."""
        return Failures([], None)

    def add(self, failure: BaseException) -> None:
        """
        Record a failure. An exception that is not an `Exception` is the interruption; a second
        one becomes a note of the first.
        """
        if isinstance(failure, Exception):
            self.errors.append(failure)
        elif self.interruption is None:
            self.interruption = failure
        else:
            annotate(self.interruption, f"interrupted again: {error_text(failure)}")

    def add_cause(self, cause: Exception) -> None:
        """
        Record the cause that the application gave for its end. It comes before the failures
        that the end brought with it.
        """
        self.errors.insert(0, cause)

    def __bool__(self) -> bool:
        return bool(self.errors) or self.interruption is not None

    def raise_if_any(self) -> None:
        """
        Raise what was recorded, or return when there is nothing. An interruption continues, with
        a note for every failure; one failure is raised as it is; several are raised together as
        `RoleAppFailures`.
        """
        if self.interruption is not None:
            for error in self.errors:
                annotate(self.interruption, f"failed as well: {failure_text(error)}")
            raise self.interruption
        if self.errors:
            raise joined(self.errors)


def joined(failures: Sequence[Exception]) -> Exception:
    """Return the one failure itself, or several failures as one `RoleAppFailures`."""
    assert failures, "nothing failed"
    if len(failures) == 1:
        return failures[0]
    return RoleAppFailures("\n".join(failure_text(failure) for failure in failures), failures)
