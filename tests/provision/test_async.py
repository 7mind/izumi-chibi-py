"""What only an event loop shows: awaiting, cancellation, and the refusal to go without a loop."""

import asyncio
import contextlib
import typing
from collections.abc import AsyncIterator, Iterator

import pytest

from izumi.distage import (
    DefinitionError,
    DistageError,
    Functoid,
    Injector,
    Lifecycle,
    ModuleDef,
    PlannerInput,
    ProvisioningError,
    ReleaseError,
    Roots,
)
from tests.provision.support import Journal, World, depending, s


class Connection:
    def __init__(self, name: str) -> None:
        self.name = name


def after(lifecycle: Lifecycle[str], *deps: str) -> Lifecycle[str]:
    return depending(lifecycle, *(s(dep) for dep in deps))


def test_every_form_of_resource_is_acquired_and_released_in_one_event_loop() -> None:
    journal = Journal()

    async def open_plain() -> str:
        await asyncio.sleep(0)
        journal.add("open plain")
        return "plain"

    async def close_plain(value: str) -> None:
        await asyncio.sleep(0)
        journal.add(f"close {value}")

    @contextlib.contextmanager
    def manager() -> Iterator[str]:
        journal.add("enter manager")
        yield "manager"
        journal.add("exit manager")

    @contextlib.asynccontextmanager
    async def async_manager() -> AsyncIterator[str]:
        await asyncio.sleep(0)
        journal.add("enter async manager")
        yield "async manager"
        await asyncio.sleep(0)
        journal.add("exit async manager")

    def generator() -> Iterator[str]:
        journal.add("start generator")
        yield "generator"
        journal.add("finish generator")

    async def async_generator() -> AsyncIterator[str]:
        await asyncio.sleep(0)
        journal.add("start async generator")
        yield "async generator"
        await asyncio.sleep(0)
        journal.add("finish async generator")

    async def made(plain: str) -> Connection:
        await asyncio.sleep(0)
        journal.add("make connection")
        return Connection(plain)

    async def renamed(connection: Connection) -> Connection:
        await asyncio.sleep(0)
        journal.add("modify connection")
        return Connection(connection.name + "'")

    module = ModuleDef()

    def bind(name: str, lifecycle: Lifecycle[str], *deps: str) -> None:
        module.make(str).named(name).using().from_resource(after(lifecycle, *deps))

    bind("plain", Lifecycle.make(open_plain, close_plain))
    bind("m", Lifecycle.from_context_manager(manager), "plain")
    bind("am", Lifecycle.from_async_context_manager(async_manager), "m")
    bind("g", Lifecycle.from_generator(generator), "am")
    bind("ag", Lifecycle.from_generator(async_generator), "g")
    module.make(Connection).using().functoid(
        Functoid.of(made).annotate_arg("plain", "plain").add_dependency(s("ag"))
    )
    module.modify(Connection).by(renamed)
    module.many(Connection).ref(Connection)
    injector = Injector()
    plan = injector.plan(PlannerInput([module], Roots.target(set[Connection])))
    assert plan.is_async

    async def scenario() -> None:
        async with await injector.produce_async(plan) as locator:
            (connection,) = locator.get(set[Connection])
            assert connection.name == "plain'" and locator.get(str, "ag") == "async generator"
            journal.add("use")

    asyncio.run(scenario())
    assert journal.events == [
        "open plain",
        "enter manager",
        "enter async manager",
        "start generator",
        "start async generator",
        "make connection",
        "modify connection",
        "use",
        "finish async generator",
        "finish generator",
        "exit async manager",
        "exit manager",
        "close plain",
    ]


def test_produce_async_executes_a_plan_that_needs_no_event_loop() -> None:
    journal = Journal()
    module = ModuleDef()
    module.make(str).named("a").using().from_resource(
        Lifecycle.make(lambda: "a", lambda value: journal.add(f"close {value}"))
    )
    plan = Injector().plan(PlannerInput([module]))
    assert not plan.is_async

    async def scenario() -> None:
        locator = await Injector().produce_async(plan)
        assert locator.get(str, "a") == "a"
        await locator.aclose()

    asyncio.run(scenario())
    assert journal.text() == "close a"


def test_a_provider_that_gives_an_awaitable_without_being_declared_async_is_not_awaited() -> None:
    async def scenario() -> None:
        future: asyncio.Future[int] = asyncio.get_running_loop().create_future()
        module = ModuleDef()
        module.make(asyncio.Future).using().func(lambda: future)
        async with await Injector().produce_async(Injector().plan(PlannerInput([module]))) as made:
            # what is asynchronous is known from declarations: this component is the future
            assert made.get(asyncio.Future) is future
        future.cancel()

    asyncio.run(scenario())


