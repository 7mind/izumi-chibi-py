"""Keys: normalisation of type forms, equality, refusals, rendering."""

import collections.abc
import dataclasses
import types
import typing
from typing import Annotated, Any, Literal, NewType, TypeVar

import pytest

from izumi.distage import DefinitionError, DIKey, DistageError, Factory, Id, Origin
from izumi.distage.keys import key_of, type_name
from tests.definition.support import as_type, here, old, sub, this_file, untyped


class Service:
    pass


class Plugin:
    pass


class Box[T]:
    pass


UserId = NewType("UserId", int)
T = TypeVar("T")

type Url = str
type Replica = Annotated[Service, Id("replica")]
type Pair[A] = tuple[A, A]
type Reverse[A, B] = dict[B, A]
type Identity[A] = A
type Tree = list[Tree]


# ---- construction ----


def test_a_key_is_a_type_and_an_optional_name() -> None:
    key = DIKey.of(Service)
    assert key.tpe is Service and key.name is None
    named = DIKey.of(Service, "main")
    assert named.tpe is Service and named.name == "main"
    assert DIKey(Service, None) == key and DIKey(Service, "main") == named


def test_named_returns_the_key_of_the_same_type_with_the_name() -> None:
    key = DIKey.of(Service)
    assert key.named("a") == DIKey.of(Service, "a")
    assert key.named("a").named("b") == DIKey.of(Service, "b")
    assert key.name is None


def test_keys_are_equal_iff_type_and_name_are_equal() -> None:
    assert DIKey.of(Service) == DIKey.of(Service)
    assert hash(DIKey.of(Service, "a")) == hash(DIKey.of(Service, "a"))
    assert key_of(Service) != key_of(Plugin)
    assert DIKey.of(Service) != DIKey.of(Service, "a")
    assert DIKey.of(Service, "a") != DIKey.of(Service, "b")
    assert len({DIKey.of(Service), DIKey.of(Service), DIKey.of(Service, "a")}) == 2
    assert DIKey.of(list[int]) == DIKey.of(list[int])
    assert key_of(list[int]) != key_of(list[str])


def test_a_key_is_immutable() -> None:
    key = DIKey.of(Service)
    with pytest.raises(dataclasses.FrozenInstanceError):
        untyped(key).name = "x"
    with pytest.raises(dataclasses.FrozenInstanceError):
        untyped(key).tpe = Plugin


# ---- Annotated ----


def test_annotated_with_an_id_is_the_named_key() -> None:
    assert DIKey.of(as_type(Annotated[Service, Id("replica")])) == DIKey.of(Service, "replica")


def test_annotated_without_an_id_is_the_plain_key() -> None:
    assert DIKey.of(as_type(Annotated[Service, "documentation", 42])) == DIKey.of(Service)


def test_other_metadata_beside_an_id_is_ignored() -> None:
    form = Annotated[Service, "doc", Id("replica"), 42]
    assert DIKey.of(as_type(form)) == DIKey.of(Service, "replica")


def test_nested_annotated_is_flattened() -> None:
    form = Annotated[Annotated[Service, Id("replica")], "doc"]
    assert DIKey.of(as_type(form)) == DIKey.of(Service, "replica")


def test_annotated_around_a_generic_normalises_the_generic() -> None:
    form = sub(Annotated, old("List")[Service], Id("all"))
    assert DIKey.of(as_type(form)) == DIKey.of(list[Service], "all")


def test_an_id_together_with_a_name_is_refused() -> None:
    with pytest.raises(DefinitionError, match="named 'replica' by an Id and 'x' by an argument"):
        DIKey.of(as_type(Annotated[Service, Id("replica")]), "x")


def test_two_ids_are_refused() -> None:
    with pytest.raises(DefinitionError, match="more than one Id"):
        DIKey.of(as_type(Annotated[Service, Id("a"), Id("b")]))


def test_an_empty_name_is_refused() -> None:
    with pytest.raises(DefinitionError, match="the name of the key of Service is empty"):
        DIKey.of(Service, "")
    with pytest.raises(DefinitionError, match="is empty"):
        DIKey.of(as_type(Annotated[Service, Id("")]))
    with pytest.raises(DefinitionError, match="is empty"):
        DIKey.of(Service).named("")


# ---- both spellings of generics ----


@pytest.mark.parametrize(
    ("spelled_with_typing", "builtin"),
    [
        (old("List")[int], list[int]),
        (old("Set")[Service], set[Service]),
        (old("FrozenSet")[str], frozenset[str]),
        (old("Dict")[str, int], dict[str, int]),
        (old("Tuple")[int, str], tuple[int, str]),
        (old("Tuple")[int, ...], tuple[int, ...]),
        (old("Tuple")[()], tuple[()]),
        (old("Type")[Service], type[Service]),
        (old("List"), list),
        (old("Dict"), dict),
        (old("Dict")[str, old("List")[old("Set")[int]]], dict[str, list[set[int]]]),
        (sub(list, old("List")[int]), list[list[int]]),
        (sub(Box, old("List")[int]), Box[list[int]]),
        (old("Sequence")[int], collections.abc.Sequence[int]),
        (
            old("Callable")[[old("List")[int]], old("Set")[str]],
            collections.abc.Callable[[list[int]], set[str]],
        ),
        (old("Callable")[..., int], collections.abc.Callable[..., int]),
    ],
)
def test_both_spellings_of_a_generic_are_one_key(
    spelled_with_typing: object, builtin: object
) -> None:
    left, right = key_of(spelled_with_typing), key_of(builtin)
    assert left == right
    assert hash(left) == hash(right)
    assert left.tpe == builtin
    assert str(left) == str(right)


