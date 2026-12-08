"""
The execution of plans: the tests of Gore's produce_test.go, each on the calling thread and in an
event loop.
"""

import sys
import threading

import pytest

from izumi.distage import (
    Activation,
    Functoid,
    Injector,
    IssueKind,
    Lifecycle,
    LocatorClosedError,
    MissingInstanceError,
    ModuleDef,
    PlannerInput,
    PlanningError,
    ProvisioningError,
    ReleaseError,
    Roots,
)
from tests.provision.support import (
    DSN,
    EMPTY,
    BadMessage,
    Halt,
    Journal,
    Logger,
    PgRepo,
    Repo,
    Repository,
    Service,
    SyncWorld,
    World,
    here,
    key,
    s,
    untyped,
)

# The threads of the test of concurrent use, and what each of them repeats.
THREADS = 8
ROUNDS = 25
# The length of the chain that must be produced without deep recursion, and the recursion limit
# of an interpreter that nobody configured.
CHAIN = 3_000
DEFAULT_RECURSION_LIMIT = 1_000


def unneeded() -> int:
    raise AssertionError("a component that no root needs was made")


def nothing() -> int:
    return 0


def needing(*deps: str) -> Functoid[int]:
    """A functoid that makes nothing of interest after the named string components."""
    return Functoid.of(nothing).add_dependency(*(s(dep) for dep in deps))


# ---- producing and reading ----


# Go: TestProduce.
def test_a_plan_is_executed_into_a_locator_and_every_execution_makes_its_own_components(
    world: World,
) -> None:
    made: list[PgRepo] = []

    def repository(dsn: DSN) -> PgRepo:
        made.append(PgRepo(dsn))
        return made[-1]

    module = ModuleDef()
    module.make(Repository).tagged(Repo.Prod).using().functoid(world.provider(repository))
    module.make(DSN).using().value(DSN("pg"))
    module.make(Logger).named("root").using().value(Logger("log"))
    module.make(Service).using().functoid(world.provider(Service).annotate_arg("log", "root"))
    module.make(int).using().func(unneeded)
    injector = Injector()
    locator = world.make(module, Activation(Repo.Prod), Service, injector=injector)

    service = locator.get(Service)
    repo = locator.get(Repository)
    assert service.repo is repo and repo.get(7) == "pg/7" and service.log.prefix == "log"
    assert len(made) == 1
    assert locator.get(Logger, "root") is service.log
    assert locator.get(key(Logger, "root")) is service.log
    assert locator.find(DSN) == "pg" and locator.has(DSN)
    assert locator.keys() == (key(DSN), key(Repository), key(Logger, "root"), key(Service))
    assert locator.parent is None and len(locator.plan.steps) == 4 and not locator.closed
    # what no root needed does not exist
    with pytest.raises(MissingInstanceError, match="no instance of int") as missing:
        locator.get(int)
    assert missing.value.key == key(int)
    assert locator.find(int) is None and not locator.has(int)
    # the unnamed key is another key
    with pytest.raises(MissingInstanceError):
        locator.get(Logger)

    # every execution of a plan makes its own components
    again = world.produce(injector, locator.plan)
    assert again.get(Service) is not service and len(made) == 2
    world.close(locator)
    assert locator.closed
    with pytest.raises(LocatorClosedError):
        locator.get(Service)
    assert not locator.has(DSN)
    assert again.get(Service).repo.get(1) == "pg/1", "closing one locator affected another"
    world.close(again)


# Go: TestNilComponents.
def test_a_component_that_is_none_is_a_component(world: World) -> None:
    def describe(repo: Repository, log: Logger, every: set[Repository], maybe: DSN | None) -> str:
        return f"{repo is None} {log is None} {len(every)} {None in every} {maybe is None}"

    def no_logger() -> Logger:
        absent: Logger = untyped(None)
        return absent

    module = ModuleDef()
    module.make(Repository).using().value(untyped(None))
    module.make(Logger).using().functoid(world.provider(no_logger))
    module.make(DSN).using().value(untyped(None))
    module.many(Repository).add_value(untyped(None)).add_value(PgRepo(DSN("x")))
    module.make(str).using().functoid(world.provider(describe))
    locator = world.make(module, EMPTY, str)
    assert locator.get(str) == "True True 2 True True"
    for tpe in (Repository, Logger, DSN):
        assert locator.has(tpe) and locator.get(tpe) is None and locator.find(tpe) is None
    assert world.run_in(locator, describe) == "True True 2 True True"
    world.close(locator)


