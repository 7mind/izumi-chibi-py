"""Ending an application from the inside."""

from __future__ import annotations

import abc
import threading
from collections.abc import Callable


class ShutdownInitiator(abc.ABC):
    """
    Ends the application from the inside. The launcher makes it available as a component.
    """

    @abc.abstractmethod
    def initiate(self, cause: Exception | None = None) -> None:
        """
        Ask the application to stop: the launcher stops waiting, stops the services and releases
        everything, as it does on a signal. With a cause the launch fails with it, also when the
        cause is given while the application is being stopped already. Only the first call
        counts, and a call after the launch has ended does nothing. The call does not wait, and
        it may come from any thread.

        Raises `TypeError` for a cause that is not an `Exception`: what interrupts a program, as
        `KeyboardInterrupt`, `SystemExit` and a cancellation do, is raised and not given as a
        cause.
        """


def _is_error(cause: object) -> bool:
    return isinstance(cause, Exception)


class LaunchShutdown(ShutdownInitiator):
    """
    The `ShutdownInitiator` of one launch. It records the first request, which also wakes the
    launch while it listens. When the launch ends it takes the cause and listens no more, so a
    later request reaches nothing.
    """

    __slots__ = ("_cause", "_guard", "_initiated", "_wake")

    def __init__(self) -> None:
        self._guard = threading.Lock()
        self._initiated = False
        self._cause: Exception | None = None
        self._wake: Callable[[], object] | None = None

    def initiate(self, cause: Exception | None = None) -> None:
        """Record the request, unless there was one, and wake the launch if it listens."""
        if cause is not None and not _is_error(cause):
            raise TypeError(
                f"the cause of a shutdown is an Exception, not {type(cause).__name__}: "
                "what interrupts a program is raised, not given as a cause"
            )
        with self._guard:
            if self._initiated:
                return
            self._initiated = True
            self._cause = cause
            if self._wake is not None:
                self._wake()

    def listen(self, wake: Callable[[], object]) -> None:
        """
        Have `wake` called by the first request, from the thread that makes it. The launch
        listens before a component can have the initiator.
        """
        with self._guard:
            assert self._wake is None and not self._initiated, "a launch listens at its start"
            self._wake = wake

    def end(self) -> Exception | None:
        """
        End the launch for the initiator: it wakes nothing from now on. Return the cause that the
        first request gave, if there was a request and it gave one.
        """
        with self._guard:
            self._wake = None
            return self._cause
