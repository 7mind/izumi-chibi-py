"""The injector: the entry point to planning and verification."""

from __future__ import annotations

from collections.abc import Sequence

from izumi.distage import _planner
from izumi.distage._solver import DEFAULT_BUDGET
from izumi.distage.axis import Axis
from izumi.distage.keys import DIKey, key_of
from izumi.distage.locator import Locator
from izumi.distage.plan import Plan
from izumi.distage.planner_input import PlannerInput
from izumi.distage.verify import Report, provided_by, verify


class Injector:
    """
    Makes plans from modules and verifies modules.

    An injector is immutable and may be used from several threads at once. With a parent locator,
    a key that a module does not bind is taken from the parent, and a key that neither has is a
    planning error.
    """

    __slots__ = ("_parent",)

    def __init__(self, parent: Locator | None = None) -> None:
        self._parent = parent

    @classmethod
    def inherit(cls, parent: Locator) -> Injector:
        """Return an injector whose plans may take components from `parent`."""
        return cls(parent)

    def _outside(self) -> _planner.Outside:
        """Tell which keys the surroundings of the injector provide."""
        return _planner.nothing_outside if self._parent is None else self._parent.has

    def plan(self, input: PlannerInput) -> Plan:
        """
        Decide which bindings of the module construct the roots under the activation, and in
        which order. No provider runs: a plan is computed from the declared dependencies alone.

        Only what the roots need takes part: a binding that nothing reaches is not in the plan and
        cannot make planning fail. With `Roots.everything()` every key of the module is a root as
        far as the activation leaves it a binding: a key whose bindings the activation all
        contradicts is left out, and a conflict is still a failure. The activation may leave axes
        open; planning then succeeds as long as no decision depends on an open axis.

        Raises `DefinitionError` when two axes of the module and the activation have one name, and
        `PlanningError` with every defect found, each with the path from a root to the key at
        fault.
        """
        return _planner.plan(input, self._outside())

    def verify(
        self,
        input: PlannerInput,
        *,
        exclude: Sequence[Sequence[Axis]] = (),
        provided: Sequence[type[object] | DIKey[object]] = (),
        budget: int | None = None,
        allow_unused: bool = False,
    ) -> Report:
        """
        Decide, without constructing anything, whether the module gives a valid plan for the
        roots under every permitted activation: under every combination of choices of the axes
        that the bindings, the activation and the exclusions mention. The choices of an axis are
        its members, whether or not a binding mentions them.

        The activation of `input` restricts the activations: only those that agree with it are
        permitted, and the empty activation permits all. Each element of `exclude` is one
        forbidden combination of choices: ``exclude=[(Repo.Dummy, World.Real)]`` forbids the dummy
        repository together with the real world and leaves both choices permitted otherwise.
        `provided` names keys that the surroundings will supply, besides what the parent locator
        has: such a key is not missing when nothing binds it. `budget` bounds the work, in pairs of
        a key and a partial activation; `None` is the default of the solver, and a report whose
        budget was exhausted is incomplete, which is not a success. With `allow_unused`, bindings
        that no permitted activation selects are listed and do not fail the report.

        With `Roots.everything()` every key of the module is verified as far as it has a binding:
        a key that some activation leaves without one is not a failure.

        A failure comes with a counterexample: a complete activation under which `plan` fails in
        the way the failure says. Verification concerns complete activations: planning under an
        activation that leaves an axis open can fail where every completion succeeds.

        Raises `DefinitionError` for roots that name no key, for an exclusion that is empty or not
        a conjunction of choices, and for two axes with one name; `ValueError` for a budget that
        is not positive.
        """
        if budget is not None and budget <= 0:
            raise ValueError(f"the budget of verification must be positive, got {budget}")
        declared = frozenset(key if isinstance(key, DIKey) else key_of(key) for key in provided)
        return verify(
            input,
            provided_by(self._outside(), declared),
            exclude,
            DEFAULT_BUDGET if budget is None else budget,
            allow_unused,
        )