def test_the_empty_tuple_type_is_not_the_bare_tuple() -> None:
    assert key_of(tuple[()]) != key_of(tuple)
    assert str(key_of(tuple[()])) == "tuple[()]"


def test_both_spellings_of_an_optional_argument_are_one_key() -> None:
    assert key_of(sub(list, old("Optional")[int])) == key_of(list[int | None])
    assert key_of(sub(list, old("Union")[int, str])) == key_of(list[int | str])
    assert key_of(sub(dict, str, old("Optional")[old("List")[int]])) == key_of(
        dict[str, list[int] | None]
    )


def test_annotated_inside_a_type_argument_is_dropped() -> None:
    assert key_of(list[Annotated[int, "doc"]]) == key_of(list[int])


def test_an_id_inside_a_type_argument_is_refused() -> None:
    with pytest.raises(DefinitionError, match="a name belongs to a key, not to a part of its type"):
        key_of(list[Annotated[int, Id("n")]])


def test_a_parameterised_generic_class_is_a_key_of_its_own() -> None:
    assert key_of(Box[int]) == key_of(Box[int])
    assert key_of(Box[int]) != key_of(Box[str])
    assert key_of(Box[int]) != key_of(Box)


def test_a_type_alias_stands_for_its_value() -> None:
    assert key_of(Url) == DIKey.of(str)
    assert key_of(Replica) == DIKey.of(Service, "replica")
    assert key_of(list[Url]) == key_of(list[str])


def test_a_type_alias_that_refers_to_itself_is_refused() -> None:
    with pytest.raises(DefinitionError, match="the type alias Tree refers to itself"):
        key_of(Tree)
    namespace: dict[str, object] = {}
    exec("type Loop = Loop", namespace)
    with pytest.raises(DefinitionError, match="the type alias Loop refers to itself"):
        key_of(namespace["Loop"])
    with pytest.raises(DefinitionError, match="the type alias Tree refers to itself"):
        key_of(dict[str, Tree])
    with pytest.raises(DefinitionError, match="the type variable A has no value"):
        key_of(Pair)


def test_a_new_type_is_a_key_of_its_own() -> None:
    assert key_of(UserId) != DIKey.of(int)
    assert key_of(UserId) == key_of(UserId)
    assert str(key_of(UserId)) == "UserId"


def test_a_class_that_is_its_own_origin_is_a_key_like_any_class() -> None:
    assert str(key_of(typing.Generic)) == "Generic"
    assert key_of(typing.Generic) == key_of(typing.Generic)


def test_a_literal_form_is_taken_as_it_is() -> None:
    assert key_of(Literal["a"]) == key_of(Literal["a"])
    assert key_of(Literal["a"]) != key_of(Literal["b"])
    assert str(key_of(Literal["a"])) == "Literal['a']"


# ---- refused forms ----


@pytest.mark.parametrize(
    ("form", "message"),
    [
        (None, "None is not a key: no component has the type None"),
        (type(None), "None is not a key"),
        (Any, "Any is not a key: it does not say which component is meant"),
        (object, "object is not a key: it does not say which component is meant"),
        (int | None, r"the union int \| None is not a key"),
        (old("Optional")[int], r"the union int \| None is not a key"),
        (old("Union")[int, str], r"the union int \| str is not a key"),
        (int | str, "only a parameter can be optional"),
        (T, "the type variable T is not a key: it has no value"),
        ("Service", "'Service' is a string, not a type"),
        (typing.ForwardRef("Service"), "'Service' is a string, not a type"),
        (42, "42 is not a type"),
        (len, "is not a type"),
        (types.GenericAlias(list, (T,)), "the type variable T has no value"),
        (list["Service"], "the forward reference 'Service' is not resolved"),
        (Literal[[1]], "is not hashable"),
    ],
)
def test_what_is_not_a_key_is_refused_with_the_reason(form: object, message: str) -> None:
    with pytest.raises(DefinitionError, match=message) as raised:
        key_of(form)
    assert isinstance(raised.value, DistageError)
    assert raised.value.key is None


def test_a_refusal_points_at_the_line_of_the_caller() -> None:
    line = here(2)
    with pytest.raises(DefinitionError) as raised:
        DIKey.of(as_type(None))
    assert raised.value.origin == Origin(__file__, line)
    assert str(raised.value).startswith(f"{this_file(__file__)}:{line}: None is not a key")


