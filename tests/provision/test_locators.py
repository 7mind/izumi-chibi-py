"""Locators: reading components, here and in parents, and closing."""

import asyncio
import contextlib
import gc
import threading
import warnings
from collections.abc import AsyncIterator

import pytest

from izumi.distage import (
    Activation,
    DefinitionError,
    DIKey,
    DistageError,
    Injector,
    Lifecycle,
    Locator,
    LocatorClosedError,
    MissingInstanceError,
    ModuleDef,
    Plan,
    PlannerInput,
    ProvisioningError,
    ReleaseError,
    Roots,
    Subcontext,
)
from izumi.distage.locator import Components
from tests.provision.support import (
    EMPTY,
    BadMessage,
    Halt,
    Journal,
    Logger,
    NoNotes,
    SyncWorld,
    World,
    key,
    s,
    untyped,
)


def two_levels(world: World, journal: Journal) -> tuple[Locator, Locator]:
    """A parent with a resource, a logger and a `None`; a child with a resource of its own."""
    base = ModuleDef()
    world.bind_res(base, journal, "shared")
    base.make(Logger).using().value(Logger("base"))
    base.make(int).using().value(untyped(None))
    parent = world.make(base, EMPTY, s("shared"), Logger, int)
    app = ModuleDef()
    world.bind_res(app, journal, "own", "shared")
    child = world.make(app, EMPTY, s("own"), injector=Injector.inherit(parent))
    return parent, child


# ---- reading ----


def test_get_find_and_has_look_here_and_then_in_the_parents(world: World) -> None:
    journal = Journal()
    parent, child = two_levels(world, journal)
    for wanted, name, value in (("own", "own", "own"), ("shared", "shared", "shared")):
        assert child.get(str, name) == child.get(s(wanted)) == value
        assert child.find(str, name) == child.find(s(wanted)) == value
        assert child.has(str, name) and child.has(s(wanted))
    assert child.get(Logger).prefix == "base" and child.has(Logger)
    # the parent does not look into its children
    assert parent.has(str, "shared") and not parent.has(str, "own")
    assert parent.find(str, "own") is None
    with pytest.raises(MissingInstanceError, match=r"^no instance of str@own$"):
        parent.get(str, "own")
    # a key that nobody has
    assert not child.has(float) and child.find(float) is None
    with pytest.raises(MissingInstanceError) as missing:
        child.get(float, "rate")
    assert missing.value.key == key(float, "rate") and isinstance(missing.value, LookupError)
    # a component that is None: `find` cannot tell it from a missing one, `has` and `get` can
    assert child.get(int) is None and child.find(int) is None and child.has(int)
    world.close(child)
    world.close(parent)


def test_a_key_given_together_with_a_name_and_a_form_that_is_no_key_are_refused(
    world: World,
) -> None:
    journal = Journal()
    parent, child = two_levels(world, journal)
    for read in (child.get, child.find, child.has):
        with pytest.raises(DefinitionError, match="str@own is given together with the name 'x'"):
            read(s("own"), "x")
        with pytest.raises(DefinitionError, match="union"):
            read(untyped(str | None))
    world.close(child)
    world.close(parent)


def test_keys_lists_what_the_locator_made_in_the_order_of_construction(world: World) -> None:
    journal = Journal()
    module = ModuleDef()
    # defined against the order of construction
    world.bind_res(module, journal, "c", "b")
    world.bind_res(module, journal, "b", "a")
    world.bind_res(module, journal, "a")
    module.many(str).named("all").ref(str, "c")
    locator = world.make(module, EMPTY, key(set[str], "all"))
    assert locator.keys() == (s("a"), s("b"), s("c"), key(set[str], "all"))
    assert journal.text() == "open a,open b,open c"
    # what comes from the parent is not listed
    inherited = ModuleDef()
    world.bind_res(inherited, journal, "d", "c")
    child = world.make(inherited, EMPTY, s("d"), injector=Injector(locator))
    assert child.keys() == (s("d"),) and child.plan.imports() == (s("c"),)
    world.close(child)
    world.close(locator)


# ---- closing ----


