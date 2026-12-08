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
    def initiate(self, cause: BaseException | None = None) -> None:
        """
        Ask the application to stop: the launcher stops waiting, stops the services and releases
        everything, as it does on a signal. With a cause the launch fails with it. Only the first
        call counts. The call does not wait, and it may come from any thread.
        """


class LaunchShutdown(ShutdownInitiator):
    """
    The `ShutdownInitiator` of one launch. It records the first request; while the launch
    listens, a request also wakes it.
    """

    __slots__ = ("_cause", "_guard", "_initiated", "_wake")

    def __init__(self) -> None:
        self._guard = threading.Lock()
        self._initiated = False
        self._cause: BaseException | None = None
        self._wake: Callable[[], object] | None = None

    def initiate(self, cause: BaseException | None = None) -> None:
        """Record the request, unless there was one, and wake the launch if it listens."""
        with self._guard:
            if self._initiated:
                return
            self._initiated = True
            self._cause = cause
            if self._wake is not None:
                self._wake()

    @property
    def initiated(self) -> bool:
        """Whether the end was asked for."""
        with self._guard:
            return self._initiated

    @property
    def cause(self) -> BaseException | None:
        """The cause that the first request gave, if there was a request and it gave one."""
        with self._guard:
            return self._cause

    def listen(self, wake: Callable[[], object]) -> None:
        """
        Have `wake` called by the first request, from the thread that makes it. The launch
        listens before a component can have the initiator.
        """
        with self._guard:
            assert self._wake is None and not self._initiated, "a launch listens once, at its start"
            self._wake = wake

    def ignore(self) -> None:
        """Stop waking the launch: it has ended."""
        with self._guard:
            self._wake = None
