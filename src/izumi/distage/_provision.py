"""
Provisioning: the execution of a plan into a locator.

There is one implementation of the walk over a plan, `execute`, and it is a coroutine. The
asynchronous entry points await it. The synchronous ones run the same coroutine to its end on the
calling thread, without an event loop (`izumi.distage.locator.complete`): a coroutine runs like a
function until it awaits something that is not ready, and the walk awaits only what is declared
asynchronous, which a synchronous execution refuses before it acquires anything. So the
synchronous producer cannot differ from the asynchronous one in what it does, only in what it
accepts.

The alternative, a generator that yields what must be awaited and two drivers for it, gives the
same guarantee but makes every call of a provider a ``yield`` with a protocol of its own; as a
coroutine the walk reads like the sequential code it is. Closing a locator, running a subcontext
and what follows a failure are written once in the same way.

Steps run one after another. What a provider acquired is recorded as soon as the provider
returns, so that whatever fails afterwards releases it.
"""

from __future__ import annotations

import enum
import logging
import typing
from collections.abc import Awaitable, Mapping
from dataclasses import dataclass
from typing import assert_never

from izumi.distage.bindings import (
    Binding,
    FactoryImpl,
    FunctoidImpl,
    RefImpl,
    ResourceImpl,
    SubcontextImpl,
    ValueImpl,
)
from izumi.distage.errors import (
    DistageError,
    LocatorClosedError,
    ProvisioningError,
    ReleaseError,
)
from izumi.distage.factory import Factory
from izumi.distage.functoid import Functoid
from izumi.distage.keys import DIKey
from izumi.distage.locator import Components, Held, Locator, error_text
from izumi.distage.plan import Call, Plan, Source, Step, StepKind
from izumi.distage.subcontext import Subcontext


class _NotModified(enum.Enum):
    """What a call receives in place of the component so far when it is not a modification."""

    NOT_MODIFIED = enum.auto()


class _Failed(Exception):
    """Carries the failure of a provider from the call to where everything acquired is released."""

    def __init__(self, key: DIKey[object], binding: Binding, reason: str, error: Exception) -> None:
        super().__init__(reason)
        self.key = key
        self.binding = binding
        self.reason = reason
        self.error = error


def _refuse(
    plan: Plan, parent: Locator | None, local: Mapping[DIKey[object], object], may_await: bool
) -> None:
    """Refuse what cannot be executed, before anything is acquired."""
    if not may_await:
        for step in plan.steps:
            if any(call.is_async for call in step.calls()):
                raise DistageError(
                    f"the plan needs an event loop: making {step.key} is asynchronous. "
                    "Execute it with produce_async(), or with the asynchronous form of the run"
                )
    if parent is not None and parent.closed:
        raise LocatorClosedError("the parent locator is closed: nothing can be produced under it")
    for step in plan.steps:
        if step.kind is StepKind.IMPORT and (parent is None or not parent.has(step.key)):
            raise ProvisioningError(
                step.key, None, "the plan imports it and the parent locator does not have it", None
            )
        if step.kind is StepKind.LOCAL and step.key not in local:
            raise ProvisioningError(
                step.key,
                None,
                "it is a local dependency of a subcontext, which only a run of the subcontext gives",
                None,
            )


async def _abandon(locator: Locator) -> ReleaseError | None:
    """Release what an execution acquired before it failed; return the failures of that."""
    try:
        await locator.aclose()
    except ReleaseError as cleanup:
        return cleanup
    return None


async def execute(
    plan: Plan, parent: Locator | None, local: Mapping[DIKey[object], object], may_await: bool
) -> Locator:
    """
    Run the steps of a plan in order and return the locator of what they made.

    `parent` is the locator that has what the plan imports. `local` are the local dependencies of
    the run of a subcontext: a value for every LOCAL step of the plan, and nothing else. Without
    `may_await` a plan that needs an event loop is refused, and the coroutine then never
    suspends.

    Raises, before anything is acquired: `DistageError` for a plan that needs an event loop when
    none may be used, `LocatorClosedError` for a closed parent, and `ProvisioningError` for an
    imported key that the parent lacks or a local dependency without a value.

    When a provider raises an `Exception`, everything acquired so far is released in the reverse
    order of acquisition and a `ProvisioningError` with the key and the binding is raised from
    it; `cleanup` of that error holds the failures of releasing, if any. Any other exception, an
    interrupt or a cancellation, continues unchanged after everything was released, with a note if
    releasing failed.
    """
    _refuse(plan, parent, local, may_await)
    components = Components(dict(local), [], [])
    locator = Locator(plan, parent, components)
    execution = _Execution(locator, parent, components)
    failure: _Failed
    try:
        for step in plan.steps:
            await execution.run(step)
        return locator
    except _Failed as failed:
        # reported below, outside the handler: the carrier is not part of the error's history
        failure = failed
    except BaseException as stop:
        cleanup = await _abandon(locator)
        if cleanup is not None:
            stop.add_note(f"releasing what had been acquired also failed: {cleanup}")
        raise
    cleanup = await _abandon(locator)
    raise ProvisioningError(
        failure.key, failure.binding, failure.reason, cleanup
    ) from failure.error