def test_a_closed_locator_answers_no_question_about_components(world: World) -> None:
    journal = Journal()
    parent, child = two_levels(world, journal)
    plan = child.plan
    world.close(child)
    assert child.closed and not parent.closed
    for read in (child.get, child.find):
        with pytest.raises(LocatorClosedError, match="the locator is closed"):
            read(str, "own")
        # also for what its parent still has
        with pytest.raises(LocatorClosedError):
            read(Logger)
    assert not child.has(str, "own") and not child.has(Logger)
    with pytest.raises(LocatorClosedError):
        world.run_in(child, lambda: None)
    # what it was stays known
    assert child.keys() == (s("own"),) and child.plan is plan and child.parent is parent
    assert parent.get(Logger).prefix == "base"
    world.close(parent)


def test_closing_twice_releases_once(world: World) -> None:
    journal = Journal()
    parent, child = two_levels(world, journal)
    journal.reset()
    world.close(child)
    world.close(child)
    world.close(parent)
    world.close(parent)
    assert journal.text() == "close own,close shared"


def test_a_child_still_reads_what_a_closed_parent_made(world: World) -> None:
    journal = Journal()
    parent, child = two_levels(world, journal)
    world.close(parent)
    assert child.get(str, "shared") == "shared" and child.has(Logger)
    world.close(child)


def test_nothing_is_produced_under_a_closed_parent(world: World) -> None:
    journal = Journal()
    parent, child = two_levels(world, journal)
    world.close(child)
    world.close(parent)
    journal.reset()
    with pytest.raises(LocatorClosedError, match="the parent locator is closed"):
        world.produce(Injector(parent), child.plan)
    assert journal.text() == ""


def test_an_import_that_the_parent_lacks_is_refused_before_anything_is_acquired(
    world: World,
) -> None:
    journal = Journal()
    parent, child = two_levels(world, journal)
    other = ModuleDef()
    world.bind_res(other, journal, "other")
    stranger = world.make(other, EMPTY, s("other"))
    journal.reset()
    for injector in (Injector(), Injector(stranger)):
        with pytest.raises(ProvisioningError) as lacking:
            world.produce(injector, child.plan)
        assert lacking.value.key == s("shared") and lacking.value.binding is None
        assert lacking.value.cleanup is None and lacking.value.__cause__ is None
        assert "the plan imports it and the parent locator does not have it" in str(lacking.value)
    assert journal.text() == ""
    for locator in (stranger, child, parent):
        world.close(locator)


def test_a_locator_is_a_context_manager_that_closes(world: World) -> None:
    journal = Journal()
    module = ModuleDef()
    world.bind_res(module, journal, "a")
    plan = Injector().plan(PlannerInput([module]))

    async def scenario() -> Locator:
        async with await Injector().produce_async(plan) as entered:
            assert entered.get(str, "a") == "a" and not entered.closed
        return entered

    if isinstance(world, SyncWorld):
        with Injector().produce(plan) as locator:
            assert locator.get(str, "a") == "a" and not locator.closed
    else:
        locator = asyncio.run(scenario())
    assert locator.closed and journal.text() == "open a,close a"


def leaky(world: World, journal: Journal, leak: Exception) -> Plan:
    def release(value: str) -> None:
        journal.add(f"close {value}")
        raise leak

    module = ModuleDef()
    module.make(str).named("a").using().from_resource(world.resource(lambda: "a", release))
    return Injector().plan(PlannerInput([module]))


def test_a_failing_release_after_a_failing_block_is_raised_from_the_failure(world: World) -> None:
    journal = Journal()
    leak = OSError("leak")
    boom = RuntimeError("boom")
    plan = leaky(world, journal, leak)

    async def scenario(failure: BaseException | None) -> None:
        async with await Injector().produce_async(plan):
            if failure is not None:
                raise failure

    def use(failure: BaseException | None) -> None:
        if isinstance(world, SyncWorld):
            with Injector().produce(plan):
                if failure is not None:
                    raise failure
        else:
            asyncio.run(scenario(failure))

    # no failure of the block: the failure of closing is raised
    with pytest.raises(ReleaseError) as alone:
        use(None)
    assert alone.value.exceptions == (leak,) and alone.value.__cause__ is None
    # an exception of the block: the failure of closing is raised from it
    with pytest.raises(ReleaseError) as after:
        use(boom)
    assert after.value.exceptions == (leak,) and after.value.__cause__ is boom
    # an interrupt continues as what it is, and says what happened
    halt = Halt("halt")
    with pytest.raises(Halt) as interrupted:
        use(halt)
    assert interrupted.value is halt
    assert halt.__notes__ == [
        "releasing what had been acquired also failed: "
        "release of str@a: OSError: leak (1 sub-exception)"
    ]
    assert journal.text() == "close a,close a,close a"


