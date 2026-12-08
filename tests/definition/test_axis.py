"""Axes, choices and activations."""

import dataclasses
import enum

import pytest

from izumi.distage import (
    Activation,
    ActivationError,
    Axis,
    DefinitionError,
    ModuleDef,
    Origin,
    StandardAxis,
)
from izumi.distage.axis import axis_problems, choices_problems
from tests.definition.support import here, this_file, untyped

Mode = StandardAxis.Mode
Repo = StandardAxis.Repo
World = StandardAxis.World


class Region(Axis):
    Europe = enum.auto()
    Asia = enum.auto()

    @classmethod
    def axis_name(cls) -> str:
        return "where"


class Empty(Axis):
    pass


class WithAliases(Axis):
    First = 1
    Second = 1


class CaseOnly(Axis):
    Prod = enum.auto()
    PROD = enum.auto()


class BadName(Axis):
    One = enum.auto()

    @classmethod
    def axis_name(cls) -> str:
        return "bad:name"


# ---- axes ----


def test_an_axis_is_named_after_its_class_in_lower_case() -> None:
    assert Repo.axis_name() == "repo"
    assert Mode.axis_name() == "mode"


def test_a_subclass_may_override_the_name_of_its_axis() -> None:
    assert Region.axis_name() == "where"
    assert str(Region.Asia) == "where:asia"


def test_a_choice_is_named_after_its_member_in_lower_case() -> None:
    assert Repo.Prod.choice_name == "prod"
    assert Repo.Dummy.choice_name == "dummy"


def test_a_choice_is_rendered_as_axis_and_choice() -> None:
    assert str(Repo.Prod) == "repo:prod"
    assert str(World.Mock) == "world:mock"


def test_the_choices_of_an_axis_are_closed_and_ordered() -> None:
    assert list(Repo) == [Repo.Prod, Repo.Dummy]
    assert list(Mode) == [Mode.Prod, Mode.Test]
    assert list(World) == [World.Real, World.Mock]


def test_choices_of_different_axes_with_the_same_member_name_are_different() -> None:
    choices: list[Axis] = [Mode.Prod, Repo.Prod]
    assert choices[0] != choices[1]
    assert len(set(choices)) == 2
    assert str(choices[0]) != str(choices[1])
    activation = Activation(Mode.Prod, Repo.Dummy)
    assert activation.choice_of(Mode) is Mode.Prod
    assert activation.choice_of(Repo) is Repo.Dummy


@pytest.mark.parametrize(
    ("axis", "message"),
    [
        (Empty, 'the axis "empty" .* has no choices'),
        (Axis, "Axis itself is not an axis"),
        (WithAliases, r'the axis "withaliases" has members with equal values \(Second\)'),
        (CaseOnly, r'the axis "caseonly" lists the choice "prod" twice \(Prod and PROD\)'),
        (BadName, "the axis name \"bad:name\" must not contain ':', ',' or a space"),
        (int, "<class 'int'> is not an axis"),
        ("repo", "'repo' is not an axis"),
    ],
)
def test_a_faulty_axis_is_refused_when_it_is_used(axis: object, message: str) -> None:
    with pytest.raises(ActivationError, match=message):
        Activation.empty().choice_of(untyped(axis))
    assert axis_problems(axis)


def test_a_usable_axis_has_no_problems() -> None:
    for axis in (Mode, Repo, World, Region):
        assert axis_problems(axis) == ()


# ---- activations ----


def test_an_activation_holds_its_choices() -> None:
    activation = Activation(Repo.Prod, Mode.Test)
    assert activation.choices == frozenset({Repo.Prod, Mode.Test})
    assert activation.axes() == frozenset({Repo, Mode})
    assert activation.choice_of(Repo) is Repo.Prod
    assert activation.choice_of(World) is None


def test_the_empty_activation_has_no_choices() -> None:
    assert Activation.empty() == Activation()
    assert Activation.empty().choices == frozenset()
    assert Activation.empty().axes() == frozenset()


