"""Factories: assisted injection."""

import asyncio
import logging

import pytest

from izumi.distage import (
    Activation,
    DIKey,
    DistageError,
    Factory,
    FactoryArgumentError,
    Injector,
    ModuleDef,
    PlannerInput,
    Roots,
    StepKind,
)
from tests.provision.support import EMPTY, Repo, World, key, untyped


class Database:
    made = 0

    def __init__(self) -> None:
        type(self).made += 1


class Session:
    def __init__(self, db: Database, user: str, age: int = 3) -> None:
        self.db = db
        self.user = user
        self.age = age


class Report:
    """Positional-only, keyword-only and optional parameters around an injected one."""

    def __init__(
        self, title: str, /, db: Database, note: bytes | None, *, pages: int, draft: bool = False
    ) -> None:
        self.given = (title, note, pages, draft)
        self.db = db


class Audited:
    def __init__(self, log: logging.Logger, db: Database | None, user: str) -> None:
        self.log = log
        self.db = db
        self.user = user


def module_of(*products: type[object]) -> ModuleDef:
    module = ModuleDef()
    module.make(Database).using().type(Database)
    for product in products:
        module.make(untyped(Factory)[product]).using().factory_type(product)
    return module


HEAD = "Factory[Session] of tests.provision.test_factories.Session: "
TAIL = " (assisted parameters: user, age)"


def test_the_injected_arguments_are_resolved_once_and_every_call_makes_a_new_object(
    world: World,
) -> None:
    Database.made = 0
    locator = world.make(module_of(Session), EMPTY, Factory[Session])
    assert Database.made == 1
    factory = locator.get(Factory[Session])
    first, second = factory.create("ann"), factory.create("bob", 40)
    assert first is not second and first.db is second.db is locator.get(Database)
    assert (first.user, first.age, second.user, second.age) == ("ann", 3, "bob", 40)
    assert Database.made == 1
    # what a factory makes belongs to the caller: the locator does not have it
    assert not locator.has(Session)
    world.close(locator)


def test_assisted_parameters_are_filled_by_position_and_then_by_name(world: World) -> None:
    locator = world.make(module_of(Session, Report), EMPTY, Factory[Session], Factory[Report])
    sessions = locator.get(Factory[Session])
    for made in (
        sessions.create("ann", 7),
        sessions.create("ann", age=7),
        sessions.create(user="ann", age=7),
        sessions.create(age=7, user="ann"),
    ):
        assert (made.user, made.age) == ("ann", 7)
    reports = locator.get(Factory[Report])
    db = locator.get(Database)
    # every assisted parameter can be given either way, whatever the constructor demands
    for report in (
        reports.create("t", b"n", 3, True),
        reports.create("t", b"n", pages=3, draft=True),
        reports.create(title="t", note=b"n", pages=3, draft=True),
    ):
        assert report.given == ("t", b"n", 3, True) and report.db is db
    world.close(locator)


def test_an_optional_assisted_parameter_may_be_left_out(world: World) -> None:
    locator = world.make(module_of(Session, Report), EMPTY, Factory[Session], Factory[Report])
    assert locator.get(Factory[Session]).create("ann").age == 3
    reports = locator.get(Factory[Report])
    # without a default it is None; with one, the default applies
    assert reports.create("t", pages=1).given == ("t", None, 1, False)
    assert reports.create("t", None, 1).given == ("t", None, 1, False)
    world.close(locator)


@pytest.mark.parametrize(
    ("args", "kwargs", "problems"),
    [
        ((), {}, "'user' (str) is not given"),
        ((), {"age": 1}, "'user' (str) is not given"),
        (("ann", 1, 2), {}, "3 positional arguments for 2 assisted parameters"),
        (("ann",), {"user": "bob"}, "'user' is given by position and by name"),
        (("ann",), {"name": "bob"}, "no parameter 'name'"),
        (("ann",), {"db": Database()}, "'db' is injected and cannot be given"),
        (
            (),
            {"name": "bob", "db": None},
            "no parameter 'name'; 'db' is injected and cannot be given; 'user' (str) is not given",
        ),
        (
            (1, 2, 3),
            {"age": 4},
            "3 positional arguments for 2 assisted parameters; "
            "'age' is given by position and by name",
        ),
    ],
)
def test_arguments_that_do_not_fit_are_refused_together_by_name(
    world: World, args: tuple[object, ...], kwargs: dict[str, object], problems: str
) -> None:
    locator = world.make(module_of(Session), EMPTY, Factory[Session])
    factory = locator.get(Factory[Session])
    with pytest.raises(FactoryArgumentError) as refused:
        factory.create(*args, **kwargs)
    assert str(refused.value) == HEAD + problems + TAIL
    with pytest.raises(FactoryArgumentError) as refused_async:
        asyncio.run(factory.create_async(*args, **kwargs))
    assert str(refused_async.value) == str(refused.value)
    world.close(locator)


