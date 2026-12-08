"""
Subcontexts at run time: the tests of Gore's subcontext_test.go that execute something, each on
the calling thread and in an event loop.
"""

import asyncio
import threading
import typing

import pytest

from izumi.distage import (
    Activation,
    DIKey,
    DistageError,
    Injector,
    Lifecycle,
    Locator,
    LocatorClosedError,
    MissingInstanceError,
    Module,
    ModuleDef,
    PlannerInput,
    ProvisioningError,
    ReleaseError,
    Roots,
    Subcontext,
    SubcontextError,
)
from tests.provision.support import (
    EMPTY,
    AsyncWorld,
    Halt,
    Journal,
    Repo,
    SyncWorld,
    World,
    key,
    s,
    untyped,
)

# The threads, or the tasks, of the tests of concurrent runs, and the runs of each.
RUNNERS = 8
RUNS = 50

# ---- the fixtures of upstream SubcontextTest ----


class GlobalServiceDependency:
    def useless_const(self) -> int:
        return 88


class GlobalService:
    def __init__(self, dep: GlobalServiceDependency) -> None:
        self.dep = dep

    def sum(self, i: int) -> int:
        return i + 42 + self.dep.useless_const()


class Arg:
    def __init__(self, value: int) -> None:
        self.value = value


class LocalService:
    def local_sum(self) -> int:
        raise NotImplementedError


class LocalServiceGood(LocalService):
    def __init__(self, main: GlobalService, value: Arg) -> None:
        self.main = main
        self.value = value

    def local_sum(self) -> int:
        return self.main.sum(self.value.value) + 99


class Session:
    def __init__(self, n: int) -> None:
        self.n = n


def local_sum(service: LocalService) -> int:
    return service.local_sum()


def outer_service() -> LocalService:
    raise AssertionError("the binding of the outer module was used")


def add_globals(module: ModuleDef, world: World) -> None:
    module.make(GlobalServiceDependency).using().type(GlobalServiceDependency)
    module.make(GlobalService).using().functoid(world.provider(GlobalService))


def same[T](value: T) -> T:
    return value


def subcontext_of[T](
    world: World,
    module: Module | ModuleDef,
    activation: Activation,
    produced: type[T],
    name: str | None = None,
) -> tuple[Subcontext[T], Locator]:
    wanted = key(untyped(Subcontext)[produced], name)
    locator = world.make(module, activation, wanted)
    return typing.cast(Subcontext[T], locator.get(wanted)), locator


# ---- transcribed from upstream SubcontextTest at izumi 27fc6cf7 ----


# Go: TestSubcontextLocalContexts. Upstream: "support local contexts".
def test_a_run_makes_its_own_components_from_local_dependencies_and_shared_ones(
    world: World,
) -> None:
    run = ModuleDef()
    run.make(LocalService).using().functoid(
        world.provider(LocalServiceGood).annotate_arg("value", "x")
    )
    run.make(int).using().functoid(world.provider(local_sum))
    module = ModuleDef()
    add_globals(module, world)
    # this will not be used or instantiated
    module.make(LocalService).using().func(outer_service)
    module.make_subcontext(int).named("test").with_submodule(run).local_dependency(Arg, "x")

    local, context = subcontext_of(world, module, EMPTY, int, "test")
    assert context.has(GlobalServiceDependency) and context.has(GlobalService)
    assert not context.has(LocalService), "the local service must not be in the outer locator"
    assert world.sub_run(local.provide(DIKey.of(Arg, "x"), Arg(1)), same) == 230
    report = Injector().verify(PlannerInput([module], Roots.target(key(Subcontext[int], "test"))))
    assert report.ok, str(report)
    world.close(context)


# Go: TestSubcontextWithoutLocalDependencies. Upstream: "support incomplete dsl chains".
def test_a_subcontext_without_local_dependencies_runs(world: World) -> None:
    run = ModuleDef()
    run.make(Arg).using().value(Arg(2))
    run.make(LocalService).using().functoid(world.provider(LocalServiceGood))
    run.make(int).using().functoid(world.provider(local_sum))
    module = ModuleDef()
    add_globals(module, world)
    module.make_subcontext(int).named("test").with_submodule(run)
    local, context = subcontext_of(world, module, EMPTY, int, "test")
    assert world.sub_run(local, same) == 231
    world.close(context)