def test_activations_are_equal_iff_their_choices_are() -> None:
    assert Activation(Repo.Prod, Mode.Test) == Activation(Mode.Test, Repo.Prod)
    assert hash(Activation(Repo.Prod, Mode.Test)) == hash(Activation(Mode.Test, Repo.Prod))
    assert Activation(Repo.Prod) != Activation(Repo.Dummy)
    assert Activation(Repo.Prod) != Activation(Repo.Prod, Mode.Test)


def test_the_same_choice_twice_is_harmless() -> None:
    assert Activation(Repo.Prod, Repo.Prod) == Activation(Repo.Prod)


def test_with_choices_replaces_the_choice_of_an_axis_and_adds_others() -> None:
    activation = Activation(Repo.Prod, World.Mock)
    changed = activation.with_choices(Repo.Dummy, Mode.Test)
    assert changed == Activation(Repo.Dummy, World.Mock, Mode.Test)
    assert activation == Activation(Repo.Prod, World.Mock)
    assert activation.with_choices() == activation


def test_an_activation_is_rendered_sorted() -> None:
    assert str(Activation(Repo.Prod, Mode.Test)) == "mode:test, repo:prod"
    assert str(Activation(World.Mock, Repo.Dummy, Mode.Prod)) == "mode:prod, repo:dummy, world:mock"
    assert str(Activation.empty()) == "(empty)"
    assert repr(Activation(Repo.Prod, Mode.Test)) == "Activation(mode:test, repo:prod)"


def test_an_activation_is_immutable() -> None:
    activation = Activation(Repo.Prod)
    with pytest.raises(dataclasses.FrozenInstanceError):
        untyped(activation).choices = frozenset()
    assert isinstance(activation.choices, frozenset)


@pytest.mark.parametrize(
    ("choices", "message"),
    [
        (("prod",), "'prod' is not a choice: a choice is a member of an axis"),
        ((Repo,), "<enum 'Repo'> is not a choice"),
        ((Repo.Prod, None), "None is not a choice"),
        ((Repo.Prod, Repo.Dummy), 'two choices of the axis "repo": "prod" and "dummy"'),
        ((WithAliases.First,), "has members with equal values"),
        ((CaseOnly.Prod,), 'lists the choice "prod" twice'),
        ((BadName.One,), "must not contain"),
    ],
)
def test_an_invalid_activation_is_refused(choices: tuple[object, ...], message: str) -> None:
    with pytest.raises(ActivationError, match=message) as raised:
        Activation(*untyped(choices))
    assert isinstance(raised.value, DefinitionError)
    assert "invalid activation" in str(raised.value)
    assert choices_problems(choices)


def test_with_choices_refuses_what_the_constructor_refuses() -> None:
    with pytest.raises(ActivationError, match='two choices of the axis "repo"'):
        Activation(Mode.Test).with_choices(Repo.Prod, Repo.Dummy)


def test_an_invalid_activation_lists_every_problem_and_the_line_of_the_caller() -> None:
    line = here(2)
    with pytest.raises(ActivationError) as raised:
        Activation(Repo.Prod, Repo.Dummy, untyped("x"))
    error = raised.value
    assert error.origin == Origin(__file__, line)
    assert len(error.problems) == 2
    assert str(error).startswith(f"{this_file(__file__)}:{line}: invalid activation: 2 problems")


class Mixed(str, Axis):
    Europe = "europe"
    Asia = "asia"


def test_an_axis_that_mixes_in_a_data_type_is_refused_at_first_use() -> None:
    message = (
        'the axis "mixed" mixes in the data type str, so its choices are compared by value: '
        "an axis is a plain subclass of Axis"
    )
    with pytest.raises(ActivationError) as raised:
        Activation(Mixed.Europe)
    assert message in raised.value.problems[0]
    with pytest.raises(ActivationError, match="mixes in the data type str"):
        Activation.empty().choice_of(Mixed)
    with pytest.raises(DefinitionError, match="mixes in the data type str"):
        ModuleDef().make(int).tagged(Mixed.Asia)
    # rendering a choice of such an axis does not raise
    assert str(Mixed.Europe) == "mixed:europe"
