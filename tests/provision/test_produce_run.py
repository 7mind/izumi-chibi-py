"""`produce_run`: plan for a function, produce, run it, close."""

import asyncio
from typing import Annotated

import pytest

from izumi.distage import (
    Activation,
    DefinitionError,
    DistageError,
    Id,
    Injector,
    ModuleDef,
    PlannerInput,
    PlanningError,
    ProvisioningError,
    ReleaseError,
    Roots,
)
from tests.provision.support import Halt, Journal, Logger, Repo, World, s, untyped

type B = Annotated[str, Id("b")]
type Extra = Annotated[str, Id("extra")]


def unneeded() -> int:
    raise AssertionError("a component that neither a root nor the function needs was made")


def app(world: World, journal: Journal) -> ModuleDef:
    module = ModuleDef()
    world.bind_res(module, journal, "a")
    world.bind_res(module, journal, "b", "a")
    world.bind_res(module, journal, "extra")
    module.make(Logger).using().value(Logger("L"))
    module.make(int).using().func(unneeded)
    return module


# Go: TestRun.
def test_the_parameters_of_the_function_are_roots_and_the_locator_is_closed_after_it(
    world: World,
) -> None:
    journal = Journal()
    module = app(world, journal)

    def use(b: B, log: Logger) -> str:
        journal.add(f"run {b} {log.prefix}")
        return "result"

    # the input names no root: the function decides what is made
    assert world.produce_run(Injector(), PlannerInput([module], Roots.empty()), use) == "result"
    assert journal.text() == "open a,open b,run b L,close b,close a"
    # the roots of the input are made as well
    journal.reset()
    rooted = PlannerInput([module], Roots.target(s("extra")))
    assert world.produce_run(Injector(), rooted, use) == "result"
    assert journal.text() == "open a,open b,open extra,run b L,close extra,close b,close a"


def test_an_optional_parameter_is_an_optional_root(world: World) -> None:
    journal = Journal()
    module = ModuleDef()
    world.bind_res(module, journal, "b")
    module.make(str).named("extra").tagged(Repo.Prod).using().from_resource(
        world.res(journal, "extra")
    )

    def use(b: B, extra: Extra | None, missing: float = 1.5) -> str:
        return f"{b} {extra} {missing}"

    injector = Injector()
    # the activation leaves the key without a binding: the parameter is absent
    target = PlannerInput([module], Roots.empty(), Activation(Repo.Dummy))
    assert world.produce_run(injector, target, use) == "b None 1.5"
    assert journal.text() == "open b,close b"
    journal.reset()
    prod = target.with_activation(Activation(Repo.Prod))
    assert world.produce_run(injector, prod, use) == "b extra 1.5"
    assert journal.text() == "open b,open extra,close extra,close b"


def test_an_exception_of_the_function_propagates_after_the_release(world: World) -> None:
    journal = Journal()
    module = app(world, journal)
    boom = RuntimeError("boom")

    def fail(b: B) -> None:
        journal.add(f"fail {b}")
        raise boom

    with pytest.raises(RuntimeError) as raised:
        world.produce_run(Injector(), PlannerInput([module], Roots.empty()), fail)
    assert raised.value is boom and not hasattr(boom, "__notes__")
    assert journal.text() == "open a,open b,fail b,close b,close a"

    # an interrupt passes through as well, after the components were released
    halt = Halt("stop")

    def interrupt(b: B) -> None:
        journal.add(f"interrupt {b}")
        raise halt

    journal.reset()
    with pytest.raises(Halt) as interrupted:
        world.produce_run(Injector(), PlannerInput([module], Roots.empty()), interrupt)
    assert interrupted.value is halt
    assert journal.text() == "open a,open b,interrupt b,close b,close a"


def test_a_failing_release_is_raised_alone_or_from_the_failure_of_the_function(
    world: World,
) -> None:
    journal = Journal()
    leak = OSError("leak")
    boom = RuntimeError("boom")

    def release(value: str) -> None:
        journal.add(f"close {value}")
        raise leak

    module = ModuleDef()
    world.bind_res(module, journal, "a")
    module.make(str).named("b").using().from_resource(world.resource(lambda: "b", release, s("a")))
    target = PlannerInput([module], Roots.empty())

    def use(b: B) -> str:
        return b

    def fail(b: B) -> str:
        journal.add(f"fail {b}")
        raise boom

    def interrupt(b: B) -> str:
        raise Halt(b)

    # the function succeeded: its result is lost to the failure of closing
    with pytest.raises(ReleaseError) as alone:
        world.produce_run(Injector(), target, use)
    assert alone.value.exceptions == (leak,) and alone.value.__cause__ is None
    # every release ran
    assert journal.text() == "open a,close b,close a"
    journal.reset()
    with pytest.raises(ReleaseError) as after:
        world.produce_run(Injector(), target, fail)
    assert after.value.exceptions == (leak,) and after.value.__cause__ is boom
    assert journal.text() == "open a,fail b,close b,close a"
    with pytest.raises(Halt) as interrupted:
        world.produce_run(Injector(), target, interrupt)
    assert interrupted.value.__notes__ == [
        "releasing what had been acquired also failed: "
        "release of str@b: OSError: leak (1 sub-exception)"
    ]


