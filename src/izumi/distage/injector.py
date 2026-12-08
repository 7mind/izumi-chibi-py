"""The injector: the entry point to planning, verification and provisioning."""

from __future__ import annotations

import typing
from collections.abc import Awaitable, Callable, Coroutine, Sequence
from typing import Any, overload

from izumi.distage import _planner
from izumi.distage._provision import execute
from izumi.distage._solver import DEFAULT_BUDGET
from izumi.distage.axis import Axis
from izumi.distage.errors import DistageError
from izumi.distage.functoid import Functoid
from izumi.distage.keys import DIKey, key_of
from izumi.distage.locator import Locator, call_in, complete
from izumi.distage.plan import Plan
from izumi.distage.planner_input import PlannerInput
from izumi.distage.verify import Report, verify


class Injector:
    """
    Makes plans from modules, verifies modules and executes plans.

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
            self._outside(),
            declared,
            exclude,
            DEFAULT_BUDGET if budget is None else budget,
            allow_unused,
        )

    def produce(self, plan: Plan) -> Locator:
        """
        Execute a plan: run the provider of every step, in order and on the calling thread, and
        return a locator with the components. Every call makes its own components; the plan can be
        produced again. Close the locator when the components are no longer used.

        The keys that the plan imports must be in the parent locator of the injector.

        Raises, before anything is acquired: `DistageError` for a plan that needs an event loop
        (`Plan.is_async`; `produce_async` executes those), `LocatorClosedError` when the parent
        locator is closed, and `ProvisioningError` when the parent lacks a key that the plan
        imports.

        When a provider raises an `Exception`, everything acquired so far is released, in the
        reverse order of acquisition, and a `ProvisioningError` with the key and the binding is
        raised from it; if releasing failed too, its `cleanup` holds the `ReleaseError`. An
        interrupt continues unchanged after everything was released.
        """
        return complete(execute(plan, self._parent, {}, False))

    async def produce_async(self, plan: Plan) -> Locator:
        """
        Execute a plan as `produce` does, awaiting the providers and resources that are
        asynchronous. Steps run one after another. A cancellation of the task that awaits this
        releases what was acquired and continues; one that is still pending after the last step
        is delivered before the locator is returned, for which the event loop gets one turn.
        Close the locator with `aclose` in the same event loop.
        """
        return await execute(plan, self._parent, {}, True)

    def produce_run[R](self, input: PlannerInput, fn: Callable[..., R]) -> R:
        """
        Plan `input` with the parameters of `fn` added to its roots, produce the plan, call `fn`
        with the components, close the locator and return what `fn` returned.

        The parameters of `fn` mean what the parameters of a constructor mean (see
        `Functoid.of`): a required parameter is a required root, an optional one receives its
        component if the plan has one, and an unnamed `logging.Logger` that nothing binds is the
        logger named after `fn`.

        The locator is closed whatever happens. An exception of `fn` propagates; if closing fails
        as well, the `ReleaseError` is raised from it, except that an interrupt continues as what
        it is, with a note. Raises what `plan` and `produce` raise, and `DistageError` for a
        function declared with ``async def``: `produce_run_async` awaits those.
        """
        consumer = Functoid.of(fn)
        if consumer.is_async:
            raise DistageError(
                f"{consumer.name} is declared with `async def`: run it with produce_run_async()"
            )
        plan = _planner.plan_for(input, consumer, self._outside())
        with self.produce(plan) as locator:
            # through the functoid that was planned: the function is read once
            return call_in(locator, consumer)

    @overload
    async def produce_run_async[R](
        self, input: PlannerInput, fn: Callable[..., Coroutine[Any, Any, R]]
    ) -> R: ...

    @overload
    async def produce_run_async[R](self, input: PlannerInput, fn: Callable[..., R]) -> R: ...

    async def produce_run_async(self, input: PlannerInput, fn: Callable[..., object]) -> object:
        """
        Plan, produce, run and close as `produce_run` does, awaiting what is asynchronous: the
        providers, the releases, and `fn` if it is declared with ``async def``.

        A `StopIteration` that `fn` raises arrives as a `RuntimeError` raised from it, because it
        cannot leave a coroutine (PEP 479); every other exception of `fn` propagates as it does
        from `produce_run`.
        """
        consumer = Functoid.of(fn)
        plan = _planner.plan_for(input, consumer, self._outside())
        async with await self.produce_async(plan) as locator:
            result = call_in(locator, consumer)
            if consumer.is_async:
                return await typing.cast(Awaitable[object], result)
            return result
