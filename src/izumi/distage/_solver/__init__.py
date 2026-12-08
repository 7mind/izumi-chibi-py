"""
The solver: which binding every key gets under an activation, and whether planning succeeds under
every activation. It works on integers and knows nothing about types, callables or modules.
"""

from dataclasses import dataclass

from izumi.distage._solver.problem import (
    NONE,
    UNSET,
    Activation,
    Binding,
    Dep,
    Index,
    Kind,
    Point,
    Problem,
    Root,
    index,
)
from izumi.distage._solver.solve import Issue, IssueKind, Solution, Status
from izumi.distage._solver.solve import solve as _solve
from izumi.distage._solver.verify import DEFAULT_BUDGET, Finding, Verdict, VerifyOptions
from izumi.distage._solver.verify import verify as _verify

__all__ = [
    "DEFAULT_BUDGET",
    "NONE",
    "UNSET",
    "Activation",
    "Binding",
    "Compiled",
    "Dep",
    "Finding",
    "Issue",
    "IssueKind",
    "Kind",
    "Point",
    "Problem",
    "Root",
    "Solution",
    "Status",
    "Verdict",
    "VerifyOptions",
    "compile",
]


@dataclass(frozen=True, slots=True)
class Compiled:
    """
    A validated problem. It is immutable: `solve` and `verify` do not change it and may be called
    concurrently.
    """

    _index: Index

    @property
    def problem(self) -> Problem:
        """The problem that was compiled."""
        return self._index.problem

    def solve(self, activation: Activation) -> Solution:
        """
        Plans the roots under an activation, which may be partial, and returns every failure
        rather than the first. Raises `ValueError` for an activation that does not fit the problem.
        """
        return _solve(self._index, activation)

    def verify(self, options: VerifyOptions) -> Verdict:
        """
        Decides whether planning the roots succeeds under every permitted complete activation.
        Raises `ValueError` for invalid options.
        """
        return _verify(self._index, options)


def compile(problem: Problem) -> Compiled:
    """Validates a problem. Raises `ValueError` that names every defect found."""
    return Compiled(index(problem))