# ---- rendering ----


@pytest.mark.parametrize(
    ("key", "rendered"),
    [
        (DIKey.of(Service), "Service"),
        (DIKey.of(str, "db-url"), "str@db-url"),
        (key_of(set[Plugin]), "set[Plugin]"),
        (key_of(Factory[Service], "x"), "Factory[Service]@x"),
        (key_of(dict[str, list[int | None]]), "dict[str, list[int | None]]"),
        (key_of(old("Callable")[[int, Service], str]), "Callable[[int, Service], str]"),
        (key_of(collections.abc.Callable[..., None]), "Callable[..., None]"),
        (key_of(tuple[int, ...]), "tuple[int, ...]"),
        (key_of(type[Service]), "type[Service]"),
        (key_of(Box[Box[int]]), "Box[Box[int]]"),
        (key_of(list[Any]), "list[Any]"),
    ],
)
def test_a_key_is_rendered_with_short_names(key: DIKey[object], rendered: str) -> None:
    assert str(key) == rendered
    assert type_name(key.tpe) + ("" if key.name is None else f"@{key.name}") == rendered


def test_the_repr_of_a_key_is_qualified() -> None:
    module = Service.__module__
    assert repr(DIKey.of(Service)) == f"DIKey({module}.Service)"
    assert repr(DIKey.of(Service, "x")) == f"DIKey({module}.Service, 'x')"
    assert repr(key_of(set[Plugin])) == f"DIKey(set[{module}.Plugin])"
    assert repr(DIKey.of(int)) == "DIKey(int)"


def test_type_name_renders_forms_that_are_not_keys() -> None:
    assert type_name(int | None) == "int | None"
    assert type_name(None) == "None"
    assert type_name(Annotated[int, Id("n")]) == "Annotated[int, Id(value='n')]"
    assert type_name(T) == "T"
    assert type_name(Url) == "Url"


# ---- the error itself ----


def test_a_definition_error_renders_position_key_and_problems() -> None:
    origin = Origin("/src/app/modules.py", 12)
    one = DefinitionError(["it is wrong"], origin=origin, key=DIKey.of(Service, "x"))
    assert str(one) == "app/modules.py:12: binding of Service@x: it is wrong"
    assert one.problems == ("it is wrong",) and one.origin == origin
    assert str(DefinitionError(["it is wrong"], origin=None, key=None)) == "it is wrong"
    several = DefinitionError(["first", "second"], origin=origin, key=None)
    assert str(several) == "app/modules.py:12: 2 problems\n    first\n    second"


# ---- corrections after the review ----


def test_an_application_of_a_generic_type_alias_is_refused() -> None:
    forms: list[object] = [Pair[int], Reverse[int, str], Identity[int], list[Pair[int]]]
    for form in forms:
        with pytest.raises(DefinitionError) as raised:
            key_of(form)
        assert "applies a generic type alias" in raised.value.problems[0], form
        assert "write the type it stands for" in raised.value.problems[0], form


def test_a_name_that_is_not_a_string_is_refused() -> None:
    with pytest.raises(DefinitionError, match="the name of a key is a str, not 3") as raised:
        line = here(1)
        DIKey.of(Service, untyped(3))
    assert raised.value.origin == Origin(__file__, line)
    with pytest.raises(DefinitionError, match="the name of a key is a str, not b'x'"):
        DIKey(Service, untyped(b"x"))
    with pytest.raises(DefinitionError, match="the name of a key is a str, not None"):
        DIKey.of(Service).named(untyped(None))
    with pytest.raises(DefinitionError, match="the name of a key is a str, not 3"):
        key_of(Service, untyped(3))


def test_an_id_that_is_not_a_string_is_refused_where_it_is_written() -> None:
    with pytest.raises(DefinitionError, match="the value of an Id is a str, not 3") as raised:
        line = here(1)
        Id(untyped(3))
    assert raised.value.origin == Origin(__file__, line)


def test_a_form_that_needs_no_change_is_kept_as_the_same_object() -> None:
    class Tagged:
        seen: typing.ClassVar[list[object]] = []

        def __class_getitem__(cls, item: object) -> object:
            cls.seen.append(item)
            return types.GenericAlias(cls, untyped(item))

    custom = untyped(Tagged)[int]
    assert key_of(custom).tpe is custom
    assert Tagged.seen == [int]
    for form in (Box[int], list[int], dict[str, list[int]], collections.abc.Sequence[int]):
        assert key_of(form).tpe is form


def test_a_rebuilt_form_gets_a_single_argument_unwrapped() -> None:
    class Tagged:
        seen: typing.ClassVar[list[object]] = []

        def __class_getitem__(cls, item: object) -> object:
            cls.seen.append(item)
            return types.GenericAlias(cls, untyped(item))

    key = key_of(untyped(Tagged)[old("List")[int]])
    assert Tagged.seen[-1] == list[int]
    assert typing.get_args(key.tpe) == (list[int],)
    assert key == key_of(untyped(Tagged)[list[int]])
