"""
Verification: whether a module gives a valid plan for its roots under every permitted activation,
decided without constructing anything.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from izumi.distage import _solver as solver
from izumi.distage._planner import AxisSpace, Outside, Translation, translate
from izumi.distage.axis import Activation, Axis, choices_problems
from izumi.distage.bindings import Binding
from izumi.distage.errors import DefinitionError, DistageError, Issue
from izumi.distage.keys import DIKey
from izumi.distage.planner_input import PlannerInput


@dataclass(frozen=True, slots=True)
class Failure:
    """
    A defect of the dependency graph together with the activations under which it shows.

    `issue` is the defect as planning reports it under the counterexample. `under` is the part of
    the activation that causes the failure: it has a choice only on the axes that matter, and every
    permitted activation that agrees with it fails. `counterexample` is one complete permitted
    activation under which planning the roots fails with this issue. `regions` counts the partial
    activations under which the defect was found; `under` is the first of them, and when there are
    more, correcting the defect there can leave it elsewhere.
    """

    issue: Issue
    under: Activation
    counterexample: Activation
    regions: int

    def __str__(self) -> str:
        """Render the failure over several lines."""
        more = f" (and under {self.regions - 1} more)" if self.regions > 1 else ""
        return f"{self.issue}\n    under: {self.under}{more}\n    counterexample: {self.counterexample}"


# What planning makes of a key that lies on a cycle: it has its bindings, or it passes the question
# on to its fallback.
_ON_A_CIRCLE = frozenset({solver.Status.BOUND, solver.Status.DELEGATED})


def _plural(count: int, noun: str) -> str:
    return f"1 {noun}" if count == 1 else f"{count} {noun}s"


@dataclass(frozen=True, slots=True)
class Report:
    """
    The outcome of `Injector.verify`.

    `failures` lists the defects found, each once, with a counterexample. `unused` lists the
    bindings that no permitted activation selects although they could apply: a default that more
    specific bindings always override, or a binding whose condition never holds where its key is
    needed. Bindings of keys that the roots never need are not looked at; bindings whose condition
    the exclusions forbid, and bindings named in a failure, are left out. `incomplete` says that
    the budget was exhausted: nothing is proved then, whatever the other fields say. `examined` is
    the number of pairs of a key and a partial activation that were examined. `unused_allowed`
    says that unused bindings do not make the report fail.
    """

    failures: tuple[Failure, ...]
    unused: tuple[Binding, ...]
    incomplete: bool
    examined: int
    unused_allowed: bool

    def __post_init__(self) -> None:
        # snapshots: a list that the caller keeps must not change the report later
        object.__setattr__(self, "failures", tuple(self.failures))
        object.__setattr__(self, "unused", tuple(self.unused))

    @property
    def ok(self) -> bool:
        """
        Whether every permitted activation gives a valid plan for the roots: verification ran to
        the end, found no failure and, unless unused bindings are allowed, no unused binding.
        """
        return (
            not self.incomplete and not self.failures and (self.unused_allowed or not self.unused)
        )

    def raise_if_failed(self) -> None:
        """Raise `VerificationError` with this report unless it is `ok`."""
        if not self.ok:
            raise VerificationError(self)

    def __str__(self) -> str:
        """Render the report: a verdict line, then every failure and every unused binding."""
        if self.incomplete:
            head = (
                "verification is incomplete: the budget was exhausted after "
                f"{self.examined} pairs of a key and a partial activation; nothing is proved"
            )
        elif self.ok:
            head = (
                "verification passed: every permitted activation gives a plan "
                f"({self.examined} pairs of a key and a partial activation examined)"
            )
        else:
            head = (
                f"verification failed: {_plural(len(self.failures), 'failure')}, "
                f"{_plural(len(self.unused), 'unused binding')}"
            )
        parts = [head, *(str(failure) for failure in self.failures)]
        if self.unused:
            lines = ["never selected under any permitted activation:"]
            lines.extend(f"    {binding}" for binding in self.unused)
            parts.append("\n".join(lines))
        return "\n\n".join(parts)


class VerificationError(DistageError):
    """Verification did not pass; `report` says why."""

    report: Report

    def __init__(self, report: Report) -> None:
        assert not report.ok, "a VerificationError for a report that is ok"
        self.report = report
        super().__init__(str(report))


def _exclusion_problems(exclude: Sequence[Sequence[Axis]]) -> list[str]:
    problems: list[str] = []
    for at, conjunction in enumerate(exclude):
        if len(conjunction) == 0:
            problems.append(f"exclusion {at} has no choices: it would forbid every activation")
        problems.extend(f"exclusion {at}: {problem}" for problem in choices_problems(conjunction))
    return problems


def verify(
    input: PlannerInput,
    outside: Outside,
    provided: frozenset[DIKey[object]],
    exclude: Sequence[Sequence[Axis]],
    budget: int,
    allow_unused: bool,
) -> Report:
    """
    Decide whether planning the roots of `input` succeeds under every permitted complete
    activation; see `Injector.verify`, which this implements. `outside` tells which keys the
    parent locator has, `provided` are the keys that the caller declares as supplied, and `budget`
    is positive.
    """
    assert budget > 0, f"the budget is not positive: {budget}"
    problems = _exclusion_problems(exclude)
    if not input.roots.is_everything and not input.roots.keys:
        problems.append("verification needs at least one root")
    if problems:
        raise DefinitionError(problems, origin=None, key=None)
    excluded = [tuple(dict.fromkeys(conjunction)) for conjunction in exclude]
    space = AxisSpace.of(
        input.module,
        (
            *input.activation.choices,
            *(choice for conjunction in excluded for choice in conjunction),
        ),
    )

    def supplied(key: DIKey[object]) -> bool:
        return key in provided or outside(key)

    translation = translate(input.module, input.roots, None, space, supplied)
    # the activation of the input restricts: on its axes, every other choice is forbidden
    restricted = [
        (space.point(other),)
        for chosen in sorted(input.activation.choices, key=str)
        for other in type(chosen)
        if other is not chosen
    ]
    options = solver.VerifyOptions(
        excluded=(*restricted, *(space.points(conjunction) for conjunction in excluded)),
        budget=budget,
    )
    verdict = translation.compiled.verify(options)

    slots = translation.slots
    failures = tuple(
        Failure(
            issue=_counterexample_issue(translation, finding),
            under=space.activation_of(finding.cube),
            counterexample=space.activation_of(finding.example),
            regions=finding.regions,
        )
        for finding in verdict.findings
    )
    # One module can serve several subcontexts, and then a binding is in the problem several
    # times. It is unused if it is selected in none of them, and it is not listed a second time
    # if a failure names it, in whichever of them.
    named = {binding for failure in failures for binding in failure.issue.bindings}
    used = {slots[binding].binding for binding, selected in enumerate(verdict.used) if selected}
    unused = dict.fromkeys(
        binding
        for binding in (slots[at].binding for at in verdict.unused)
        if binding not in named and binding not in used
    )
    return Report(
        failures=failures,
        unused=tuple(unused),
        incomplete=verdict.incomplete,
        examined=verdict.examined,
        unused_allowed=allow_unused,
    )


def _counterexample_issue(translation: Translation, finding: solver.Finding) -> Issue:
    """
    Plan under the example of a finding and return the issue as planning reports it there, with
    the path from a root and the bindings concerned.
    """
    solution = translation.compiled.solve(finding.example)
    found = finding.issue
    if found.kind is solver.IssueKind.CYCLE:
        # Planning may close the same circle at another key: then the issue is the one of
        # planning. It may also close other circles only, since it reports one circle per edge
        # that leads back and not every circle: then the circle of the finding is described as
        # it lies in that solution, which selects every edge of it.
        for issue in solution.issues:
            if issue.kind is found.kind and _same_circle(issue.cycle, found.cycle):
                return translation.issue(solution, issue)
        assert all(solution.status[key] in _ON_A_CIRCLE for key in found.cycle), (
            f"planning under the counterexample {finding.example} does not reach {found}"
        )
        return translation.issue(solution, found)
    for issue in solution.issues:
        if (issue.kind, issue.key, issue.bindings) == (found.kind, found.key, found.bindings):
            return translation.issue(solution, issue)
    raise AssertionError(
        f"planning under the counterexample {finding.example} does not report {found}"
    )


def _same_circle(circle: tuple[int, ...], other: tuple[int, ...]) -> bool:
    """Whether two cycles are one circle of keys, entered at different keys."""
    if len(circle) != len(other) or other[0] not in circle:
        return False
    at = circle.index(other[0])
    return circle[at:] + circle[:at] == other