def test_a_factory_without_assisted_parameters_says_so(world: World) -> None:
    module = ModuleDef()
    module.make(Factory[Database]).named("fresh").using().factory_type(Database)
    locator = world.make(module, EMPTY, key(Factory[Database], "fresh"))
    factory = locator.get(Factory[Database], "fresh")
    assert factory.create() is not factory.create()
    with pytest.raises(FactoryArgumentError) as refused:
        factory.create(1)
    assert str(refused.value) == (
        "Factory[Database]@fresh of tests.provision.test_factories.Database: "
        "1 positional arguments for 0 assisted parameters (assisted parameters: none)"
    )
    world.close(locator)


def test_an_asynchronous_constructor_is_awaited_by_create_async(world: World) -> None:
    async def session(db: Database, user: str) -> Session:
        await asyncio.sleep(0)
        return Session(db, user)

    def plain(db: Database, user: str) -> Session:
        return Session(db, user, 9)

    module = ModuleDef()
    module.make(Database).using().type(Database)
    module.make(Factory[Session]).using().factory_func(session)
    module.make(Factory[Session]).named("plain").using().factory_func(plain)
    plan = Injector().plan(PlannerInput([module]))
    # a factory is made at once, whatever it makes later: the plan needs no event loop for it
    assert not plan.is_async
    locator = world.produce(Injector(), plan)
    factory = locator.get(Factory[Session])
    with pytest.raises(DistageError) as refused:
        factory.create("ann")
    assert type(refused.value) is DistageError
    assert str(refused.value).startswith("Factory[Session]: tests.provision.test_factories.")
    assert str(refused.value).endswith(
        "session is declared with `async def`: make the object with "
        "`await factory.create_async(...)`"
    )
    made = asyncio.run(factory.create_async(user="ann"))
    assert made.user == "ann" and made.db is locator.get(Database)
    # create_async takes a constructor that is not asynchronous as well
    assert asyncio.run(locator.get(Factory[Session], "plain").create_async("bob")).age == 9
    world.close(locator)


# Review: E1a.
def test_a_factory_as_the_only_root_has_its_dependencies_in_the_plan(world: World) -> None:
    plan = Injector().plan(PlannerInput([module_of(Session)], Roots.target(Factory[Session])))
    assert [(step.kind, step.key) for step in plan.steps] == [
        (StepKind.MAKE, key(Database)),
        (StepKind.MAKE, key(Factory[Session])),
    ]
    locator = world.produce(Injector(), plan)
    assert locator.get(Factory[Session]).create("ann").db is locator.get(Database)
    world.close(locator)


# Review: E2.
def test_a_constructor_of_the_same_plan_uses_a_factory(world: World) -> None:
    class Registry:
        def __init__(self, sessions: Factory[Session]) -> None:
            self.admin = sessions.create("admin")

    module = module_of(Session)
    module.make(Registry).using().functoid(world.provider(Registry))
    locator = world.make(module, EMPTY, Registry)
    assert locator.get(Registry).admin.db is locator.get(Database)
    world.close(locator)


# Review: E1c.
def test_a_component_that_is_none_is_injected_as_none(world: World) -> None:
    module = ModuleDef()
    module.make(Database).using().value(untyped(None))
    module.make(Factory[Session]).using().factory_type(Session)
    module.make(Factory[Audited]).using().factory_type(Audited)
    locator = world.make(module, EMPTY, Factory[Session], Factory[Audited])
    assert locator.get(Factory[Session]).create("ann").db is None
    assert locator.get(Factory[Audited]).create("ann").db is None
    world.close(locator)


