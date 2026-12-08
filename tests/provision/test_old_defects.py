"""
The defects of the provisioning of version 0.1.8, as tests: each case is named after its
identifier in the review of that version.
"""

import asyncio
import logging
from typing import Annotated

import pytest

from izumi.distage import (
    Activation,
    DistageError,
    Factory,
    Functoid,
    Id,
    Injector,
    Lifecycle,
    MissingInstanceError,
    ModuleDef,
    PlannerInput,
    ProvisioningError,
    ReleaseError,
    Roots,
    Subcontext,
    SubcontextError,
)
from tests.provision.support import EMPTY, Journal, Mode, SyncWorld, key, s, untyped

WORLD = SyncWorld()


def resources(journal: Journal) -> ModuleDef:
    module = ModuleDef()
    WORLD.bind_res(module, journal, "a")
    WORLD.bind_res(module, journal, "b", "a")
    return module


# ---- §4.3: resources and provisioning ----


def test_c1a_what_produce_acquired_can_be_released() -> None:
    journal = Journal()
    locator = WORLD.make(resources(journal), EMPTY, s("b"))
    assert journal.text() == "open a,open b"
    locator.close()
    assert journal.text() == "open a,open b,close b,close a"


def test_c1b_two_runs_on_one_locator_acquire_once_and_release_once() -> None:
    journal = Journal()

    def use(b: Annotated[str, Id("b")]) -> None:
        journal.add(f"use {b}")

    plan = Injector().plan(PlannerInput([resources(journal)], Roots.target(s("b"))))
    with Injector().produce(plan) as locator:
        locator.run(use)
        locator.run(use)
    assert journal.text() == "open a,open b,use b,use b,close b,close a"


def test_c2_a_failure_while_producing_releases_what_was_acquired() -> None:
    journal = Journal()

    def broken(b: str) -> int:
        raise RuntimeError(f"boom after {b}")

    module = resources(journal)
    module.make(int).using().functoid(WORLD.provider(broken).annotate_arg("b", "b"))
    with pytest.raises(ProvisioningError, match="RuntimeError: boom after b"):
        Injector().produce(Injector().plan(PlannerInput([module], Roots.target(int))))
    assert journal.text() == "open a,open b,close b,close a"


def test_c6_a_failure_while_producing_asynchronously_releases_what_was_acquired() -> None:
    journal = Journal()

    async def broken(b: str) -> int:
        await asyncio.sleep(0)
        raise RuntimeError(f"boom after {b}")

    async def opened() -> str:
        journal.add("open c")
        return "c"

    async def close(value: str) -> None:
        await asyncio.sleep(0)
        journal.add(f"close {value}")

    module = resources(journal)
    module.make(str).named("c").using().from_resource(Lifecycle.make(opened, close))
    module.make(int).using().functoid(
        Functoid.of(broken).annotate_arg("b", "b").add_dependency(s("c"))
    )
    plan = Injector().plan(PlannerInput([module], Roots.target(int)))
    with pytest.raises(ProvisioningError, match="RuntimeError: boom after b"):
        asyncio.run(Injector().produce_async(plan))
    assert journal.text() == "open a,open b,open c,close c,close b,close a"


def test_c3_a_failing_release_is_reported() -> None:
    def release(value: str) -> None:
        raise OSError(f"cannot release {value}")

    module = ModuleDef()
    module.make(str).using().from_resource(Lifecycle.make(lambda: "x", release))
    locator = Injector().produce(Injector().plan(PlannerInput([module])))
    with pytest.raises(ReleaseError) as raised:
        locator.close()
    (failure,) = raised.value.exceptions
    assert isinstance(failure, OSError) and str(failure) == "cannot release x"
    assert failure.__notes__ == ["raised by the release of str"]


def test_c4_the_synchronous_producer_refuses_asynchronous_providers() -> None:
    async def later() -> int:
        return 1

    module = ModuleDef()
    module.make(int).using().func(later)
    plan = Injector().plan(PlannerInput([module]))
    # no coroutine object becomes a component, and none is left unawaited
    with pytest.raises(DistageError, match=r"Execute it with produce_async\(\)"):
        Injector().produce(plan)
    assert asyncio.run(Injector().produce_async(plan)).get(int) == 1


class Repository:
    def __init__(self, log: logging.Logger) -> None:
        self.log = log


class PgRepository(Repository):
    pass


class Service:
    def __init__(self, repository: Repository, log: logging.Logger) -> None:
        self.repository = repository
        self.log = log


