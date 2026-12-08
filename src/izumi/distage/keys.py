"""
Keys: what identifies a component.

A key is a type form and, optionally, a name. This module also defines the two errors that every
part of the definition layer raises, `DistageError` and `DefinitionError`: a `DefinitionError`
carries a key and the construction of a key raises it, so the two cannot live in separate modules
of an acyclic import graph. `izumi.distage.errors` exports them together with all other errors.
"""

from __future__ import annotations

import functools
import operator
import types
import typing
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Annotated, Any, Generic, NewType, ParamSpec, TypeAliasType, TypeVar, TypeVarTuple

from izumi.distage.origin import Origin

_BUILTINS = "builtins"

# Declared with explicit variance: a frozen dataclass written with the syntax of PEP 695 is inferred
# invariant from Python 3.13 on, because of the `__replace__` that dataclasses have there.
T_co = TypeVar("T_co", covariant=True)


def _restore(
    cls: type[DistageError], arguments: tuple[object, ...], state: dict[str, object]
) -> DistageError:
    """Rebuild an error from what `DistageError.__reduce__` gave, without calling its constructor."""
    error = cls.__new__(cls, *arguments)
    vars(error).update(state)
    return error


class DistageError(Exception):
    """
    Base of every error that `izumi.distage` raises.

    An error survives pickling, as a worker process of a test runner needs it, with its type, its
    message and its attributes, whenever the attributes can be pickled themselves: the constructor
    is not called again, the attributes are copied.
    """

    def __reduce__(
        self,
    ) -> tuple[
        Callable[..., DistageError],
        tuple[type[DistageError], tuple[object, ...], dict[str, object]],
    ]:
        return (_restore, (type(self), self.args, dict(vars(self))))


class DefinitionError(DistageError):
    """
    A mistake in a definition: an invalid key, a callable that cannot be injected, a wrong call of
    the DSL, or bindings of one module that contradict each other.

    `problems` lists what is wrong, one plain sentence each. `origin` is the position of the
    definition at fault and `key` the key it defines; either is `None` when the problems are not
    about one definition (each problem then names its own position).
    """

    origin: Origin | None
    key: DIKey[object] | None
    problems: tuple[str, ...]

    def __init__(
        self, problems: Sequence[str], *, origin: Origin | None, key: DIKey[object] | None
    ) -> None:
        assert not isinstance(problems, str), "problems is a sequence of sentences"
        assert len(problems) > 0, "a DefinitionError without a problem"
        self.problems = tuple(problems)
        self.origin = origin
        self.key = key
        super().__init__(self._render())

    def _subject(self) -> str:
        return "" if self.key is None else f"binding of {self.key}: "

    def _render(self) -> str:
        position = "" if self.origin is None else f"{self.origin}: "
        head = position + self._subject()
        if len(self.problems) == 1:
            return head + self.problems[0]
        lines = [f"{head}{len(self.problems)} problems"]
        lines.extend(f"    {problem}" for problem in self.problems)
        return "\n".join(lines)


@dataclass(frozen=True, slots=True)
class Id:
    """The name of a key, as metadata of `Annotated`: ``Annotated[Database, Id("replica")]``."""

    value: str

    def __post_init__(self) -> None:
        if not _is_text(self.value):
            raise DefinitionError(
                [f"the value of an Id is a str, not {self.value!r}"],
                origin=Origin.of_caller(),
                key=None,
            )


def _is_text(value: object) -> bool:
    return isinstance(value, str)


class _Refused(Exception):
    """Why a type form is not a key."""


def _origin(form: object) -> object | None:
    """`typing.get_origin`, except that a form which is its own origin, as `Generic` is, has none."""
    origin: object | None = typing.get_origin(form)
    return None if origin is form else origin


def is_union(form: object) -> bool:
    """Report whether a type form is a union, in either spelling."""
    origin = typing.get_origin(form)
    return origin is typing.Union or origin is types.UnionType


def is_annotated(form: object) -> bool:
    """Report whether a type form is ``Annotated[...]``."""
    return typing.get_origin(form) is Annotated