def test_an_interrupted_release_continues_after_the_remaining_releases_ran(world: World) -> None:
    journal = Journal()
    halt = Halt("halt")
    leak = OSError("leak")

    def failing(name: str, failure: BaseException) -> Lifecycle[str]:
        def release(value: str) -> None:
            journal.add(f"close {value}")
            raise failure

        return world.resource(lambda: name, release)

    module = ModuleDef()
    world.bind_res(module, journal, "first")
    module.make(str).named("leaks").using().from_resource(failing("leaks", leak))
    module.make(str).named("halts").using().from_resource(failing("halts", halt))
    module.make(str).named("stops").using().from_resource(failing("stops", Halt("again")))
    world.bind_res(module, journal, "last")
    locator = world.make(
        module, EMPTY, *(s(name) for name in ("first", "leaks", "halts", "stops", "last"))
    )
    journal.reset()
    with pytest.raises(Halt) as interrupted:
        world.close(locator)
    assert journal.text() == "close last,close stops,close halts,close leaks,close first"
    # the first interrupt continues; what else happened is in its notes
    assert interrupted.value.args == ("again",)
    assert interrupted.value.__notes__ == [
        "the release of str@halts was interrupted as well: Halt: halt",
        "releases failed as well: release of str@leaks: OSError: leak (1 sub-exception)",
    ]
    assert locator.closed


def test_a_release_function_may_close_its_own_locator(world: World) -> None:
    journal = Journal()
    holder: list[Locator] = []

    def release(value: str) -> None:
        journal.add(f"close {value}")
        # the locator counts as closed already: this does nothing and does not wait
        holder[0].close()

    module = ModuleDef()
    world.bind_res(module, journal, "a")
    module.make(str).named("b").using().from_resource(world.resource(lambda: "b", release))
    holder.append(world.make(module, EMPTY, s("a"), s("b")))
    journal.reset()
    world.close(holder[0])
    assert journal.text() == "close b,close a"


# ---- asynchronous releases ----


def test_close_refuses_asynchronous_releases_before_releasing_anything() -> None:
    journal = Journal()

    @contextlib.asynccontextmanager
    async def connection() -> AsyncIterator[str]:
        journal.add("open c")
        yield "c"
        journal.add("close c")

    async def release(value: str) -> None:
        journal.add(f"close {value}")

    def plain(value: str) -> None:
        journal.add(f"close {value}")

    module = ModuleDef()
    module.make(str).named("p").using().from_resource(Lifecycle.make(lambda: "p", plain))
    module.make(str).named("c").using().from_resource(
        Lifecycle.from_async_context_manager(connection)
    )
    # acquired without an event loop, released in one
    module.make(str).named("r").using().from_resource(Lifecycle.make(lambda: "r", release))
    module.make(str).named("q").using().from_resource(Lifecycle.make(lambda: "q", plain))
    plan = Injector().plan(PlannerInput([module]))
    message = (
        r"the locator holds what is released asynchronously \(str@c, str@r\): "
        r"close it with `await locator.aclose\(\)` or `async with`"
    )

    async def scenario() -> None:
        locator = await Injector().produce_async(plan)
        journal.reset()
        with pytest.raises(DistageError, match=message):
            locator.close()
        with pytest.raises(DistageError, match=message), locator:
            pass
        # nothing was released and the locator is as it was
        assert journal.text() == "" and not locator.closed and locator.get(str, "c") == "c"
        await locator.aclose()
        assert journal.text() == "close q,close r,close c,close p" and locator.closed
        # closing a closed locator does nothing, in either way
        locator.close()
        await locator.aclose()
        assert journal.text() == "close q,close r,close c,close p"

    asyncio.run(scenario())


