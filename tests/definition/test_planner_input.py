"""Roots and the input of planning."""

import dataclasses

import pytest

from izumi.distage import (
    Activation,
    DefinitionError,
    DIKey,
    Module,
    ModuleDef,
    Origin,
    PlannerInput,
    Roots,
    StandardAxis,
)
from izumi.distage.keys import key_of
from tests.definition.support import here, untyped

Repo = StandardAxis.Repo
Mode = StandardAxis.Mode


class Service:
    pass


class Other:
    pass


SERVICE: DIKey[object] = DIKey.of(Service)
OTHER: DIKey[object] = DIKey.of(Other)


def module_of(*names: str) -> ModuleDef:
    module = ModuleDef()
    for name in names:
        module.make(str).named(name).using().value(name)
    return module


def names(module: Module) -> list[str | None]:
    return [binding.key.name for binding in module.bindings]


# ---- roots ----


def test_target_roots_are_the_given_keys() -> None:
    roots = Roots.target(Service, DIKey.of(Other, "named"), Service)
    assert roots.keys == (SERVICE, DIKey.of(Other, "named"))
    assert not roots.is_everything
    assert Roots.target(untyped(list[int])).keys == (key_of(list[int]),)


def test_everything_and_empty() -> None:
    assert Roots.everything() == Roots((), True)
    assert Roots.everything().is_everything and Roots.everything().keys == ()
    assert Roots.empty() == Roots((), False) == Roots.target()
    assert Roots.empty() != Roots.everything()


def test_adding_roots_joins_the_keys_and_everything_absorbs() -> None:
    left, right = Roots.target(Service), Roots.target(Other, Service)
    assert (left + right).keys == (SERVICE, OTHER)
    assert (right + left).keys == (OTHER, SERVICE)
    assert left + Roots.empty() == left
    assert left + Roots.everything() == Roots.everything()
    assert Roots.everything() + left == Roots.everything()
    assert left.keys == (SERVICE,)


def test_roots_are_an_immutable_value() -> None:
    roots = Roots.target(Service)
    assert roots == Roots.target(Service) and hash(roots) == hash(Roots.target(Service))
    assert isinstance(roots.keys, tuple)
    with pytest.raises(dataclasses.FrozenInstanceError):
        untyped(roots).keys = ()


def test_roots_cannot_be_everything_and_given_keys_at_once() -> None:
    with pytest.raises(DefinitionError, match="either everything or the given keys") as raised:
        line = here(1)
        Roots((SERVICE,), True)
    assert raised.value.origin == Origin(__file__, line)


def test_a_root_that_is_not_a_key_is_refused() -> None:
    with pytest.raises(DefinitionError, match="None is not a key"):
        Roots.target(untyped(None))


def test_roots_are_rendered() -> None:
    assert str(Roots.everything()) == "everything"
    assert str(Roots.empty()) == "(none)"
    assert str(Roots.target(Service, DIKey.of(Other, "x"))) == "Service, Other@x"


# ---- the input of planning ----


def test_the_defaults_are_everything_and_the_empty_activation() -> None:
    planner_input = PlannerInput([module_of("a")])
    assert names(planner_input.module) == ["a"]
    assert planner_input.roots == Roots.everything()
    assert planner_input.activation == Activation.empty()


def test_the_modules_are_joined_in_order_and_each_definition_is_taken_once() -> None:
    first, second = module_of("a", "b").freeze(), module_of("c").freeze()
    planner_input = PlannerInput(
        [first, second, first], Roots.target(Service), Activation(Repo.Prod)
    )
    assert names(planner_input.module) == ["a", "b", "c"]
    assert planner_input.module == Module.of(first, second)
    assert planner_input.roots == Roots.target(Service)
    assert planner_input.activation == Activation(Repo.Prod)
    assert PlannerInput([]).module == Module.empty()


def test_a_module_def_is_frozen_when_the_input_is_made() -> None:
    definition = module_of("early")
    planner_input = PlannerInput([definition])
    definition.make(str).named("late").using().value("late")
    assert names(planner_input.module) == ["early"]
    assert names(definition.freeze()) == ["early", "late"]

    unfinished = ModuleDef()
    unfinished.make(str)
    with pytest.raises(DefinitionError, match="no implementation"):
        PlannerInput([unfinished])


def test_the_with_methods_return_new_inputs() -> None:
    base = PlannerInput([module_of("a")], Roots.target(Service), Activation(Repo.Prod))
    with_roots = base.with_roots(Roots.target(Other))
    with_activation = base.with_activation(Activation(Mode.Test))
    more = module_of("b")
    with_modules = base.with_modules(more, module_of("c").freeze())

    assert with_roots.roots == Roots.target(Other)
    assert (with_roots.module, with_roots.activation) == (base.module, base.activation)
    assert with_activation.activation == Activation(Mode.Test)
    assert (with_activation.module, with_activation.roots) == (base.module, base.roots)
    assert names(with_modules.module) == ["a", "b", "c"]
    assert (with_modules.roots, with_modules.activation) == (base.roots, base.activation)
    assert with_modules.module.bindings[0] is base.module.bindings[0]
    # the operand is unchanged, and a builder given later was frozen at the call
    more.make(str).named("late").using().value("late")
    assert names(base.module) == ["a"] and base.roots == Roots.target(Service)
    assert names(with_modules.module) == ["a", "b", "c"]


def test_target_and_everything_are_shorthands() -> None:
    modules = [module_of("a").freeze()]
    assert PlannerInput.target(modules, Service, DIKey.of(Other, "x")) == PlannerInput(
        modules, Roots.target(Service, DIKey.of(Other, "x"))
    )
    assert PlannerInput.everything(modules) == PlannerInput(modules, Roots.everything())
    assert PlannerInput.everything(modules) == PlannerInput(modules)


def test_an_input_is_an_immutable_value() -> None:
    modules = [module_of("a").freeze()]
    planner_input = PlannerInput(modules)
    assert planner_input == PlannerInput(modules)
    for attribute in ("module", "roots", "activation"):
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(planner_input, attribute, None)


def test_a_single_module_in_place_of_the_sequence_is_refused() -> None:
    for wrong in (Module.empty(), ModuleDef()):
        with pytest.raises(DefinitionError, match="takes a sequence of modules") as raised:
            line = here(1)
            PlannerInput(untyped(wrong))
        assert raised.value.origin == Origin(__file__, line)
    with pytest.raises(DefinitionError, match="is neither a Module nor a ModuleDef"):
        PlannerInput([untyped(ModuleDef)])