# ---- cancellation ----

# Go: TestContextOfProvisioning. The context of Go is the task of asyncio here: cancelling the
# task that awaits `produce_async` is what cancelling the context of `Produce` is.


def watched(journal: Journal) -> Lifecycle[str]:
    """A resource whose release needs the event loop: a cleanup must be able to await."""

    async def acquire() -> str:
        journal.add("open watch")
        return "watch"

    async def release(value: str) -> None:
        await asyncio.sleep(0)
        journal.add(f"close {value}, cancelling: {current_task().cancelling()}")

    return Lifecycle.make(acquire, release)


def current_task() -> asyncio.Task[object]:
    task = asyncio.current_task()
    assert task is not None
    return task


def test_cancelling_the_task_that_awaits_produce_async_releases_what_was_acquired() -> None:
    journal = Journal()

    async def scenario() -> None:
        reached = asyncio.Event()

        async def stuck() -> str:
            reached.set()
            await asyncio.Event().wait()
            raise AssertionError("the provider went on after the cancellation")

        module = ModuleDef()
        module.make(str).named("watch").using().from_resource(watched(journal))
        module.make(str).named("stuck").using().functoid(
            Functoid.of(stuck).add_dependency(s("watch"))
        )
        module.make(str).named("after").using().functoid(
            Functoid.of(stuck).add_dependency(s("stuck"))
        )
        plan = Injector().plan(PlannerInput([module], Roots.target(s("after"))))
        task = asyncio.create_task(Injector().produce_async(plan))
        await reached.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert task.cancelled()

    asyncio.run(scenario())
    # the cleanup ran to its end although the task was being cancelled
    assert journal.text() == "open watch,close watch, cancelling: 1"


def test_a_cancellation_between_two_steps_stops_provisioning_at_the_next_await() -> None:
    journal = Journal()

    async def scenario() -> None:
        def stop() -> str:
            journal.add("stop")
            current_task().cancel()
            return ""

        async def after() -> str:
            await asyncio.sleep(0)
            journal.add("the step after the cancellation ran")
            return ""

        module = ModuleDef()
        module.make(str).named("watch").using().from_resource(watched(journal))
        module.make(str).named("stop").using().functoid(
            Functoid.of(stop).add_dependency(s("watch"))
        )
        module.make(str).named("after").using().functoid(
            Functoid.of(after).add_dependency(s("stop"))
        )
        plan = Injector().plan(PlannerInput([module], Roots.target(s("after"))))
        task = asyncio.create_task(Injector().produce_async(plan))
        with pytest.raises(asyncio.CancelledError):
            await task
        assert task.cancelled()

    asyncio.run(scenario())
    assert journal.text() == "open watch,stop,close watch, cancelling: 1"


def test_a_task_that_is_cancelled_before_it_starts_runs_nothing() -> None:
    journal = Journal()

    async def scenario() -> None:
        module = ModuleDef()
        module.make(str).named("watch").using().from_resource(watched(journal))
        plan = Injector().plan(PlannerInput([module]))
        task = asyncio.create_task(Injector().produce_async(plan))
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())
    assert journal.text() == ""


# ---- without an event loop ----


def test_the_synchronous_producer_refuses_a_plan_that_needs_an_event_loop() -> None:
    journal = Journal()

    async def later() -> int:
        raise AssertionError("an asynchronous provider ran without an event loop")

    async def close_later(value: str) -> None:
        raise AssertionError(f"an asynchronous release of {value} ran without an event loop")

    async def later_modified(component: int) -> int:
        raise AssertionError(f"an asynchronous modification of {component} ran without a loop")

    def opened() -> str:
        journal.add("open")
        return "a"

    by_provider = ModuleDef()
    by_provider.make(str).named("a").using().from_resource(
        Lifecycle.make(opened, lambda value: journal.add(f"close {value}"))
    )
    by_provider.make(int).using().functoid(Functoid.of(later).add_dependency(s("a")))
    by_release = ModuleDef()
    by_release.make(str).named("a").using().from_resource(Lifecycle.make(opened, close_later))
    by_modification = ModuleDef()
    by_modification.make(int).using().value(1)
    by_modification.modify(int).by(later_modified)
    for module, culprit in ((by_provider, "int"), (by_release, "str@a"), (by_modification, "int")):
        plan = Injector().plan(PlannerInput([module]))
        assert plan.is_async
        with pytest.raises(DistageError) as refused:
            Injector().produce(plan)
        assert str(refused.value) == (
            f"the plan needs an event loop: making {culprit} is asynchronous. "
            "Execute it with produce_async(), or with the asynchronous form of the run"
        )
        assert type(refused.value) is DistageError
    # refused before anything was acquired, and nothing was left to be awaited
    assert journal.text() == ""