# Go: TestSetsAndModificationsAreProduced.
def test_sets_and_modifications_are_produced(world: World) -> None:
    def wrapped(k: str) -> str:
        return f"<{k}>"

    def one(component: str) -> str:
        return component + "1"

    def extra(component: str, more: str) -> str:
        return component + more

    def never(component: str) -> str:
        return component + "X"

    def three(component: str) -> str:
        return component + "3"

    module = ModuleDef()
    members = module.many(str).named("set")
    members.add_value("a").add_value("b").tagged(Repo.Prod).add_value("c").tagged(Repo.Dummy)
    members.add_functoid(world.provider(wrapped).annotate_arg("k", "k"))
    module.many(str).named("empty")
    module.make(str).named("k").using().value("k")
    module.modify(str).named("k").by(world.provider(one))
    module.modify(str).named("k").tagged(Repo.Prod).by(
        Functoid.of_modifier(extra, s("k")).annotate_arg("more", "extra")
    )
    module.modify(str).named("k").tagged(Repo.Dummy).by(never)
    module.modify(str).named("k").by(three)
    module.make(str).named("extra").using().value("2")
    locator = world.make(
        module, Activation(Repo.Prod), key(set[str], "set"), key(set[str], "empty")
    )
    # the element sees the modified component
    assert locator.get(set[str], "set") == {"a", "b", "<k123>"}
    empty = locator.get(set[str], "empty")
    assert empty == set() and isinstance(empty, set)
    assert locator.get(str, "k") == "k123"
    world.close(locator)


# ---- releasing ----


# Go: TestResourcesAreReleasedInReverseOrder.
def test_resources_are_released_in_the_reverse_order_of_acquisition(world: World) -> None:
    journal = Journal()

    def wrap(component: str) -> str:
        journal.add(f"wrap {component}")
        return component + "'"

    module = ModuleDef()
    world.bind_res(module, journal, "a")
    world.bind_res(module, journal, "b", "a")
    world.bind_res(module, journal, "c")
    module.make(str).named("plain").using().value("p")
    world.bind_res(module, journal, "e")
    module.many(str).named("set").ref(str, "e")
    module.make(int).using().functoid(
        needing("c", "b", "plain").add_dependency(key(set[str], "set"))
    )
    module.modify(str).named("b").by(world.provider(wrap))
    world.bind_res(module, journal, "unused")
    locator = world.make(module, EMPTY, int)
    assert journal.text() == "open a,open b,wrap b,open c,open e"
    assert locator.get(str, "b") == "b'" and locator.get(set[str], "set") == {"e"}
    journal.reset()
    world.close(locator)
    # what a modification changed is released as it was acquired
    assert journal.text() == "close e,close c,close b,close a"
    # closing again does nothing
    world.close(locator)
    assert journal.text() == "close e,close c,close b,close a"


# Go: TestEveryReleaseRunsAndFailuresAreReported.
def test_every_release_runs_and_the_failures_are_reported_together(world: World) -> None:
    journal = Journal()
    boom = RuntimeError("boom")
    bang = KeyError("bang")

    def failing(name: str, failure: Exception) -> Lifecycle[str]:
        def release(value: str) -> None:
            journal.add(f"close {value}")
            raise failure

        return world.resource(lambda: name, release)

    module = ModuleDef()
    world.bind_res(module, journal, "first")
    module.make(str).named("fails").using().from_resource(failing("fails", boom))
    module.make(str).named("breaks").using().from_resource(failing("breaks", bang))
    world.bind_res(module, journal, "last")
    module.make(int).using().functoid(needing("first", "fails", "breaks", "last"))
    locator = world.make(module, EMPTY, int)
    journal.reset()
    with pytest.raises(ReleaseError) as raised:
        world.close(locator)
    assert journal.text() == "close last,close breaks,close fails,close first"
    cleanup = raised.value
    assert cleanup.exceptions == (bang, boom)
    assert bang.__notes__ == ["raised by the release of str@breaks"]
    assert boom.__notes__ == ["raised by the release of str@fails"]
    assert cleanup.message == (
        "release of str@breaks: KeyError: 'bang'; release of str@fails: RuntimeError: boom"
    )
    assert locator.closed
    # the locator is closed: nothing is released a second time
    world.close(locator)
    assert journal.text() == "close last,close breaks,close fails,close first"


