"""
Parameters: every kind of parameter, with and without a component, in constructors, in `run` and
in `produce_run`.
"""

import logging
import typing

import pytest

from izumi.distage import (
    Injector,
    MissingInstanceError,
    ModuleDef,
    PlannerInput,
    PlanningError,
    Roots,
)
from tests.provision import annotations_case
from tests.provision.support import EMPTY, World, key


class A:
    pass


class B:
    pass


class C:
    pass


class D:
    pass


class E:
    pass


class F:
    pass


class G:
    pass


DEFAULT_B = B()
DEFAULT_E = E()
DEFAULT_G = G()
# The spelling from before the `|` of unions, which the linter would rewrite if it were written out.
OptionalF = typing.Optional[F]  # noqa: UP045


class Target:
    """One parameter of every kind."""

    def __init__(
        self,
        a: A,
        g: G = DEFAULT_G,
        /,
        b: B = DEFAULT_B,
        *args: object,
        c: C,
        d: D | None,
        e: E = DEFAULT_E,
        f: OptionalF = None,
        **kwargs: object,
    ) -> None:
        self.given = (a, g, b, c, d, e, f)
        self.rest = (args, kwargs)


def given(
    a: A,
    g: G = DEFAULT_G,
    /,
    b: B = DEFAULT_B,
    *args: object,
    c: C,
    d: D | None,
    e: E = DEFAULT_E,
    f: OptionalF = None,
    **kwargs: object,
) -> tuple[object, ...]:
    return (a, g, b, c, d, e, f, args, kwargs)


ALL: tuple[type[object], ...] = (A, G, B, C, D, E, F)
REQUIRED: tuple[type[object], ...] = (A, C)


def bound(*types: type[object]) -> ModuleDef:
    module = ModuleDef()
    for tpe in types:
        module.make(tpe).using().value(tpe())
    return module


def test_every_kind_of_parameter_receives_its_component_when_there_is_one(world: World) -> None:
    module = bound(*ALL)
    module.make(Target).using().functoid(world.provider(Target))
    locator = world.make(module, EMPTY, Target)
    expected = tuple(locator.get(tpe) for tpe in ALL)
    target = locator.get(Target)
    assert all(got is want for got, want in zip(target.given, expected, strict=True))
    assert target.rest == ((), {})
    # a function that runs against the locator follows the same rules
    ran = world.run_in(locator, given)
    assert all(got is want for got, want in zip(ran, expected, strict=False))
    assert ran[7:] == ((), {})
    world.close(locator)
    # and so does the function of produce_run, whose parameters are the roots
    produced = world.produce_run(Injector(), PlannerInput([module], Roots.empty()), given)
    assert [type(value) for value in produced[:7]] == list(ALL)


def test_an_optional_parameter_without_a_component_is_absent(world: World) -> None:
    module = bound(*REQUIRED)
    module.make(Target).using().functoid(world.provider(Target))
    locator = world.make(module, EMPTY, Target)
    a, c = locator.get(A), locator.get(C)
    # a default applies, also to a parameter that is passed by position; without one it is None
    absent = (a, DEFAULT_G, DEFAULT_B, c, None, DEFAULT_E, None)
    target = locator.get(Target)
    assert all(got is want for got, want in zip(target.given, absent, strict=True))
    ran = world.run_in(locator, given)
    assert all(got is want for got, want in zip(ran, absent, strict=False))
    world.close(locator)
    produced = world.produce_run(Injector(), PlannerInput([module], Roots.empty()), given)
    assert produced[1:3] == (DEFAULT_G, DEFAULT_B) and produced[4:7] == (None, DEFAULT_E, None)
    assert isinstance(produced[0], A) and isinstance(produced[3], C)


def test_a_required_parameter_without_a_component_is_an_error(world: World) -> None:
    module = bound(A)
    # for a constructor and for the function of produce_run it is known at planning
    with_target = bound(A)
    with_target.make(Target).using().functoid(world.provider(Target))
    with pytest.raises(PlanningError, match="missing binding: C"):
        Injector().plan(PlannerInput([with_target], Roots.target(Target)))
    with pytest.raises(PlanningError, match="missing binding: C"):
        world.produce_run(Injector(), PlannerInput([module], Roots.empty()), given)
    # for a function that runs against a locator it is known when it runs
    locator = world.make(module, EMPTY, A)
    with pytest.raises(MissingInstanceError) as missing:
        world.run_in(locator, given)
    assert missing.value.key == key(C) and str(missing.value) == "no instance of C"
    assert missing.value.__notes__ == [
        "needed by the parameter 'c' of tests.provision.test_parameters.given"
    ]
    world.close(locator)