# Go: TestSubcontextSelfReference. Upstream: "support self references".
def test_a_component_of_a_run_starts_further_runs_of_its_own_subcontext(world: World) -> None:
    def total(value: Arg, itself: Subcontext[int]) -> int:
        if value.value <= 0:
            return 0
        return 2 + itself.provide(Arg, Arg(value.value - 1)).produce_run(same)

    async def total_async(value: Arg, itself: Subcontext[int]) -> int:
        if value.value <= 0:
            return 0
        return 2 + await itself.provide(Arg, Arg(value.value - 1)).produce_run_async(same)

    run = ModuleDef()
    run.make(int).using().func(total_async if world.is_async else total)
    module = ModuleDef()
    module.make_subcontext(int).with_submodule(run).local_dependency(Arg)
    local, context = subcontext_of(world, module, EMPTY, int)
    assert world.sub_run(local.provide(Arg, Arg(10)), same) == 20
    world.close(context)


# Go: TestSubcontextActivationsOnSubcontexts. Upstream: "support activations on subcontexts".
def test_the_activation_selects_among_the_bindings_of_a_subcontext(world: World) -> None:
    def less(service: LocalService) -> int:
        return service.local_sum() - 2

    dummy_run = ModuleDef()
    dummy_run.make(int).using().functoid(world.provider(local_sum))
    prod_run = ModuleDef()
    prod_run.make(int).using().functoid(world.provider(less))
    module = ModuleDef()
    add_globals(module, world)
    module.make(LocalService).using().type(LocalServiceGood)
    module.make(Arg).using().value(Arg(1))
    # an extraneous local dependency is ignored
    sub = module.make_subcontext(int).named("test").tagged(Repo.Dummy)
    sub.with_submodule(dummy_run).local_dependency(bool)
    sub = module.make_subcontext(int).named("test").tagged(Repo.Prod)
    sub.with_submodule(prod_run).local_dependency(bool)
    dummy, dummy_context = subcontext_of(world, module, Activation(Repo.Dummy), int, "test")
    prod, prod_context = subcontext_of(world, module, Activation(Repo.Prod), int, "test")
    assert world.sub_run(dummy, same) == 230 and world.sub_run(prod, same) == 228
    world.close(dummy_context)
    world.close(prod_context)


# Go: TestSubcontextActivationsInSubcontexts. Upstream: "support activations in subcontexts".
def test_the_activation_selects_among_the_bindings_inside_a_subcontext(world: World) -> None:
    run = ModuleDef()
    run.make(LocalService).using().functoid(world.provider(LocalServiceGood))
    run.make(Arg).tagged(Repo.Dummy).using().value(Arg(1))
    run.make(Arg).tagged(Repo.Prod).using().value(Arg(-1))
    run.make(int).using().functoid(world.provider(local_sum))
    module = ModuleDef()
    add_globals(module, world)
    module.make_subcontext(int).with_submodule(run)
    dummy, dummy_context = subcontext_of(world, module, Activation(Repo.Dummy), int)
    prod, prod_context = subcontext_of(world, module, Activation(Repo.Prod), int)
    assert world.sub_run(dummy, same) == 230 and world.sub_run(prod, same) == 228
    world.close(dummy_context)
    world.close(prod_context)


# Go: TestSubcontextValueTypes. Upstream: "support value types in subcontexts".
def test_a_local_dependency_may_be_a_named_value(world: World) -> None:
    def service(main: GlobalService, value: int) -> LocalService:
        return LocalServiceGood(main, Arg(value))

    run = ModuleDef()
    run.make(LocalService).using().functoid(world.provider(service).annotate_arg("value", "arg"))
    run.make(int).using().functoid(world.provider(local_sum))
    module = ModuleDef()
    add_globals(module, world)
    module.make_subcontext(int).with_submodule(run).local_dependency(int, "arg")
    local, context = subcontext_of(world, module, EMPTY, int)
    arg = DIKey.of(int, "arg")
    assert world.sub_run(local.provide(arg, 1), same) == 230
    assert world.sub_run(local.provide(arg, -1), same) == 228
    world.close(context)


# ---- what a run owns and what it shares ----