def _describe(form: object) -> str:
    """Render any object that was given as a type form, for messages."""
    if isinstance(form, str):
        return repr(form)
    return type_name(form)


def _class_name(cls: type, qualified: bool) -> str:
    if qualified and cls.__module__ != _BUILTINS:
        return f"{cls.__module__}.{cls.__qualname__}"
    return cls.__name__


def _render(form: object, qualified: bool) -> str:
    if form is types.NoneType or form is None:
        return "None"
    if form is Ellipsis:
        return "..."
    if form is Any:
        return "Any"
    if isinstance(form, list):
        items = typing.cast(list[object], form)
        return "[" + ", ".join(_render(item, qualified) for item in items) + "]"
    if isinstance(form, typing.ForwardRef):
        return repr(form.__forward_arg__)
    if isinstance(form, TypeVar | ParamSpec | TypeVarTuple | TypeAliasType):
        return form.__name__
    if isinstance(form, NewType):
        return str(vars(form)["__name__"])
    if is_annotated(form):
        base, *metadata = typing.get_args(form)
        rendered = [_render(base, qualified), *(repr(item) for item in metadata)]
        return "Annotated[" + ", ".join(rendered) + "]"
    if is_union(form):
        return " | ".join(_render(member, qualified) for member in typing.get_args(form))
    origin = _origin(form)
    if origin is None:
        return _class_name(form, qualified) if isinstance(form, type) else repr(form)
    if not isinstance(origin, type | TypeAliasType):
        # a special form such as Literal["a"]: its arguments are values, not types
        return repr(form).removeprefix("typing.")
    if not hasattr(form, "__args__"):
        return _render(origin, qualified)
    arguments = typing.get_args(form)
    inner = ", ".join(_render(argument, qualified) for argument in arguments) or "()"
    return f"{_render(origin, qualified)}[{inner}]"


def type_name(tpe: object) -> str:
    """
    Render a type form the way ``str(DIKey)`` does: classes by their ``__name__``, generics with
    their arguments, as in ``set[Plugin]`` or ``Callable[[int], str]``.
    """
    return _render(tpe, qualified=False)


type _Expanding = frozenset[TypeAliasType]


def _expand(alias: TypeAliasType, expanding: _Expanding) -> tuple[object, _Expanding]:
    """
    Return the value of a ``type`` alias and the aliases that are being expanded now. An alias
    that is reached from its own value is refused.
    """
    if alias in expanding:
        raise _Refused(f"the type alias {alias.__name__} refers to itself")
    return alias.__value__, expanding | {alias}


def _refused_application(form: object) -> _Refused:
    return _Refused(
        f"{_describe(form)} applies a generic type alias, which is not expanded: "
        "write the type it stands for"
    )


def _is_spelled_with_typing(form: object, origin: type) -> bool:
    """
    Whether a form is an alias of `typing` for a class that lives elsewhere, as ``typing.List[int]``
    is for `list`: the form then has another spelling, with the class itself.
    """
    return (
        not isinstance(form, types.GenericAlias)
        and form.__module__ == typing.__name__
        and origin.__module__ != typing.__name__
    )


def _rebuild(form: object, origin: object, expanding: _Expanding) -> object:
    """
    Spell a parameterised type form in the one way that is the key: the class it is made from,
    subscribed with normalised arguments. ``typing.List[int]`` becomes ``list[int]``. A form
    that is spelled that way already is returned as it is, the same object.
    """
    if isinstance(origin, TypeAliasType):
        raise _refused_application(form)
    if not isinstance(origin, type):
        return form
    if not hasattr(form, "__args__"):
        # an alias of typing without arguments, such as typing.List
        return origin
    arguments = typing.get_args(form)
    normalised = tuple(_normalise_argument(argument, expanding) for argument in arguments)
    if normalised == arguments and not _is_spelled_with_typing(form, origin):
        return form
    generic: Any = origin
    return generic[normalised[0] if len(normalised) == 1 else normalised]