def test_what_produce_async_made_without_asynchronous_releases_is_closed_either_way() -> None:
    journal = Journal()

    async def acquire() -> str:
        await asyncio.sleep(0)
        journal.add("open a")
        return "a"

    module = ModuleDef()
    module.make(str).named("a").using().from_resource(
        Lifecycle.make(acquire, lambda value: journal.add(f"close {value}"))
    )
    plan = Injector().plan(PlannerInput([module]))
    assert plan.is_async
    locator = asyncio.run(Injector().produce_async(plan))
    locator.close()
    assert journal.text() == "open a,close a"


# ---- unclosed locators ----


def test_an_unclosed_locator_with_resources_warns_when_it_is_collected(world: World) -> None:
    journal = Journal()
    module = ModuleDef()
    world.bind_res(module, journal, "a")
    world.bind_res(module, journal, "b", "a")
    module.make(int).using().value(1)
    locator = world.make(module, EMPTY, s("b"), int)
    message = (
        "a locator was never closed, what its components acquired is not released: str@a, str@b"
    )
    with pytest.warns(ResourceWarning, match=message):
        del locator
        gc.collect()
    # nothing is released on its behalf
    assert journal.text() == "open a,open b"


def test_a_locator_that_holds_nothing_or_was_closed_does_not_warn(world: World) -> None:
    journal = Journal()
    plain = ModuleDef()
    plain.make(int).using().value(1)
    plain.make(str).using().from_resource(Lifecycle.pure("nothing to release"))
    without = world.make(plain, EMPTY, int, str)
    held = ModuleDef()
    world.bind_res(held, journal, "a")
    closed = world.make(held, EMPTY, s("a"))
    world.close(closed)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        del without, closed
        gc.collect()
    assert caught == []


def test_a_locator_in_a_reference_cycle_with_its_components_still_warns(world: World) -> None:
    journal = Journal()

    class Handler:
        def __init__(self, itself: Subcontext[int], a: str) -> None:
            self.itself = itself
            self.a = a

    inner = ModuleDef()
    inner.make(int).using().value(1)
    module = ModuleDef()
    world.bind_res(module, journal, "a")
    module.make_subcontext(int).with_submodule(inner)
    module.make(Handler).using().functoid(world.provider(Handler).annotate_arg("a", "a"))
    # the subcontext knows the locator that holds it
    locator = world.make(module, EMPTY, Handler)
    with pytest.warns(ResourceWarning, match="str@a"):
        del locator
        gc.collect()


# ---- the constructor ----


def test_the_constructor_refuses_what_is_not_the_start_of_an_execution() -> None:
    module = ModuleDef()
    module.make(int).using().value(1)
    plan = Injector().plan(PlannerInput([module]))
    with pytest.raises(AssertionError, match="is not a plan"):
        Locator(untyped("plan"), None, Components({}, [], []))
    with pytest.raises(AssertionError, match="is not a locator"):
        Locator(plan, untyped("parent"), Components({}, [], []))
    with pytest.raises(AssertionError, match="is not the content of a locator"):
        Locator(plan, None, untyped({}))
    with pytest.raises(AssertionError, match="starts with the local dependencies of its plan"):
        Locator(plan, None, Components({key(int): 1}, [], []))
    with pytest.raises(AssertionError, match="starts with nothing made"):
        Locator(plan, None, Components({}, [key(int)], []))


def test_the_plan_of_a_run_is_not_executed_without_its_local_dependencies(world: World) -> None:
    def double(n: int) -> str:
        return str(n * 2)

    inner = ModuleDef()
    inner.make(str).using().functoid(world.provider(double))
    module = ModuleDef()
    module.make_subcontext(str).with_submodule(inner).local_dependency(int)
    plan = Injector().plan(PlannerInput([module], Roots.everything(), Activation.empty()))
    step = plan.step(key(Subcontext[str]))
    assert step is not None and step.subplan is not None
    with pytest.raises(ProvisioningError) as refused:
        world.produce(Injector(), step.subplan)
    assert refused.value.key == DIKey.of(int) and refused.value.binding is None
    assert str(refused.value) == (
        "cannot make int: it is a local dependency of a subcontext, "
        "which only a run of the subcontext gives"
    )


# ---- running functions ----