def requests(world: World, journal: Journal) -> ModuleDef:
    """
    A pool that all runs share, and a subcontext of the string ``handler#id@pool``: its runs
    acquire a session and a handler for the request whose number is the local dependency.
    """

    def request(name: str, *deps: str) -> Lifecycle[str]:
        def acquire(id: int) -> str:
            journal.add(f"open {name}#{id}")
            return f"{name}#{id}"

        def release(value: str) -> None:
            journal.add(f"close {value}")

        return world.resource(acquire, release, *(s(dep) for dep in deps))

    def result(handler: str, pool: str) -> str:
        return f"{handler}@{pool}"

    run = ModuleDef()
    run.make(str).named("session").using().from_resource(request("session", "pool"))
    run.make(str).named("handler").using().from_resource(request("handler", "session"))
    run.make(str).using().functoid(
        world.provider(result).annotate_arg("handler", "handler").annotate_arg("pool", "pool")
    )
    module = ModuleDef()
    world.bind_res(module, journal, "pool")
    world.bind_res(module, journal, "unused")
    module.make_subcontext(str).with_submodule(run).local_dependency(int)
    return module


# Go: TestSubcontextRunsOwnTheirComponents.
def test_runs_own_their_components_and_share_what_the_locator_made(world: World) -> None:
    journal = Journal()
    sub, locator = subcontext_of(world, requests(world, journal), EMPTY, str)
    # what the runs share is made once, with the locator; nothing of a run exists yet
    assert journal.text() == "open pool"
    assert locator.keys() == (s("pool"), key(Subcontext[str]))

    def use(value: str) -> str:
        journal.add("use")
        return value

    for id in (1, 2):
        journal.reset()
        assert world.sub_run(sub.provide(int, id), use) == f"handler#{id}@pool"
        # constructed for the run and released after the function
        assert journal.text() == (
            f"open session#{id},open handler#{id},use,close handler#{id},close session#{id}"
        )

    # the exception of the function comes back unchanged, after the release
    boom = RuntimeError("boom")

    def fail(value: str) -> str:
        journal.add(f"fail {value}")
        raise boom

    journal.reset()
    with pytest.raises(RuntimeError) as raised:
        world.sub_run(sub.provide(int, 3), fail)
    assert raised.value is boom
    assert journal.text().endswith("fail handler#3@pool,close handler#3,close session#3")

    # an interrupt of the function passes through after the release
    halt = Halt("stop")

    def interrupt(value: str) -> str:
        journal.add(f"interrupt {value}")
        raise halt

    journal.reset()
    with pytest.raises(Halt) as interrupted:
        world.sub_run(sub.provide(int, 4), interrupt)
    assert interrupted.value is halt
    assert journal.text().endswith("close handler#4,close session#4")

    # closing the locator ends the subcontext; what it shared is released then
    journal.reset()
    world.close(locator)
    assert journal.text() == "close pool"
    with pytest.raises(LocatorClosedError, match="the parent locator is closed"):
        world.sub_run(sub.provide(int, 5), use)
    assert journal.text() == "close pool"


def test_a_run_is_a_context_manager_around_what_it_produces(world: World) -> None:
    journal = Journal()
    sub, locator = subcontext_of(world, requests(world, journal), EMPTY, str)
    journal.reset()

    async def scenario() -> None:
        async with sub.provide(int, 7).produce_async() as value:
            journal.add(f"use {value}")

    if isinstance(world, SyncWorld):
        with sub.provide(int, 7).produce() as value:
            journal.add(f"use {value}")
    else:
        assert isinstance(world, AsyncWorld)
        world.runner.run(scenario())
    assert journal.text() == (
        "open session#7,open handler#7,use handler#7@pool,close handler#7,close session#7"
    )
    world.close(locator)


def test_a_failing_release_of_a_run_is_reported_as_closing_a_locator_reports_it(
    world: World,
) -> None:
    leak = OSError("leak")
    boom = RuntimeError("boom")

    def release(value: str) -> None:
        leak.add_note(f"of {value}")
        raise leak

    def fail(value: str) -> str:
        boom.add_note(f"with {value}")
        raise boom

    run = ModuleDef()
    run.make(str).using().from_resource(world.resource(lambda: "x", release))
    module = ModuleDef()
    module.make_subcontext(str).with_submodule(run)
    sub, locator = subcontext_of(world, module, EMPTY, str)
    with pytest.raises(ReleaseError) as alone:
        world.sub_run(sub, same)
    assert alone.value.exceptions == (leak,) and alone.value.__cause__ is None
    with pytest.raises(ReleaseError) as after:
        world.sub_run(sub, fail)
    assert after.value.exceptions == (leak,) and after.value.__cause__ is boom
    world.close(locator)