def _normalise_argument(argument: object, expanding: _Expanding) -> object:
    """Normalise a type form in the position of a type argument, where more is allowed than in a key."""
    if isinstance(argument, list):
        # the parameter list of a Callable
        items = typing.cast(list[object], argument)
        return [_normalise_argument(item, expanding) for item in items]
    if isinstance(argument, str | typing.ForwardRef):
        raise _Refused(f"the forward reference {_describe(argument)} is not resolved")
    if isinstance(argument, TypeVar | ParamSpec | TypeVarTuple):
        raise _Refused(f"the type variable {argument.__name__} has no value")
    if isinstance(argument, TypeAliasType):
        return _normalise_argument(*_expand(argument, expanding))
    if is_annotated(argument):
        base, *metadata = typing.get_args(argument)
        if any(isinstance(item, Id) for item in metadata):
            raise _Refused(
                f"{_describe(argument)} names a type argument: "
                "a name belongs to a key, not to a part of its type"
            )
        return _normalise_argument(base, expanding)
    if is_union(argument):
        members = typing.get_args(argument)
        return functools.reduce(
            operator.or_, (_normalise_argument(member, expanding) for member in members)
        )
    origin = _origin(argument)
    if origin is None:
        return argument
    return _rebuild(argument, origin, expanding)


def _normalise(tpe: object) -> tuple[object, str | None]:
    """Return the normalised type form of a key and the name its `Id` gives it, or raise `_Refused`."""
    name: str | None = None
    form = tpe
    expanding: _Expanding = frozenset()
    while True:
        if is_annotated(form):
            form, *metadata = typing.get_args(form)
            ids = [item for item in metadata if isinstance(item, Id)]
            if len(ids) > 1 or (ids and name is not None):
                raise _Refused(f"{_describe(tpe)} has more than one Id")
            if ids:
                name = ids[0].value
        elif isinstance(form, TypeAliasType):
            form, expanding = _expand(form, expanding)
        elif isinstance(typing.get_origin(form), TypeAliasType):
            raise _refused_application(form)
        else:
            break
    if isinstance(form, str | typing.ForwardRef):
        raise _Refused(f"{_describe(form)} is a string, not a type")
    if form is None or form is types.NoneType:
        raise _Refused("None is not a key: no component has the type None")
    if form is Any:
        raise _Refused("Any is not a key: it does not say which component is meant")
    if form is object:
        raise _Refused("object is not a key: it does not say which component is meant")
    if is_union(form):
        raise _Refused(
            f"the union {_describe(form)} is not a key: "
            "a component has one type, and only a parameter can be optional (X | None)"
        )
    if isinstance(form, TypeVar | ParamSpec | TypeVarTuple):
        raise _Refused(f"the type variable {form.__name__} is not a key: it has no value")
    origin = _origin(form)
    if origin is not None:
        form = _rebuild(form, origin, expanding)
    elif not isinstance(form, type | NewType):
        raise _Refused(f"{form!r} is not a type")
    try:
        hash(form)
    except TypeError as error:
        raise _Refused(f"{_describe(form)} is not hashable: {error}") from error
    return form, name