# ---- failures ----


def failing_module(world: World, journal: Journal, fail: Functoid[str]) -> ModuleDef:
    """a, then b, then the failing component, then c; the root needs b and c."""
    module = ModuleDef()
    world.bind_res(module, journal, "a")
    world.bind_res(module, journal, "b", "a")
    module.make(str).named("fail").using().functoid(fail)
    world.bind_res(module, journal, "c", "fail")
    module.make(int).using().functoid(needing("b", "c"))
    return module


# Go: TestAFailedConstructorReleasesWhatWasAcquired.
def test_a_failed_constructor_releases_what_was_acquired(world: World) -> None:
    journal = Journal()
    boom = RuntimeError("boom")

    def broken() -> str:
        journal.add("try")
        raise boom

    module = ModuleDef()
    world.bind_res(module, journal, "a")
    world.bind_res(module, journal, "b", "a")
    at = here(1)
    module.make(str).named("fail").using().functoid(world.provider(broken))
    world.bind_res(module, journal, "c", "fail")
    module.make(int).using().functoid(needing("b", "c"))
    plan = Injector().plan(PlannerInput([module], Roots.target(int)))
    with pytest.raises(ProvisioningError) as raised:
        world.produce(Injector(), plan)
    error = raised.value
    assert error.key == s("fail") and error.cleanup is None
    assert error.binding is not None and error.binding.origin.line == at
    assert error.binding in module.freeze().bindings
    assert error.__cause__ is boom and error.__context__ is boom
    assert journal.text() == "open a,open b,try,close b,close a"
    text = str(error)
    assert text.startswith("cannot make str@fail with tests.provision.test_produce.")
    assert "broken (provision/test_produce.py:" in text and text.endswith("): RuntimeError: boom")
    # the plan is not spent: it fails the same way again
    journal.reset()
    with pytest.raises(ProvisioningError):
        world.produce(Injector(), plan)
    assert journal.text() == "open a,open b,try,close b,close a"


def test_a_failing_cleanup_is_reported_next_to_the_failure(world: World) -> None:
    journal = Journal()
    boom = RuntimeError("boom")
    leak = OSError("leak")

    def broken() -> str:
        journal.add("try")
        raise boom

    def release(value: str) -> None:
        journal.add(f"close {value}")
        raise leak

    module = ModuleDef()
    module.make(str).named("a").using().from_resource(world.resource(lambda: "a", release))
    world.bind_res(module, journal, "b", "a")
    module.make(str).named("fail").using().functoid(world.provider(broken))
    world.bind_res(module, journal, "c", "fail")
    module.make(int).using().functoid(needing("b", "c"))
    plan = Injector().plan(PlannerInput([module], Roots.target(int)))
    with pytest.raises(ProvisioningError) as raised:
        world.produce(Injector(), plan)
    error = raised.value
    assert error.key == s("fail") and error.__cause__ is boom
    assert isinstance(error.cleanup, ReleaseError) and error.cleanup.exceptions == (leak,)
    assert leak.__notes__ == ["raised by the release of str@a"]
    assert journal.text() == "open b,try,close b,close a"
    assert str(error).endswith(
        "): RuntimeError: boom; releasing what had been acquired also failed: "
        "release of str@a: OSError: leak (1 sub-exception)"
    )


# Go: TestAConstructorThatEndsTheGoroutineLeaksNothing.
@pytest.mark.parametrize("stop", [KeyboardInterrupt("stop"), SystemExit(3), Halt("halt")])
def test_a_constructor_that_interrupts_leaks_nothing_and_the_interrupt_continues(
    world: World, stop: BaseException
) -> None:
    journal = Journal()

    def interrupted() -> str:
        raise stop

    module = failing_module(world, journal, world.provider(interrupted))
    plan = Injector().plan(PlannerInput([module], Roots.target(int)))
    with pytest.raises(type(stop)) as raised:
        world.produce(Injector(), plan)
    assert raised.value is stop and not hasattr(stop, "__notes__")
    assert journal.text() == "open a,open b,close b,close a"