# Go: TestSubcontextRunFailures.
def test_what_a_run_refuses_and_what_it_releases_when_it_fails(world: World) -> None:
    journal = Journal()
    boom = RuntimeError("boom")

    def doubled(n: int, flag: bool) -> int:
        if flag:
            raise boom
        return n * 2

    def broken(b: str) -> str:
        journal.add(f"break {b}")
        raise boom

    numbers = ModuleDef()
    world.bind_res(numbers, journal, "a")
    numbers.make(int).using().functoid(
        world.provider(doubled).annotate_arg("n", "n").add_dependency(s("a"))
    )
    texts = ModuleDef()
    world.bind_res(texts, journal, "b")
    texts.make(str).using().functoid(world.provider(broken).annotate_arg("b", "b"))
    module = ModuleDef()
    declared = module.make_subcontext(int).with_submodule(numbers)
    declared.local_dependency(int, "n").local_dependency(bool).local_dependency(float)
    module.make_subcontext(str).with_submodule(texts)
    locator = world.make(module, EMPTY, Subcontext[int], Subcontext[str])
    sub = locator.get(Subcontext[int])
    n = DIKey.of(int, "n")
    complete = sub.provide(n, 21).provide(bool, False)
    assert world.sub_run(complete, same) == 42

    def unreachable(value: int) -> int:
        raise AssertionError(f"the function ran, with {value}")

    # a local dependency that the run needs and that is not given
    for incomplete, message in (
        (sub.provide(n, 21), "Subcontext[int]: the local dependency bool is not given: "),
        (sub.provide(bool, False), "Subcontext[int]: the local dependency int@n is not given: "),
        (sub, "Subcontext[int]: the local dependencies int@n, bool are not given: "),
    ):
        journal.reset()
        with pytest.raises(SubcontextError) as refused:
            world.sub_run(incomplete, unreachable)
        assert str(refused.value) == message + "give every local dependency with provide()"
        assert journal.text() == ""
    # a key that is not declared, and one that is given twice
    declared_keys = "(declared: int@n, bool, float)"
    with pytest.raises(SubcontextError) as undeclared:
        complete.provide(str, "x")
    assert str(undeclared.value) == (
        f"Subcontext[int]: str is not declared as a local dependency {declared_keys}"
    )
    with pytest.raises(SubcontextError) as unnamed:
        complete.provide(int, 1)
    assert str(unnamed.value) == (
        f"Subcontext[int]: int is not declared as a local dependency {declared_keys}"
    )
    with pytest.raises(SubcontextError) as twice:
        complete.provide(bool, True)
    assert str(twice.value) == "Subcontext[int]: the local dependency bool is given twice"
    # a declared local dependency that nothing needs may be given or not
    assert world.sub_run(complete.provide(float, 1.5), same) == 42

    # a constructor of the run fails: what the run acquired is released
    journal.reset()
    with pytest.raises(ProvisioningError) as failed:
        world.sub_run(sub.provide(n, 21).provide(bool, True), unreachable)
    assert failed.value.key == key(int) and failed.value.__cause__ is boom
    assert journal.text() == "open a,close a"
    # so it is when what the run produces fails
    journal.reset()
    with pytest.raises(ProvisioningError) as extracted:
        world.sub_run(locator.get(Subcontext[str]), same)
    assert extracted.value.key == key(str) and extracted.value.__cause__ is boom
    assert journal.text() == "open b,break b,close b"
    world.close(locator)


def test_provide_returns_a_new_subcontext_and_leaves_its_receiver_unchanged(world: World) -> None:
    def text(n: int) -> str:
        return str(n)

    run = ModuleDef()
    run.make(str).using().functoid(world.provider(text))
    module = ModuleDef()
    module.make_subcontext(str).with_submodule(run).local_dependency(int)
    sub, locator = subcontext_of(world, module, EMPTY, str)
    one = sub.provide(int, 1)
    two = sub.provide(int, 2)
    assert one is not sub and two is not one
    assert world.sub_run(one, same) == "1" and world.sub_run(two, same) == "2"
    with pytest.raises(SubcontextError, match="the local dependency int is not given"):
        world.sub_run(sub, same)
    # the subcontext of the locator is the one without values
    assert locator.get(Subcontext[str]) is sub
    world.close(locator)