def logging_module() -> ModuleDef:
    module = ModuleDef()
    module.make(Repository).using().type(PgRepository)
    module.make(Service).using().type(Service)
    return module


def test_c10_an_injected_logger_belongs_to_its_consumer() -> None:
    with Injector().produce(Injector().plan(PlannerInput([logging_module()]))) as locator:
        service = locator.get(Service)
        assert service.log is not service.repository.log
        # the locator has no logger of its own to hand to whoever asks first
        with pytest.raises(MissingInstanceError):
            locator.get(logging.Logger)
        assert not locator.has(logging.Logger)


def test_d1_the_logger_is_named_after_the_class_that_receives_it() -> None:
    with Injector().produce(Injector().plan(PlannerInput([logging_module()]))) as locator:
        repository = locator.get(Repository)
        # PgRepository bound as Repository logs as PgRepository
        assert repository.log.name == "tests.provision.test_old_defects.PgRepository"


def test_d2_has_get_and_find_agree_about_a_logger_that_nothing_binds() -> None:
    with Injector().produce(Injector().plan(PlannerInput([logging_module()]))) as locator:
        assert not locator.has(logging.Logger)
        assert not locator.has(key(logging.Logger))
        assert locator.find(logging.Logger) is None
        with pytest.raises(MissingInstanceError):
            locator.get(logging.Logger)


# ---- §4.4: sets, factories, subcontexts ----


class Plugin:
    def __init__(self, name: str) -> None:
        self.name = name


def test_g1_an_unhashable_element_gives_an_error_that_names_the_set() -> None:
    module = ModuleDef()
    module.many(list[int]).add_value([1])
    with pytest.raises(ProvisioningError, match=r"cannot make set\[list\[int\]\]") as raised:
        Injector().produce(Injector().plan(PlannerInput([module])))
    assert raised.value.key == key(set[list[int]])


def test_g2_elements_from_two_modules_are_all_in_the_set() -> None:
    first = ModuleDef()
    first.many(Plugin).add_value(Plugin("first"))
    second = ModuleDef()
    second.many(Plugin).add_value(Plugin("second"))
    with Injector().produce(Injector().plan(PlannerInput([first, second]))) as locator:
        assert sorted(plugin.name for plugin in locator.get(set[Plugin])) == ["first", "second"]


def test_g2b_an_element_is_not_a_key_of_its_own() -> None:
    module = ModuleDef()
    module.many(Plugin).add_value(Plugin("only"))
    with Injector().produce(Injector().plan(PlannerInput([module]))) as locator:
        assert locator.keys() == (key(set[Plugin]),)
        assert not locator.has(Plugin) and not locator.has(Plugin, "set-element-0")


def test_g4_a_weak_reference_is_kept_when_something_else_needs_the_component() -> None:
    class Consumer:
        def __init__(self, plugin: Plugin) -> None:
            self.plugin = plugin

    module = ModuleDef()
    module.make(Plugin).using().value(Plugin("weak"))
    module.make(Consumer).using().type(Consumer)
    module.many(Plugin).weak(Plugin)
    injector = Injector()
    # an ordinary dependency keeps it, not only another reference of a set
    kept = injector.plan(PlannerInput([module], Roots.target(set[Plugin], Consumer)))
    with injector.produce(kept) as locator:
        assert locator.get(set[Plugin]) == {locator.get(Consumer).plugin}
    dropped = injector.plan(PlannerInput([module], Roots.target(set[Plugin])))
    with injector.produce(dropped) as locator:
        assert locator.get(set[Plugin]) == set()


class Session:
    def __init__(self, plugin: Plugin, user: str) -> None:
        self.plugin = plugin
        self.user = user


def test_e1a_a_factory_works_as_the_only_root() -> None:
    module = ModuleDef()
    module.make(Plugin).using().value(Plugin("p"))
    module.make(Factory[Session]).using().factory_type(Session)
    plan = Injector().plan(PlannerInput([module], Roots.target(Factory[Session])))
    with Injector().produce(plan) as locator:
        # its dependency is in the plan and is not demanded from the caller
        session = locator.get(Factory[Session]).create("ann")
        assert session.plugin is locator.get(Plugin) and session.user == "ann"


def test_e1c_a_component_that_is_none_is_not_missing() -> None:
    module = ModuleDef()
    module.make(Plugin).using().value(untyped(None))
    module.make(Factory[Session]).using().factory_type(Session)
    with Injector().produce(Injector().plan(PlannerInput([module]))) as locator:
        assert locator.get(Factory[Session]).create(user="ann").plugin is None