def test_an_interrupt_carries_a_note_when_releasing_fails_as_well(world: World) -> None:
    stop = Halt("halt")

    def interrupted() -> str:
        raise stop

    def release(value: str) -> None:
        raise OSError(f"leak of {value}")

    module = ModuleDef()
    module.make(str).named("a").using().from_resource(world.resource(lambda: "a", release))
    module.make(str).named("fail").using().functoid(
        world.provider(interrupted).add_dependency(s("a"))
    )
    plan = Injector().plan(PlannerInput([module], Roots.target(s("fail"))))
    with pytest.raises(Halt) as raised:
        world.produce(Injector(), plan)
    assert raised.value is stop
    assert stop.__notes__ == [
        "releasing what had been acquired also failed: "
        "release of str@a: OSError: leak of a (1 sub-exception)"
    ]


# ---- parent locators ----


# Go: TestInherit.
def test_an_injector_with_a_parent_locator_takes_what_the_module_does_not_bind(
    world: World,
) -> None:
    journal = Journal()
    base = ModuleDef()
    world.bind_res(base, journal, "shared")
    base.make(Logger).using().value(Logger("base"))
    parent = world.make(base, EMPTY, s("shared"), Logger)

    def root(own: str, log: Logger) -> str:
        return f"{own}/{log.prefix}"

    app = ModuleDef()
    world.bind_res(app, journal, "own", "shared")
    app.make(str).named("root").using().functoid(world.provider(root).annotate_arg("own", "own"))
    target = PlannerInput([app], Roots.target(s("root")))
    # without the parent the keys are missing, and that is known at planning
    with pytest.raises(PlanningError) as unplanned:
        Injector().plan(target)
    assert [issue.kind for issue in unplanned.value.issues] == [IssueKind.MISSING_BINDING] * 2

    injector = Injector.inherit(parent)
    plan = injector.plan(target)
    assert plan.imports() == (s("shared"), key(Logger))
    child = world.produce(injector, plan)
    assert child.get(str, "root") == "own/base"
    # the child answers for what its parent has; it made only its own
    assert child.get(str, "shared") == "shared" and child.has(Logger)
    assert child.keys() == (s("own"), s("root")) and child.parent is parent
    # a second child of the same parent is independent of the first
    sibling = world.produce(injector, plan)
    journal.reset()
    world.close(child)
    assert journal.text() == "close own"
    assert sibling.get(str, "own") == "own"
    # a binding of the module shadows the parent
    shadowing = ModuleDef()
    shadowing.include(app)
    shadowing.make(str).named("shared").using().value("local")
    shadow = world.make(shadowing, EMPTY, s("shared"), injector=injector)
    assert shadow.get(str, "shared") == "local" and shadow.plan.imports() == ()
    # a grandchild sees both

    def both(own: str, shared: str) -> int:
        return len(own + shared)

    lengths = ModuleDef()
    lengths.make(int).using().functoid(
        world.provider(both).annotate_arg("own", "own").annotate_arg("shared", "shared")
    )
    grandchild = world.make(lengths, EMPTY, int, injector=Injector(sibling))
    assert grandchild.get(int) == len("ownshared") and grandchild.parent is sibling

    # a plan cannot be produced where its imports are not available
    journal.reset()
    with pytest.raises(ProvisioningError) as lacking:
        world.produce(Injector(), plan)
    assert lacking.value.key == s("shared") and lacking.value.binding is None
    assert str(lacking.value) == (
        "cannot make str@shared: the plan imports it and the parent locator does not have it"
    )
    # nor under a parent that is closed
    for locator in (shadow, grandchild, sibling, parent):
        world.close(locator)
    journal.reset()
    with pytest.raises(LocatorClosedError, match="the parent locator is closed"):
        world.produce(injector, plan)
    assert journal.text() == ""


# ---- concurrency ----