def test_what_fails_before_the_function_runs(world: World) -> None:
    journal = Journal()
    module = app(world, journal)
    boom = RuntimeError("boom")

    def never(missing: float) -> None:
        raise AssertionError(f"the function ran, with {missing}")

    def broken() -> float:
        raise boom

    with pytest.raises(PlanningError, match="missing binding: float"):
        world.produce_run(Injector(), PlannerInput([module], Roots.empty()), never)
    failing = ModuleDef()
    world.bind_res(failing, journal, "a")
    failing.make(float).using().functoid(world.provider(broken).add_dependency(s("a")))
    with pytest.raises(ProvisioningError) as raised:
        world.produce_run(Injector(), PlannerInput([failing], Roots.empty()), never)
    assert raised.value.__cause__ is boom and journal.text() == "open a,close a"
    # a function whose parameters cannot be injected is refused before anything is planned
    with pytest.raises(DefinitionError, match="the parameter 'x' has no annotation"):
        world.produce_run(Injector(), PlannerInput([module]), untyped(lambda x: x))
    assert journal.text() == "open a,close a"


def test_the_function_takes_what_the_parent_locator_has(world: World) -> None:
    journal = Journal()
    base = ModuleDef()
    world.bind_res(base, journal, "b")
    parent = world.make(base, Activation.empty(), s("b"))
    module = ModuleDef()
    world.bind_res(module, journal, "extra", "b")

    def use(b: B, extra: Extra) -> str:
        return f"{b} {extra}"

    target = PlannerInput([module], Roots.empty())
    assert world.produce_run(Injector.inherit(parent), target, use) == "b extra"
    # what the parent made stays; the run released its own
    assert journal.text() == "open b,open extra,close extra"
    world.close(parent)


def test_an_asynchronous_function_needs_produce_run_async() -> None:
    journal = Journal()
    module = ModuleDef()
    module.make(Logger).using().value(Logger("L"))

    async def use(log: Logger) -> str:
        await asyncio.sleep(0)
        journal.add(f"run {log.prefix}")
        return "awaited"

    def plain(log: Logger) -> str:
        return f"plain {log.prefix}"

    target = PlannerInput([module], Roots.empty())
    with pytest.raises(DistageError) as refused:
        Injector().produce_run(target, untyped(use))
    assert type(refused.value) is DistageError
    assert str(refused.value).endswith(
        "use is declared with `async def`: run it with produce_run_async()"
    )
    assert journal.text() == ""
    assert asyncio.run(Injector().produce_run_async(target, use)) == "awaited"
    assert asyncio.run(Injector().produce_run_async(target, plain)) == "plain L"
    assert journal.text() == "run L"


def test_the_synchronous_run_refuses_a_plan_that_needs_an_event_loop() -> None:
    async def later() -> float:
        raise AssertionError("an asynchronous provider ran without an event loop")

    def use(value: float) -> float:
        raise AssertionError(f"the function ran, with {value}")

    module = ModuleDef()
    module.make(float).using().func(later)
    with pytest.raises(DistageError, match="the plan needs an event loop: making float"):
        Injector().produce_run(PlannerInput([module], Roots.empty()), use)


# What the annotation of `use_current` names. A provider rebinds it while the plan is executed.
Current = int


def use_current(value: "Current") -> object:
    return value


def test_the_function_is_called_through_the_functoid_that_was_planned(world: World) -> None:
    def text() -> str:
        # from now on the annotation of the function resolves to another key
        globals()["Current"] = str
        return "text"

    module = ModuleDef()
    module.make(int).using().value(7)
    module.make(str).using().functoid(world.provider(text))
    target = PlannerInput([module], Roots.target(str))
    try:
        # introspected once, before planning: the call receives the planned component
        assert world.produce_run(Injector(), target, use_current) == 7
    finally:
        globals()["Current"] = int
