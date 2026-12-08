"""Subcontexts: scopes of a plan that are run on demand."""

from __future__ import annotations


class Subcontext[T]:
    """
    Makes a ``T`` on demand, any number of times, each time with components of its own: the
    handling of one request, one job, one session.

    A subcontext is bound under the key ``Subcontext[T]`` with ``make_subcontext(T)`` and a module
    of its own.
    """