def test_f2_two_subcontexts_are_two_components() -> None:
    numbers = ModuleDef()
    numbers.make(int).using().value(1)
    texts = ModuleDef()
    texts.make(str).using().value("one")
    module = ModuleDef()
    module.make_subcontext(int).with_submodule(numbers)
    module.make_subcontext(str).with_submodule(texts)
    module.make_subcontext(str).named("other").with_submodule(texts)
    with Injector().produce(Injector().plan(PlannerInput([module]))) as locator:
        assert len(locator.keys()) == 3
        assert locator.get(Subcontext[int]).produce_run(lambda made: made) == 1
        assert locator.get(Subcontext[str]).produce_run(lambda made: made) == "one"
        assert locator.get(Subcontext[str], "other") is not locator.get(Subcontext[str])


def test_f3_the_bindings_inside_a_subcontext_follow_the_activation() -> None:
    run = ModuleDef()
    run.make(str).tagged(Mode.Prod).using().value("prod")
    run.make(str).tagged(Mode.Test).using().value("test")
    module = ModuleDef()
    module.make_subcontext(str).with_submodule(run)
    for mode, expected in ((Mode.Prod, "prod"), (Mode.Test, "test")):
        plan = Injector().plan(PlannerInput([module], Roots.everything(), Activation(mode)))
        with Injector().produce(plan) as locator:
            assert locator.get(Subcontext[str]).produce_run(lambda made: made) == expected


def test_f5_a_run_releases_its_resources() -> None:
    journal = Journal()
    run = ModuleDef()
    WORLD.bind_res(run, journal, "session")
    run.make(int).using().functoid(WORLD.provider(lambda: 1).add_dependency(s("session")))
    module = ModuleDef()
    module.make_subcontext(int).with_submodule(run)
    with Injector().produce(Injector().plan(PlannerInput([module]))) as locator:
        for _ in range(2):
            locator.get(Subcontext[int]).produce_run(lambda made: journal.add(f"use {made}"))
        assert journal.text() == "open session,use 1,close session,open session,use 1,close session"


def test_f7_a_value_is_given_for_a_declared_key_and_no_other() -> None:
    class Request:
        pass

    class UploadRequest(Request):
        pass

    def path(request: Request) -> str:
        return type(request).__name__

    run = ModuleDef()
    run.make(str).using().func(path)
    module = ModuleDef()
    module.make_subcontext(str).with_submodule(run).local_dependency(Request)
    with Injector().produce(Injector().plan(PlannerInput([module]))) as locator:
        sub = locator.get(Subcontext[str])
        # the value goes to the declared key, whatever its own class is
        assert sub.provide(Request, UploadRequest()).produce_run(lambda made: made) == (
            "UploadRequest"
        )
        with pytest.raises(SubcontextError, match="UploadRequest is not declared"):
            sub.provide(UploadRequest, UploadRequest())
        with pytest.raises(SubcontextError, match="int is not declared as a local dependency"):
            sub.provide(int, 1)


# ---- §4.2: what `run` passes ----


def test_b8b_run_passes_each_argument_to_its_parameter() -> None:
    def describe(x: float | None, text: str, n: int = 0) -> tuple[float | None, str, int]:
        return (x, text, n)

    module = ModuleDef()
    module.make(str).using().value("text")
    with Injector().produce(Injector().plan(PlannerInput([module]))) as locator:
        # the skipped optional parameter does not shift the string into `x`
        assert locator.run(describe) == (None, "text", 0)


def test_b8c_there_is_one_rule_for_parameters_with_defaults() -> None:
    class Holder:
        def __init__(self, text: str = "default") -> None:
            self.text = text

    def held(text: str = "default") -> str:
        return text

    module = ModuleDef()
    module.make(str).using().value("injected")
    module.make(Holder).using().type(Holder)
    with Injector().produce(Injector().plan(PlannerInput([module]))) as locator:
        # injected by the constructor and by run alike
        assert locator.get(Holder).text == locator.run(held) == "injected"


def test_c11_run_injects_a_parameter_that_is_a_set() -> None:
    def count(plugins: set[Plugin]) -> int:
        return len(plugins)

    module = ModuleDef()
    module.many(Plugin).add_value(Plugin("a")).add_value(Plugin("b"))
    with Injector().produce(Injector().plan(PlannerInput([module]))) as locator:
        assert locator.run(count) == 2