# Go: TestConcurrentUse.
def test_one_plan_is_executed_and_one_locator_is_read_from_many_threads() -> None:
    journal = Journal()
    world = SyncWorld()
    module = ModuleDef()
    world.bind_res(module, journal, "a")
    world.bind_res(module, journal, "b", "a")
    module.make(Service).using().type(Service)
    module.make(Repository).using().value(PgRepo(DSN("pg")))
    module.make(Logger).using().value(Logger("log"))
    injector = Injector()
    target = PlannerInput([module], Roots.target(s("b"), Service))
    plan = injector.plan(target)
    shared = injector.produce(plan)
    problems: list[BaseException] = []

    def work() -> None:
        try:
            for _ in range(ROUNDS):
                # one plan, many executions, at once
                locator = injector.produce(plan)
                assert locator.get(Service).repo.get(1) == "pg/1"
                # many readers of one locator, at once
                assert shared.get(str, "b") == "b"
                locator.close()
                # planning the same module at once
                injector.plan(target)
        except BaseException as problem:
            problems.append(problem)

    def close() -> None:
        try:
            shared.find(str, "a")
        except LocatorClosedError:
            pass
        except BaseException as problem:
            problems.append(problem)
        try:
            shared.close()
        except BaseException as problem:
            problems.append(problem)

    for target_of_thread in (work, close):
        threads = [threading.Thread(target=target_of_thread) for _ in range(THREADS)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    assert problems == []
    # closing while others read: every close but one does nothing
    opened = sum(event.startswith("open ") for event in journal.events)
    closed = sum(event.startswith("close ") for event in journal.events)
    assert opened == closed == 2 * (THREADS * ROUNDS + 1)


# ---- size ----


def test_a_long_chain_is_produced_and_released_without_deep_recursion(world: World) -> None:
    journal = Journal()
    module = ModuleDef()
    world.bind_res(module, journal, "k0")
    for at in range(1, CHAIN):
        world.bind_res(module, journal, f"k{at}", f"k{at - 1}")
    assert sys.getrecursionlimit() <= DEFAULT_RECURSION_LIMIT
    locator = world.make(module, EMPTY, s(f"k{CHAIN - 1}"))
    assert len(locator.keys()) == CHAIN
    world.close(locator)
    assert journal.events[:CHAIN] == [f"open k{at}" for at in range(CHAIN)]
    assert journal.events[CHAIN:] == [f"close k{at}" for at in reversed(range(CHAIN))]


# ---- diagnostics and interruptions while a failure is handled ----


def test_a_provider_failure_whose_text_cannot_be_built_is_reported_by_its_type(
    world: World,
) -> None:
    journal = Journal()
    bad = BadMessage()

    def broken() -> str:
        raise bad

    def release(value: str) -> None:
        journal.add(f"close {value}")
        raise BadMessage

    module = ModuleDef()
    world.bind_res(module, journal, "a")
    module.make(str).named("b").using().from_resource(world.resource(lambda: "b", release, s("a")))
    module.make(str).named("fail").using().functoid(world.provider(broken).add_dependency(s("b")))
    plan = Injector().plan(PlannerInput([module], Roots.target(s("fail"))))
    with pytest.raises(ProvisioningError) as raised:
        world.produce(Injector(), plan)
    error = raised.value
    assert error.key == s("fail") and error.__cause__ is bad
    assert str(error).endswith(
        "): BadMessage; releasing what had been acquired also failed: "
        "release of str@b: BadMessage (1 sub-exception)"
    )
    # everything acquired was released all the same
    assert journal.text() == "open a,close b,close a"


def test_an_interrupt_from_a_release_after_a_failed_provider_has_that_failure_as_its_context(
    world: World,
) -> None:
    journal = Journal()
    boom = RuntimeError("boom")
    halt = Halt("halt")

    def broken() -> str:
        raise boom

    def release(value: str) -> None:
        journal.add(f"close {value}")
        raise halt

    module = ModuleDef()
    world.bind_res(module, journal, "a")
    module.make(str).named("b").using().from_resource(world.resource(lambda: "b", release, s("a")))
    module.make(str).named("fail").using().functoid(world.provider(broken).add_dependency(s("b")))
    plan = Injector().plan(PlannerInput([module], Roots.target(s("fail"))))
    with pytest.raises(Halt) as interrupted:
        world.produce(Injector(), plan)
    # the interruption replaces the failure that was being reported, and the releases went on
    assert interrupted.value is halt and halt.__context__ is boom
    assert journal.text() == "open a,close b,close a"