def test_run_refuses_a_function_that_must_be_awaited_and_run_async_awaits_it() -> None:
    async def later(n: int) -> int:
        await asyncio.sleep(0)
        return n + 1

    def plain(n: int) -> int:
        return n + 2

    module = ModuleDef()
    module.make(int).using().value(1)
    with Injector().produce(Injector().plan(PlannerInput([module]))) as locator:
        with pytest.raises(DistageError) as refused:
            locator.run(untyped(later))
        assert type(refused.value) is DistageError
        assert str(refused.value).endswith(
            "later is declared with `async def`: run it with run_async()"
        )
        assert asyncio.run(locator.run_async(later)) == 2
        assert asyncio.run(locator.run_async(plain)) == locator.run(plain) == 3
        with pytest.raises(DefinitionError, match="the parameter 'x' has no annotation"):
            locator.run(untyped(lambda x: x))


def test_an_exception_of_the_function_that_runs_propagates_unchanged(world: World) -> None:
    journal = Journal()
    module = ModuleDef()
    world.bind_res(module, journal, "a")
    locator = world.make(module, EMPTY, s("a"))
    for failure in (RuntimeError("boom"), LookupError("no"), Halt("halt")):

        def fail(failure: BaseException = failure) -> None:
            raise failure

        with pytest.raises(type(failure)) as raised:
            world.run_in(locator, fail)
        assert raised.value is failure
    # the same on the calling thread for what an iterator ends with
    ended = StopIteration("ended")

    def end() -> None:
        raise ended

    with pytest.raises(StopIteration) as stopped:
        locator.run(end)
    assert stopped.value is ended
    # running releases nothing
    assert journal.text() == "open a" and not locator.closed
    world.close(locator)


# ---- diagnostics do not stop a release ----


def test_a_release_failure_whose_text_cannot_be_built_does_not_stop_the_releases(
    world: World,
) -> None:
    journal = Journal()
    bad = BadMessage()
    silent = NoNotes("takes no notes")

    def failing(name: str, failure: Exception) -> Lifecycle[str]:
        def release(value: str) -> None:
            journal.add(f"close {value}")
            raise failure

        return world.resource(lambda: name, release)

    module = ModuleDef()
    world.bind_res(module, journal, "earlier")
    module.make(str).named("silent").using().from_resource(failing("silent", silent))
    module.make(str).named("bad").using().from_resource(failing("bad", bad))
    locator = world.make(module, EMPTY, s("earlier"), s("silent"), s("bad"))
    journal.reset()
    with pytest.raises(ReleaseError) as raised:
        world.close(locator)
    # the walk went on to the earlier resources
    assert journal.text() == "close bad,close silent,close earlier"
    assert raised.value.exceptions == (bad, silent)
    # the text falls back to the type; a note that cannot be attached is given up
    assert raised.value.message == (
        "release of str@bad: BadMessage; release of str@silent: NoNotes: takes no notes"
    )
    assert bad.__notes__ == ["raised by the release of str@bad"]
    assert not hasattr(silent, "__notes__")


def test_an_interrupt_that_takes_no_notes_still_continues_after_a_failed_release() -> None:
    class Stubborn(BaseException):
        def add_note(self, note: str) -> None:
            raise TypeError(f"this interrupt takes no notes, not even {note!r}")

    journal = Journal()
    stop = Stubborn()
    world = SyncWorld()

    def release(value: str) -> None:
        journal.add(f"close {value}")
        raise BadMessage

    module = ModuleDef()
    world.bind_res(module, journal, "earlier")
    module.make(str).named("bad").using().from_resource(world.resource(lambda: "bad", release))
    plan = Injector().plan(PlannerInput([module]))
    journal.reset()
    with pytest.raises(Stubborn) as interrupted, Injector().produce(plan):
        raise stop
    assert interrupted.value is stop
    assert journal.text() == "open earlier,close bad,close earlier"


# ---- closing from several threads and tasks ----

# How long a thread is given to do what it must not do before the test looks.
GRACE = 0.2
# How long a thread waits for the test before it gives up.
PATIENCE = 30.0