def test_an_injected_parameter_without_a_component_is_absent_and_not_assisted(
    world: World,
) -> None:
    module = ModuleDef()
    # the activation leaves the database without a binding: the optional parameter is absent
    module.make(Database).tagged(Repo.Prod).using().type(Database)
    module.make(Factory[Audited]).using().factory_type(Audited)
    locator = world.make(module, Activation(Repo.Dummy), Factory[Audited])
    factory = locator.get(Factory[Audited])
    assert factory.create("ann").db is None
    with pytest.raises(FactoryArgumentError, match="'db' is injected and cannot be given"):
        factory.create("ann", db=Database())
    world.close(locator)


def test_the_logger_of_what_a_factory_makes_is_named_after_its_constructor(world: World) -> None:
    locator = world.make(module_of(Audited), EMPTY, Factory[Audited])
    factory = locator.get(Factory[Audited])
    first, second = factory.create("ann"), factory.create(user="bob")
    assert first.log is second.log is logging.getLogger("tests.provision.test_factories.Audited")
    # a logger is not an assisted parameter
    with pytest.raises(FactoryArgumentError, match="'log' is injected and cannot be given"):
        factory.create("ann", log=logging.getLogger("mine"))
    world.close(locator)


def test_an_exception_of_the_constructor_propagates_unchanged(world: World) -> None:
    boom = StopIteration("boom")

    def broken(db: Database, user: str) -> Session:
        boom.add_note(f"for {user} in {db}")
        raise boom

    module = ModuleDef()
    module.make(Database).using().type(Database)
    module.make(Factory[Session]).using().factory_func(broken)
    locator = world.make(module, EMPTY, Factory[Session])
    with pytest.raises(StopIteration) as raised:
        locator.get(Factory[Session]).create("ann")
    assert raised.value is boom
    world.close(locator)


def test_two_factories_of_one_product_are_two_components(world: World) -> None:
    def guest(db: Database, age: int) -> Session:
        return Session(db, "guest", age)

    module = module_of(Session)
    module.make(Factory[Session]).named("guest").using().factory_func(guest)
    locator = world.make(module, EMPTY, Factory[Session], key(Factory[Session], "guest"))
    assert locator.get(DIKey.of(Factory[Session])) is locator.get(Factory[Session])
    made = locator.get(Factory[Session], "guest").create(5)
    assert (made.user, made.age) == ("guest", 5)
    with pytest.raises(FactoryArgumentError) as refused:
        locator.get(Factory[Session], "guest").create()
    assert str(refused.value) == (
        "Factory[Session]@guest of tests.provision.test_factories."
        "test_two_factories_of_one_product_are_two_components.<locals>.guest: "
        "'age' (int) is not given (assisted parameters: age)"
    )
    world.close(locator)


def test_an_assisted_parameter_may_have_any_name(world: World) -> None:
    def named(self: str, args: int, kwargs: bytes) -> str:
        return f"{self} {args} {kwargs!r}"

    module = ModuleDef()
    module.make(Factory[str]).using().factory_func(named)
    locator = world.make(module, EMPTY, Factory[str])
    assert locator.get(Factory[str]).create(self="s", args=1, kwargs=b"k") == "s 1 b'k'"
    world.close(locator)


def test_the_arguments_are_validated_before_an_asynchronous_constructor_is_refused(
    world: World,
) -> None:
    async def session(db: Database, user: str) -> Session:
        return Session(db, user)

    module = ModuleDef()
    module.make(Database).using().type(Database)
    module.make(Factory[Session]).using().factory_func(session)
    locator = world.make(module, EMPTY, Factory[Session])
    factory = locator.get(Factory[Session])
    for args, kwargs, problem in (
        ((), {}, "'user' (str) is not given"),
        (("ann", "bob"), {}, "2 positional arguments for 1 assisted parameters"),
        (("ann",), {"name": "bob"}, "no parameter 'name'"),
    ):
        # the same refusal from both entry points
        with pytest.raises(FactoryArgumentError) as refused:
            factory.create(*args, **kwargs)
        with pytest.raises(FactoryArgumentError) as refused_async:
            asyncio.run(factory.create_async(*args, **kwargs))
        assert str(refused.value) == str(refused_async.value)
        assert f": {problem} (assisted parameters: user)" in str(refused.value)
    # with arguments that fit, the synchronous entry point says what it cannot do
    with pytest.raises(DistageError, match="is declared with `async def`") as unsupported:
        factory.create("ann")
    assert type(unsupported.value) is DistageError
    world.close(locator)