# Review: B8b.
def test_a_skipped_optional_parameter_does_not_shift_the_others(world: World) -> None:
    def shifted(
        missing: D | None, /, text: str, more: E | None = None, *, n: int
    ) -> tuple[object, ...]:
        return (missing, text, more, n)

    module = ModuleDef()
    module.make(str).using().value("text")
    module.make(int).using().value(7)
    locator = world.make(module, EMPTY, str, int)
    assert world.run_in(locator, shifted) == (None, "text", None, 7)
    world.close(locator)


# Review: B8c.
def test_a_parameter_with_a_default_is_injected_by_constructors_and_by_run_alike(
    world: World,
) -> None:
    def with_default(text: str = "default") -> str:
        return text

    class Holder:
        def __init__(self, text: str = "default") -> None:
            self.text = text

    module = ModuleDef()
    module.make(str).using().value("injected")
    module.make(Holder).using().functoid(world.provider(Holder))
    locator = world.make(module, EMPTY, Holder)
    assert locator.get(Holder).text == "injected"
    assert world.run_in(locator, with_default) == "injected"
    assert world.run_in(locator, Holder).text == "injected"
    world.close(locator)
    without = ModuleDef()
    without.make(Holder).using().functoid(world.provider(Holder))
    locator = world.make(without, EMPTY, Holder)
    assert locator.get(Holder).text == "default"
    assert world.run_in(locator, with_default) == "default"
    world.close(locator)


# Review: C11.
def test_run_injects_a_set(world: World) -> None:
    def joined(texts: set[str], prefix: str) -> str:
        return prefix + ",".join(sorted(texts))

    module = ModuleDef()
    module.many(str).add_value("a").add_value("b")
    module.make(str).using().value(">")
    locator = world.make(module, EMPTY, set[str], str)
    assert world.run_in(locator, joined) == ">a,b"
    world.close(locator)
    assert world.produce_run(Injector(), PlannerInput([module], Roots.empty()), joined) == ">a,b"


# Review: B10.
def test_a_module_compiled_with_string_annotations_works_end_to_end(world: World) -> None:
    case = annotations_case
    module = case.app_module()
    assert Injector().verify(PlannerInput([module], Roots.target(case.App))).ok
    locator = world.make(module, EMPTY, case.App)
    app = locator.get(case.App)
    connection = locator.get(case.Connection)
    assert app.service.connection is connection and connection.url == app.url == "db://x"
    assert [plugin.service for plugin in app.plugins] == [app.service]
    assert app.log is logging.getLogger("tests.provision.annotations_case.App")
    # nothing binds these: the optional parameters are absent and the default applies
    assert app.cache is None and app.metrics is None and app.retries == 3
    session = app.sessions.create("ann")
    assert session.service is app.service and session.user == "ann"
    request = case.Request("/")
    handler = world.sub_run(app.requests.provide(case.Request, request), lambda made: made)
    assert handler.request is request and handler.service is app.service
    assert world.run_in(locator, case.describe) == "db://x db://x None"
    world.close(locator)
    assert not connection.open

    # with bindings for what was absent
    full = ModuleDef()
    full.include(module)
    full.make(case.Cache).using().type(case.Cache)
    full.make(case.Metrics).using().type(case.Metrics)
    full.make(int).named("retries").using().value(5)
    locator = world.make(full, EMPTY, case.App)
    app = locator.get(case.App)
    assert app.cache is locator.get(case.Cache) and app.metrics is locator.get(case.Metrics)
    assert app.retries == 5
    world.close(locator)
    described = world.produce_run(Injector(), PlannerInput([full], Roots.empty()), case.describe)
    assert described.startswith("db://x db://x <tests.provision.annotations_case.Cache object")