# Go: TestSubcontextsNest.
def test_subcontexts_nest(world: World) -> None:
    # request > transaction; the inner run sees the components and the local dependencies of
    # the outer run
    class Tx:
        def __init__(self, request: str, user: str, db: str) -> None:
            self.text = f"{request}/{user}/{db}"

    def user(request: str) -> str:
        return f"user-of-{request}"

    def text(tx: Tx) -> str:
        return tx.text

    def twice(tx: Subcontext[Tx]) -> list[str]:
        return [tx.produce_run(text) for _ in range(2)]

    async def twice_async(tx: Subcontext[Tx]) -> list[str]:
        return [await tx.produce_run_async(text) for _ in range(2)]

    named = world.provider(Tx)
    for param in ("request", "user", "db"):
        named = named.annotate_arg(param, param)
    transaction = ModuleDef()
    transaction.make(Tx).using().functoid(named)
    request = ModuleDef()
    request.make_subcontext(Tx).with_submodule(transaction)
    request.make(str).named("user").using().functoid(
        world.provider(user).annotate_arg("request", "request")
    )
    request.make(list[str]).using().func(twice_async if world.is_async else twice)
    module = ModuleDef()
    module.make_subcontext(list[str]).with_submodule(request).local_dependency(str, "request")
    module.make(str).named("db").using().value("db")

    outer, locator = subcontext_of(world, module, EMPTY, list[str])
    got = world.sub_run(outer.provide(DIKey.of(str, "request"), "r1"), same)
    assert got == ["r1/user-of-r1/db", "r1/user-of-r1/db"]
    # the outer locator made what both levels share, and only that
    assert locator.keys() == (s("db"), key(Subcontext[list[str]]))
    report = Injector().verify(PlannerInput([module], Roots.target(Subcontext[list[str]])))
    assert report.ok, str(report)
    world.close(locator)


def test_a_constructor_runs_a_subcontext_of_the_plan_that_is_being_executed(world: World) -> None:
    journal = Journal()

    def greeting(n: int) -> str:
        return f"hello {n}"

    def first(sub: Subcontext[str]) -> list[str]:
        return [sub.provide(int, 1).produce_run(same)]

    async def first_async(sub: Subcontext[str]) -> list[str]:
        return [await sub.provide(int, 1).produce_run_async(same)]

    run = ModuleDef()
    world.bind_res(run, journal, "session")
    run.make(str).using().functoid(world.provider(greeting).add_dependency(s("session")))
    module = ModuleDef()
    module.make_subcontext(str).with_submodule(run).local_dependency(int)
    module.make(list[str]).using().func(first_async if world.is_async else first)
    locator = world.make(module, EMPTY, list[str])
    assert locator.get(list[str]) == ["hello 1"]
    assert journal.text() == "open session,close session"
    world.close(locator)


# ---- concurrency ----


def concurrent_module() -> ModuleDef:
    run = ModuleDef()
    run.make(LocalService).using().type(LocalServiceGood)
    run.make(int).using().func(local_sum)
    module = ModuleDef()
    module.make(GlobalServiceDependency).using().type(GlobalServiceDependency)
    module.make(GlobalService).using().type(GlobalService)
    module.make_subcontext(int).with_submodule(run).local_dependency(Arg)
    return module