@dataclass(frozen=True, slots=True)
class _Execution:
    """One execution of a plan: the locator that it fills."""

    locator: Locator
    parent: Locator | None
    components: Components

    async def run(self, step: Step) -> None:
        """Execute one step: give its key a component."""
        value: object
        match step.kind:
            case StepKind.IMPORT | StepKind.LOCAL:
                # the parent has the one, and the locator started with the other
                return
            case StepKind.SET:
                members: set[object] = set()
                for element in step.elements:
                    member = await self._provide(step, element, _NotModified.NOT_MODIFIED)
                    try:
                        members.add(member)
                    except Exception as error:
                        reason = f"its result cannot be a member of a set: {error_text(error)}"
                        raise _Failed(step.key, element.binding, reason, error) from None
                value = members
            case StepKind.MAKE:
                assert step.definition is not None
                value = await self._provide(step, step.definition, _NotModified.NOT_MODIFIED)
                for modification in step.modifications:
                    value = await self._provide(step, modification, value)
            case _:
                assert_never(step.kind)
        self.components.instances[step.key] = value
        self.components.made.append(step.key)

    async def _provide(self, step: Step, call: Call, so_far: object) -> object:
        """
        Run one binding of a step and return what it gives. `so_far` is the component that a
        modification receives.
        """
        implementation = call.binding.implementation
        match implementation:
            case ValueImpl(value):
                return value
            case RefImpl(target):
                return self._component(target)
            case FunctoidImpl(functoid):
                return await self._call(step, call, functoid, so_far)
            case ResourceImpl(lifecycle):
                acquired = await self._call(step, call, lifecycle.acquire, so_far)
                # recorded before anything else can fail
                if acquired.release is not None or acquired.release_async is not None:
                    held = Held(step.key, acquired.release, acquired.release_async)
                    self.components.held.append(held)
                return acquired.value
            case FactoryImpl(functoid):
                # what is injected is resolved now, once; the rest comes with every call
                assisted = tuple(
                    argument.param
                    for argument in call.arguments
                    if argument.source is Source.ASSISTED
                )
                injected = self._arguments(call, functoid, so_far)
                return Factory[object](step.key, functoid, injected, assisted)
            case SubcontextImpl(_, local_keys, result):
                assert step.subplan is not None, f"the subcontext {step.key} has no plan of a run"
                return Subcontext(
                    step.key, local_keys, result, step.subplan, self.locator, execute, {}
                )
            case None:
                raise AssertionError(f"the declaration of the set {step.key} is not a call")
            case _:
                assert_never(implementation)

    async def _call[R](self, step: Step, call: Call, functoid: Functoid[R], so_far: object) -> R:
        """Call a provider with its arguments; its failure names the key and the binding."""
        arguments = self._arguments(call, functoid, so_far)
        try:
            result = functoid.call(arguments)
            if functoid.is_async:
                return await typing.cast(Awaitable[R], result)
            return result
        except Exception as error:
            raise _Failed(step.key, call.binding, error_text(error), error) from None

    def _arguments(
        self, call: Call, functoid: Functoid[object], so_far: object
    ) -> dict[str, object]:
        """The arguments of a call that the plan resolves, by parameter name."""
        arguments: dict[str, object] = {}
        for argument in call.arguments:
            param = argument.param
            match argument.source:
                case Source.COMPONENT:
                    arguments[param.name] = self._component(param.key)
                case Source.LOGGER:
                    arguments[param.name] = logging.getLogger(functoid.name)
                case Source.SELF:
                    assert so_far is not _NotModified.NOT_MODIFIED, (
                        f"{call.binding} takes the component it modifies and is not a modification"
                    )
                    arguments[param.name] = so_far
                case Source.ABSENT:
                    pass
                case Source.ASSISTED:
                    assert isinstance(call.binding.implementation, FactoryImpl), (
                        f"{call.binding} has an assisted parameter and is not a factory"
                    )
                case _:
                    assert_never(argument.source)
        return arguments

    def _component(self, key: DIKey[object]) -> object:
        """The component of a key that an earlier step made, or that the plan imports."""
        instances = self.components.instances
        if key in instances:
            return instances[key]
        assert self.parent is not None, f"the plan has no earlier step for {key}"
        return self.parent.get(key)