def test_a_second_close_from_another_thread_returns_when_the_releases_are_done() -> None:
    journal = Journal()
    world = SyncWorld()
    started = threading.Event()
    resume = threading.Event()

    def release(value: str) -> None:
        journal.add(f"closing {value}")
        started.set()
        assert resume.wait(PATIENCE)
        journal.add(f"closed {value}")

    base = ModuleDef()
    world.bind_res(base, journal, "shared")
    parent = world.make(base, EMPTY, s("shared"))
    app = ModuleDef()
    app.make(str).named("own").using().from_resource(
        world.resource(lambda: "own", release, s("shared"))
    )
    child = world.make(app, EMPTY, s("own"), injector=Injector(parent))
    journal.reset()

    def child_then_parent() -> None:
        assert started.wait(PATIENCE)
        # the order that the documentation asks for: the child first
        child.close()
        parent.close()

    first = threading.Thread(target=child.close)
    second = threading.Thread(target=child_then_parent)
    first.start()
    second.start()
    assert started.wait(PATIENCE)
    second.join(GRACE)
    # the child is still releasing: the second thread waits, and the parent is untouched
    waiting = second.is_alive()
    events_while_waiting = journal.text()
    resume.set()
    first.join(PATIENCE)
    second.join(PATIENCE)
    assert waiting and events_while_waiting == "closing own"
    assert journal.text() == "closing own,closed own,close shared"


def test_a_second_aclose_returns_at_once_while_the_first_is_in_progress() -> None:
    journal = Journal()

    async def scenario() -> None:
        started = asyncio.Event()
        resume = asyncio.Event()

        async def release(value: str) -> None:
            journal.add(f"closing {value}")
            started.set()
            await resume.wait()
            journal.add(f"closed {value}")

        module = ModuleDef()
        module.make(str).using().from_resource(Lifecycle.make(lambda: "a", release))
        locator = await Injector().produce_async(Injector().plan(PlannerInput([module])))
        first = asyncio.create_task(locator.aclose())
        await started.wait()
        # as contextlib.AsyncExitStack: the second caller finds nothing to release
        await locator.aclose()
        locator.close()
        journal.add("second returned")
        resume.set()
        await first

    asyncio.run(scenario())
    assert journal.text() == "closing a,second returned,closed a"


# ---- interruptions of releases ----


def test_an_interrupt_from_a_release_has_the_exception_in_flight_as_its_context(
    world: World,
) -> None:
    journal = Journal()
    halt = Halt("halt")
    boom = RuntimeError("boom")

    def release(value: str) -> None:
        journal.add(f"close {value}")
        raise halt

    module = ModuleDef()
    world.bind_res(module, journal, "earlier")
    module.make(str).named("halts").using().from_resource(world.resource(lambda: "h", release))
    plan = Injector().plan(PlannerInput([module]))

    async def scenario() -> None:
        async with await Injector().produce_async(plan):
            raise boom

    with pytest.raises(Halt) as interrupted:
        if isinstance(world, SyncWorld):
            with Injector().produce(plan):
                raise boom
        else:
            asyncio.run(scenario())
    # an interruption of the program, not a failure of the release: it replaces what was in flight
    assert interrupted.value is halt and halt.__context__ is boom
    assert journal.text() == "open earlier,close h,close earlier"


# ---- StopIteration ----


def test_run_async_turns_a_stop_iteration_of_a_synchronous_function_into_a_runtime_error() -> None:
    ended = StopIteration("ended")

    def end(n: int) -> int:
        ended.add_note(f"with {n}")
        raise ended

    module = ModuleDef()
    module.make(int).using().value(1)
    target = PlannerInput([module])

    async def scenario() -> None:
        # a coroutine cannot raise StopIteration (PEP 479): the interpreter converts it
        async with await Injector().produce_async(Injector().plan(target)) as locator:
            with pytest.raises(RuntimeError, match="coroutine raised StopIteration") as raised:
                await locator.run_async(end)
            assert raised.value.__cause__ is ended
        with pytest.raises(RuntimeError, match="coroutine raised StopIteration"):
            await Injector().produce_run_async(target, end)

    asyncio.run(scenario())
    # on the calling thread it arrives as it is
    with pytest.raises(StopIteration) as unchanged:
        Injector().produce_run(target, end)
    assert unchanged.value is ended