# Go: TestSubcontextConcurrentRuns.
def test_one_subcontext_runs_in_many_threads_at_once() -> None:
    sub, locator = subcontext_of(SyncWorld(), concurrent_module(), EMPTY, int)
    problems: list[BaseException] = []

    def work(runner: int) -> None:
        try:
            for run in range(RUNS):
                arg = runner * RUNS + run
                assert sub.provide(Arg, Arg(arg)).produce_run(same) == arg + 42 + 88 + 99
        except BaseException as problem:
            problems.append(problem)

    threads = [threading.Thread(target=work, args=(runner,)) for runner in range(RUNNERS)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert problems == []
    locator.close()


def test_one_subcontext_runs_in_many_tasks_at_once() -> None:
    journal = Journal()

    async def session(arg: Arg) -> str:
        journal.add(f"open {arg.value}")
        await asyncio.sleep(0)
        return f"session {arg.value}"

    async def release(value: str) -> None:
        await asyncio.sleep(0)
        journal.add(f"close {value}")

    async def later(value: str) -> str:
        await asyncio.sleep(0)
        return value

    run = ModuleDef()
    run.make(str).using().from_resource(Lifecycle.make(session, release))
    module = ModuleDef()
    module.make_subcontext(str).with_submodule(run).local_dependency(Arg)
    injector = Injector()
    plan = injector.plan(PlannerInput([module]))
    # the subcontext itself needs no event loop to be made; its runs do
    assert not plan.is_async

    async def scenario() -> None:
        with injector.produce(plan) as locator:
            sub = locator.get(Subcontext[str])
            got = await asyncio.gather(
                *(sub.provide(Arg, Arg(n)).produce_run_async(later) for n in range(RUNNERS))
            )
            assert got == [f"session {n}" for n in range(RUNNERS)]

    asyncio.run(scenario())
    # the runs overlapped, and every one released its own
    opened = [event for event in journal.events if event.startswith("open ")]
    assert journal.events[:RUNNERS] == opened and len(journal.events) == 2 * RUNNERS
    assert sorted(journal.events[RUNNERS:]) == sorted(f"close session {n}" for n in range(RUNNERS))


# ---- without an event loop ----


def test_a_synchronous_run_refuses_what_needs_an_event_loop() -> None:
    journal = Journal()

    async def later() -> str:
        raise AssertionError("an asynchronous provider ran without an event loop")

    async def consume(value: int) -> int:
        raise AssertionError(f"an asynchronous function ran without an event loop, with {value}")

    def opened() -> int:
        journal.add("open")
        return 1

    asynchronous = ModuleDef()
    asynchronous.make(str).using().func(later)
    plain = ModuleDef()
    plain.make(int).using().from_resource(
        Lifecycle.make(opened, lambda value: journal.add(f"close {value}"))
    )
    module = ModuleDef()
    module.make_subcontext(str).with_submodule(asynchronous)
    module.make_subcontext(int).with_submodule(plain)
    with Injector().produce(Injector().plan(PlannerInput([module]))) as locator:
        needs_loop = locator.get(Subcontext[str])
        message = "the plan needs an event loop: making str is asynchronous"
        with pytest.raises(DistageError, match=message):
            needs_loop.produce_run(same)
        with pytest.raises(DistageError, match=message), needs_loop.produce():
            raise AssertionError("the run started")
        # a function that must be awaited is refused before the run starts
        with pytest.raises(DistageError) as refused:
            locator.get(Subcontext[int]).produce_run(untyped(consume))
        assert str(refused.value).startswith("Subcontext[int]: tests.provision.test_subcontexts.")
        assert str(refused.value).endswith(
            "consume is declared with `async def`: run it with produce_run_async()"
        )
        assert journal.text() == ""
        # the asynchronous entry points take both kinds of functions and of runs
        assert asyncio.run(locator.get(Subcontext[int]).produce_run_async(same)) == 1
        assert journal.text() == "open,close 1"


def test_the_result_of_a_run_may_come_from_the_surrounding_module(world: World) -> None:
    run = ModuleDef()
    run.make(str).named("unused").using().value("unused")
    module = ModuleDef()
    module.make(int).using().value(7)
    module.make_subcontext(int).with_submodule(run)
    sub, locator = subcontext_of(world, module, EMPTY, int)
    assert world.sub_run(sub, same) == 7
    world.close(locator)


def test_a_component_of_a_run_outlives_the_run_and_is_not_in_the_outer_locator(
    world: World,
) -> None:
    run = ModuleDef()
    run.make(Session).using().functoid(world.provider(Session))
    module = ModuleDef()
    module.make_subcontext(Session).with_submodule(run).local_dependency(int)
    sub, locator = subcontext_of(world, module, EMPTY, Session)
    session = world.sub_run(sub.provide(int, 1), same)
    assert session.n == 1
    with pytest.raises(MissingInstanceError):
        locator.get(Session)
    world.close(locator)
