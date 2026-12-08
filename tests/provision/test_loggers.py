"""Automatic loggers: a logger that nothing binds is named after whoever receives it."""

import logging
import typing

import pytest

from izumi.distage import (
    Activation,
    Injector,
    Lifecycle,
    ModuleDef,
    PlannerInput,
    Roots,
    Subcontext,
)
from tests.provision.support import EMPTY, Repo, World, s

HERE = "tests.provision.test_loggers"


class Repository:
    log: logging.Logger


class PgRepository(Repository):
    def __init__(self, log: logging.Logger) -> None:
        self.log = log


class Service:
    def __init__(self, repository: Repository, log: logging.Logger) -> None:
        self.repository = repository
        self.log = log


def make_repository(log: logging.Logger) -> Repository:
    return PgRepository(log)


def name_of(log: logging.Logger) -> str:
    return log.name


def app_module(world: World) -> ModuleDef:
    module = ModuleDef()
    module.make(Repository).using().functoid(world.provider(PgRepository))
    module.make(Service).using().functoid(world.provider(Service))
    return module


# Review: D1.
def test_a_logger_is_named_after_the_class_that_receives_it_not_after_its_key(world: World) -> None:
    locator = world.make(app_module(world), EMPTY, Service)
    service = locator.get(Service)
    # bound as the interface Repository, the class PgRepository logs as itself
    assert service.repository.log is logging.getLogger(f"{HERE}.PgRepository")
    assert service.log is logging.getLogger(f"{HERE}.Service")
    world.close(locator)


def test_a_logger_is_named_after_the_function_that_receives_it(world: World) -> None:
    def touched(component: Repository, log: logging.Logger) -> Repository:
        component.log = log
        return component

    def resource(log: logging.Logger) -> str:
        return log.name

    def release(name: str) -> None:
        assert name.endswith(".<locals>.resource")

    module = ModuleDef()
    module.make(Repository).using().functoid(world.provider(make_repository))
    module.make(str).named("r").using().from_resource(world.resource(resource, release))
    module.many(str).add_functoid(world.provider(name_of))
    locator = world.make(module, EMPTY, Repository, s("r"), set[str])
    assert locator.get(Repository).log.name == f"{HERE}.make_repository"
    assert locator.get(str, "r").endswith(".<locals>.resource")
    assert locator.get(set[str]) == {f"{HERE}.name_of"}
    world.close(locator)

    modified = ModuleDef()
    modified.make(Repository).using().value(Repository())
    modified.modify(Repository).by(world.provider(touched))
    locator = world.make(modified, EMPTY, Repository)
    assert locator.get(Repository).log.name.endswith(".<locals>.touched")
    world.close(locator)


# Review: C10, D2.
def test_an_automatic_logger_is_no_component_of_the_locator(world: World) -> None:
    locator = world.make(app_module(world), EMPTY, Service)
    assert not locator.has(logging.Logger) and locator.find(logging.Logger) is None
    made = locator.keys()
    assert all(made_key.tpe is not logging.Logger for made_key in made)
    world.close(locator)


def test_an_explicit_binding_of_the_logger_wins(world: World) -> None:
    mine = logging.getLogger("mine")
    module = app_module(world)
    module.make(logging.Logger).using().value(mine)
    locator = world.make(module, EMPTY, Service)
    service = locator.get(Service)
    assert service.log is mine and service.repository.log is mine
    assert locator.get(logging.Logger) is mine
    assert world.run_in(locator, name_of) == "mine"
    world.close(locator)


def test_a_logger_of_the_parent_locator_wins(world: World) -> None:
    mine = logging.getLogger("parent")
    base = ModuleDef()
    base.make(logging.Logger).using().value(mine)
    parent = world.make(base, EMPTY, logging.Logger)
    child = world.make(app_module(world), EMPTY, Service, injector=Injector(parent))
    assert child.get(Service).log is mine and child.plan.imports() != ()
    world.close(child)
    world.close(parent)


def test_a_named_logger_is_an_ordinary_dependency(world: World) -> None:
    def audited(log: logging.Logger) -> str:
        return log.name

    module = ModuleDef()
    module.make(logging.Logger).named("audit").using().value(logging.getLogger("audit"))
    module.make(str).using().functoid(world.provider(audited).annotate_arg("log", "audit"))
    module.make(str).named("auto").using().functoid(world.provider(audited))
    locator = world.make(module, EMPTY, str, s("auto"))
    assert locator.get(str) == "audit"
    # the named binding does not serve the unnamed parameter
    assert locator.get(str, "auto").endswith(".<locals>.audited")
    world.close(locator)


def test_run_names_the_logger_after_the_function(world: World) -> None:
    locator = world.make(app_module(world), EMPTY, Service)
    assert world.run_in(locator, name_of) == f"{HERE}.name_of"

    def optional(log: logging.Logger | None = None) -> str:
        return "none" if log is None else log.name

    # also for a parameter that could be left out
    assert world.run_in(locator, optional).endswith(".<locals>.optional")
    world.close(locator)
    assert world.produce_run(Injector(), PlannerInput([app_module(world)]), name_of) == (
        f"{HERE}.name_of"
    )


def test_a_logger_that_the_activation_leaves_without_a_binding(world: World) -> None:
    def optional(log: logging.Logger | None = None) -> str:
        return "none" if log is None else log.name

    module = ModuleDef()
    module.make(logging.Logger).tagged(Repo.Prod).using().value(logging.getLogger("prod"))
    module.make(str).using().functoid(world.provider(optional))
    target = PlannerInput([module], Roots.target(str))
    prod = world.produce(Injector(), Injector().plan(target.with_activation(Activation(Repo.Prod))))
    assert prod.get(str) == "prod"
    world.close(prod)
    # A binding exists, so the logger is a dependency; under this activation it has no
    # component, and the optional parameter is absent like any other.
    dummy = world.produce(
        Injector(), Injector().plan(target.with_activation(Activation(Repo.Dummy)))
    )
    assert dummy.get(str) == "none"
    world.close(dummy)


def test_a_resource_names_its_logger_after_what_acquires_it() -> None:
    class Connection:
        def __init__(self, log: logging.Logger) -> None:
            self.log = log

        def __enter__(self) -> typing.Self:
            return self

        def __exit__(self, *failure: object) -> None:
            self.log = logging.getLogger("closed")

    module = ModuleDef()
    module.make(Connection).using().from_resource(Lifecycle.from_context_manager(Connection))
    with Injector().produce(Injector().plan(PlannerInput([module]))) as locator:
        connection = locator.get(Connection)
        assert connection.log.name.endswith(".<locals>.Connection")
    assert connection.log.name == "closed"


@pytest.mark.parametrize("named", [False, True])
def test_the_logger_of_a_run_of_a_subcontext(world: World, named: bool) -> None:
    def handler(log: logging.Logger) -> str:
        return log.name

    run = ModuleDef()
    run.make(str).using().functoid(world.provider(handler))
    module = ModuleDef()
    module.make_subcontext(str).with_submodule(run)
    if named:
        module.make(logging.Logger).using().value(logging.getLogger("outer"))
    locator = world.make(module, EMPTY, Subcontext[str])
    got = world.sub_run(locator.get(Subcontext[str]), str)
    assert got == "outer" if named else got.endswith(".<locals>.handler")
    world.close(locator)