@dataclass(frozen=True, slots=True, repr=False)
class DIKey(Generic[T_co]):
    """
    The identity of a component: a type form and, optionally, a name that tells apart several
    components of one type.

    The type form is normalised when the key is made, so that every spelling of one type is one
    key: ``Annotated[X, Id("n")]`` is the key of ``X`` named ``n`` (other metadata is ignored),
    aliases of `typing` are replaced by the classes they stand for (``typing.List[X]`` is
    ``list[X]``), also inside type arguments, and an alias declared with ``type`` stands for its
    value; an application of a generic ``type`` alias (``Pair[int]``) is not expanded and is
    refused. A form that is spelled in the normal way already is kept as the same object. Two keys are equal iff their normalised type forms and their names are equal.

    Not keys, each a `DefinitionError`: ``None``, ``Any``, ``object``, a union (also ``X | None``:
    optionality belongs to a parameter), a type variable, a string, a value that is not a type,
    and anything unhashable. An empty name, a name that is not a `str`, more than one `Id`, an
    `Id` on a type argument, and a `name` given together with an `Id` are errors too.
    """

    tpe: type[T_co]
    name: str | None

    def __post_init__(self) -> None:
        try:
            form, id_name = _normalise(self.tpe)
        except _Refused as refusal:
            raise DefinitionError([str(refusal)], origin=Origin.of_caller(), key=None) from None
        name = self.name
        if name is not None and not _is_text(name):
            raise DefinitionError(
                [f"the name of a key is a str, not {name!r}"], origin=Origin.of_caller(), key=None
            )
        if id_name is not None:
            if name is not None:
                raise DefinitionError(
                    [
                        f"{type_name(form)} is named {id_name!r} by an Id and {name!r} by an argument: "
                        "give one name"
                    ],
                    origin=Origin.of_caller(),
                    key=None,
                )
            name = id_name
        if name == "":
            raise DefinitionError(
                [f"the name of the key of {type_name(form)} is empty"],
                origin=Origin.of_caller(),
                key=None,
            )
        object.__setattr__(self, "tpe", form)
        object.__setattr__(self, "name", name)

    @staticmethod
    def of[U](tpe: type[U], name: str | None = None) -> DIKey[U]:
        """
        Return the key of a type form, with a name or without.

        Type checkers accept classes and parameterised generics for `tpe`; a form such as
        ``Annotated[X, Id("n")]`` or ``Callable[[int], str]`` works at run time but is not a
        ``type[U]`` for them, so it needs ``DIKey.of(X, "n")`` or a cast.
        """
        return DIKey(tpe, name)

    def named(self, name: str) -> DIKey[T_co]:
        """Return the key of the same type with the given name, which replaces the one it has."""
        if not _is_text(name):
            raise DefinitionError(
                [f"the name of a key is a str, not {name!r}"], origin=Origin.of_caller(), key=None
            )
        return DIKey(self.tpe, name)

    def __str__(self) -> str:
        """Render the key as ``Service``, ``set[Plugin]`` or ``str@db-url``."""
        rendered = type_name(self.tpe)
        return rendered if self.name is None else f"{rendered}@{self.name}"

    def __repr__(self) -> str:
        qualified = _render(self.tpe, qualified=True)
        return f"DIKey({qualified})" if self.name is None else f"DIKey({qualified}, {self.name!r})"


def key_of(form: object, name: str | None = None) -> DIKey[object]:
    """Return the key of a type form that is known only at run time, such as an annotation."""
    return DIKey(typing.cast(type[object], form), name)


def split_optional(annotation: object) -> tuple[object, bool]:
    """
    Split the annotation of a parameter into the type form of its key and whether the type makes
    the parameter optional.

    ``X | None`` and ``Optional[X]`` are optional with the form ``X``, also inside or around
    `Annotated`: ``Annotated[X | None, Id("n")]`` and ``Annotated[X, Id("n")] | None`` both give
    ``Annotated[X, Id("n")]``. A union of several types besides ``None`` raises `DefinitionError`.
    """
    base = annotation
    metadata: list[object] = []
    if is_annotated(base):
        base, *metadata = typing.get_args(base)
    if not (is_union(base) and types.NoneType in typing.get_args(base)):
        return annotation, False
    members = [member for member in typing.get_args(base) if member is not types.NoneType]
    if len(members) != 1:
        raise DefinitionError(
            [
                f"{_describe(base)} is a union of several types: "
                "an optional parameter has one type besides None"
            ],
            origin=Origin.of_caller(),
            key=None,
        )
    if not metadata:
        return members[0], True
    annotated: Any = Annotated
    return annotated[(members[0], *metadata)], True


def applied(generic: type, argument: object) -> object:
    """Subscribe a generic class with a type form that is known only at run time: ``generic[argument]``."""
    subscriptable: Any = generic
    return subscriptable[argument]