# ---- what the definition layer refuses when a provider runs ----


def test_a_coroutine_from_a_provider_that_is_not_declared_async_fails_provisioning() -> None:
    journal = Journal()

    async def later() -> int:
        raise AssertionError("the coroutine ran")

    def hidden() -> int:
        return typing.cast(int, later())

    module = ModuleDef()
    module.make(str).named("a").using().from_resource(
        Lifecycle.make(lambda: "a", lambda value: journal.add(f"close {value}"))
    )
    module.make(int).using().functoid(Functoid.of(hidden).add_dependency(s("a")))
    plan = Injector().plan(PlannerInput([module], Roots.target(int)))
    assert not plan.is_async
    for produce in (Injector().produce, lambda plan: asyncio.run(Injector().produce_async(plan))):
        journal.reset()
        with pytest.raises(ProvisioningError) as raised:
            produce(plan)
        # the coroutine is closed, not left to be collected unawaited
        assert isinstance(raised.value.__cause__, DefinitionError)
        assert "returned a coroutine, but it is not declared with `async def`" in str(raised.value)
        assert journal.text() == "close a"


def test_a_generator_that_does_not_yield_once_fails_where_it_is_wrong(world: World) -> None:
    journal = Journal()

    def silent() -> Iterator[str]:
        journal.add("silent ran")
        return
        yield "never"

    def twice() -> Iterator[str]:
        yield "first"
        journal.add("resumed")
        yield "second"

    module = ModuleDef()
    world.bind_res(module, journal, "a")
    module.make(str).named("twice").using().from_resource(
        after(Lifecycle.from_generator(twice), "a")
    )
    module.make(str).named("silent").using().from_resource(
        after(Lifecycle.from_generator(silent), "twice")
    )
    injector = Injector()
    # acquiring: a failure of provisioning, and what was acquired is released
    plan = injector.plan(PlannerInput([module], Roots.target(s("silent"))))
    with pytest.raises(ProvisioningError, match="did not yield") as unacquired:
        world.produce(injector, plan)
    assert unacquired.value.key == s("silent")
    assert isinstance(unacquired.value.cleanup, ReleaseError)
    assert journal.text() == "open a,silent ran,resumed,close a"
    # releasing: a failure of closing, and the other releases run
    journal.reset()
    locator = world.produce(
        injector, injector.plan(PlannerInput([module], Roots.target(s("twice"))))
    )
    with pytest.raises(ReleaseError, match="release of str@twice: DistageError: the generator"):
        world.close(locator)
    assert journal.text() == "open a,resumed,close a"


# ---- cancellation at the edges ----


def test_a_cancellation_that_is_pending_when_the_last_step_ends_is_delivered_before_the_hand_off() -> (
    None
):
    journal = Journal()

    def acquire() -> str:
        journal.add("open")
        # requested, and not delivered: nothing after this suspends
        current_task().cancel()
        return "a"

    module = ModuleDef()
    module.make(str).using().from_resource(
        Lifecycle.make(acquire, lambda value: journal.add(f"close {value}"))
    )
    plan = Injector().plan(PlannerInput([module]))
    assert not plan.is_async

    async def scenario() -> None:
        task = asyncio.create_task(Injector().produce_async(plan))
        with pytest.raises(asyncio.CancelledError):
            await task
        assert task.cancelled()

    asyncio.run(scenario())
    # the locator would have been discarded with the result of the task: it was closed instead
    assert journal.text() == "open,close a"


def test_a_cancellation_during_an_asynchronous_release_goes_to_that_release_and_the_rest_runs() -> (
    None
):
    journal = Journal()

    async def scenario() -> None:
        releasing = asyncio.Event()

        async def stuck(value: str) -> None:
            journal.add(f"closing {value}")
            releasing.set()
            try:
                await asyncio.Event().wait()
            finally:
                # the release function is where the cancellation arrives: it may clean up
                journal.add(f"cancelled in the release of {value}")

        async def release(value: str) -> None:
            await asyncio.sleep(0)
            journal.add(f"closed {value}")

        module = ModuleDef()
        module.make(str).named("a").using().from_resource(Lifecycle.make(lambda: "a", release))
        module.make(str).named("b").using().from_resource(
            after(Lifecycle.make(lambda: "b", stuck), "a")
        )
        locator = await Injector().produce_async(Injector().plan(PlannerInput([module])))
        closing = asyncio.create_task(locator.aclose())
        await releasing.wait()
        closing.cancel()
        with pytest.raises(asyncio.CancelledError):
            await closing
        assert closing.cancelled() and locator.closed

    asyncio.run(scenario())
    # one cancellation: the other release ran to its end, and the cancellation continued
    assert journal.text() == "closing b,cancelled in the release of b,closed a"
