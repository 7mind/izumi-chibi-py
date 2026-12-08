"""Functoids: what is read from a callable, what is refused, and how a functoid is called."""

import abc
import asyncio
import dataclasses
import functools
import logging
import sys
import types
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from dataclasses import dataclass, field
from typing import Annotated, Any, Protocol

import pytest

from izumi.distage import DefinitionError, DIKey, Functoid, Id, Origin, Param, Passing
from izumi.distage.functoid import CallableKind, callable_kind, callable_name
from izumi.distage.keys import key_of
from tests.definition.support import here, old, run, sub, this_file, untyped

MODULE = __name__


class A:
    pass


class B:
    pass


class C:
    pass


A_KEY: DIKey[object] = DIKey.of(A)
B_KEY: DIKey[object] = DIKey.of(B)
C_KEY: DIKey[object] = DIKey.of(C)


def shapes(functoid: Functoid[object]) -> list[tuple[str, DIKey[object], Passing, bool, bool]]:
    return [(p.name, p.key, p.passing, p.optional, p.has_default) for p in functoid.params]


def required(name: str, key: DIKey[object]) -> tuple[str, DIKey[object], Passing, bool, bool]:
    return (name, key, Passing.KEYWORD, False, False)


def refusal(fn: object) -> DefinitionError:
    with pytest.raises(DefinitionError) as raised:
        Functoid.of(untyped(fn))
    return raised.value


# ---- what Functoid.of accepts ----


def test_of_reads_the_parameters_of_a_function_without_calling_it() -> None:
    called: list[tuple[A, B]] = []

    def make(a: A, b: B) -> C:
        called.append((a, b))
        return C()

    functoid = Functoid.of(make)
    assert shapes(functoid) == [required("a", A_KEY), required("b", B_KEY)]
    assert functoid.dependencies() == (A_KEY, B_KEY)
    assert not functoid.is_async
    assert not called


def test_a_lambda_without_parameters_is_a_functoid() -> None:
    functoid = Functoid.of(lambda: 7)
    assert functoid.params == ()
    assert functoid.call({}) == 7


def test_a_plain_class_is_read_through_its_constructor() -> None:
    class Service:
        def __init__(self, a: A, b: B) -> None:
            self.a, self.b = a, b

    functoid = Functoid.of(Service)
    assert shapes(functoid) == [required("a", A_KEY), required("b", B_KEY)]
    a, b = A(), B()
    made = functoid.call({"a": a, "b": b})
    assert isinstance(made, Service) and made.a is a and made.b is b


def test_a_class_without_a_constructor_has_no_parameters() -> None:
    assert Functoid.of(A).params == ()
    assert isinstance(Functoid.of(A).call({}), A)


def test_a_dataclass_is_read_without_its_fields_that_are_not_in_init() -> None:
    @dataclass
    class Service:
        a: A
        b: B | None
        cache: dict[str, int] = field(init=False, default_factory=dict)
        retries: int = 3

    functoid = Functoid.of(Service)
    assert shapes(functoid) == [
        required("a", A_KEY),
        ("b", B_KEY, Passing.KEYWORD, True, False),
        ("retries", DIKey.of(int), Passing.KEYWORD, True, True),
    ]
    a = A()
    assert functoid.call({"a": a}) == Service(a, None)


def test_a_class_with_only_new_is_read_through_new() -> None:
    class Service:
        a: A

        def __new__(cls, a: A) -> "Service":
            made = super().__new__(cls)
            made.a = a
            return made

    functoid = Functoid.of(Service)
    assert shapes(functoid) == [required("a", A_KEY)]
    a = A()
    assert functoid.call({"a": a}).a is a


def test_a_class_with_new_and_init_is_read_through_init() -> None:
    class Service:
        def __new__(cls, *args: object, **kwargs: object) -> "Service":
            assert not args and list(kwargs) == ["a"]
            return super().__new__(cls)

        def __init__(self, a: A) -> None:
            self.a = a

    functoid = Functoid.of(Service)
    assert shapes(functoid) == [required("a", A_KEY)]
    a = A()
    assert functoid.call({"a": a}).a is a


def test_keyword_only_and_positional_only_parameters_of_a_constructor() -> None:
    class Service:
        def __init__(self, a: A, /, b: B, *, c: C) -> None:
            self.got = (a, b, c)

    functoid = Functoid.of(Service)
    assert shapes(functoid) == [
        ("a", A_KEY, Passing.POSITIONAL, False, False),
        required("b", B_KEY),
        required("c", C_KEY),
    ]
    a, b, c = A(), B(), C()
    assert functoid.call({"a": a, "b": b, "c": c}).got == (a, b, c)


def test_the_first_parameter_of_a_constructor_need_not_be_called_self() -> None:
    class Service:
        def __init__(this, a: A) -> None:
            this.a = a

    assert shapes(Functoid.of(Service)) == [required("a", A_KEY)]


def test_the_call_of_a_metaclass_counts_if_it_names_parameters() -> None:
    class Registering(type):
        def __call__(cls, a: A) -> object:
            return ("registered", super().__call__(), a)

    class Tracing(type):
        def __call__(cls, *args: object, **kwargs: object) -> object:
            return super().__call__(*args, **kwargs)

    class Registered(metaclass=Registering):
        pass

    class Traced(metaclass=Tracing):
        def __init__(self, b: B) -> None:
            self.b = b

    a, b = A(), B()
    assert shapes(Functoid.of(Registered)) == [required("a", A_KEY)]
    assert untyped(Functoid.of(Registered).call({"a": a}))[2] is a
    assert shapes(Functoid.of(Traced)) == [required("b", B_KEY)]
    assert untyped(Functoid.of(Traced).call({"b": b})).b is b


def test_a_class_that_cannot_be_constructed_is_refused() -> None:
    class Abstract(abc.ABC):
        @abc.abstractmethod
        def run(self) -> None: ...

    class Interface(Protocol):
        def run(self) -> None: ...

    class Concrete(Abstract, Interface):
        def run(self) -> None:
            pass

    for cls in (Abstract, Interface):
        error = refusal(cls)
        assert error.problems == (
            f"{callable_name(cls)} is an abstract class or a protocol and cannot be constructed: "
            "bind a class that implements it",
        )
    assert Functoid.of(Concrete).params == ()
    assert isinstance(Functoid.of(Concrete).call({}), Concrete)


def test_an_enum_class_is_refused_for_its_unannotated_parameters() -> None:
    assert "the parameter 'value' has no annotation" in str(refusal(Passing))


def test_a_parameterised_generic_class_is_read_as_the_class() -> None:
    class Box[T]:
        def __init__(self, a: A) -> None:
            self.a = a

    functoid = Functoid.of(Box[int])
    assert shapes(functoid) == [required("a", A_KEY)]
    assert isinstance(functoid.call({"a": A()}), Box)
    assert functoid.name == f"{MODULE}.{Box.__qualname__}"


class Maker:
    def __init__(self, prefix: str) -> None:
        self.prefix = prefix

    def make(self, a: A) -> tuple[str, A]:
        return (self.prefix, a)

    @classmethod
    def create(cls, b: B) -> tuple[type, B]:
        return (cls, b)

    @staticmethod
    def build(c: C) -> C:
        return c

    def __call__(self, a: A, *, b: B) -> tuple[str, A, B]:
        return (self.prefix, a, b)


def test_a_bound_method_is_read_without_its_receiver() -> None:
    functoid = Functoid.of(Maker("p").make)
    assert shapes(functoid) == [required("a", A_KEY)]
    a = A()
    assert functoid.call({"a": a}) == ("p", a)


def test_a_class_method_and_a_static_method_are_read() -> None:
    b, c = B(), C()
    assert shapes(Functoid.of(Maker.create)) == [required("b", B_KEY)]
    assert Functoid.of(Maker.create).call({"b": b}) == (Maker, b)
    assert shapes(Functoid.of(Maker.build)) == [required("c", C_KEY)]
    assert Functoid.of(Maker.build).call({"c": c}) is c


def test_a_callable_object_is_read_through_call() -> None:
    functoid = Functoid.of(Maker("p"))
    assert shapes(functoid) == [required("a", A_KEY), required("b", B_KEY)]
    a, b = A(), B()
    assert functoid.call({"a": a, "b": b}) == ("p", a, b)


def three(a: A, b: B, c: C) -> tuple[A, B, C]:
    return (a, b, c)


def test_a_partial_leaves_out_what_it_has_bound() -> None:
    a, b, c = A(), B(), C()
    by_position = Functoid.of(functools.partial(three, a))
    assert shapes(by_position) == [required("b", B_KEY), required("c", C_KEY)]
    assert by_position.call({"b": b, "c": c}) == (a, b, c)

    by_name = Functoid.of(functools.partial(three, b=b))
    assert shapes(by_name) == [required("a", A_KEY), required("c", C_KEY)]
    assert by_name.call({"a": a, "c": c}) == (a, b, c)

    nested = Functoid.of(functools.partial(functools.partial(three, a), c=c))
    assert shapes(nested) == [required("b", B_KEY)]
    assert nested.call({"b": b}) == (a, b, c)


def test_a_partial_of_a_class_and_of_positional_only_parameters() -> None:
    class Service:
        def __init__(self, a: A, b: B, /, c: C) -> None:
            self.got = (a, b, c)

    a, b, c = A(), B(), C()
    functoid = Functoid.of(functools.partial(Service, a))
    assert shapes(functoid) == [
        ("b", B_KEY, Passing.POSITIONAL, False, False),
        required("c", C_KEY),
    ]
    assert functoid.call({"b": b, "c": c}).got == (a, b, c)


def test_a_partial_that_does_not_fit_is_refused() -> None:
    error = refusal(functools.partial(untyped(three), nope=1))
    assert f"the partial application of {MODULE}.three does not fit it" in str(error)


@pytest.mark.skipif(sys.version_info < (3, 14), reason="functools.Placeholder is new in 3.14")
def test_a_placeholder_of_a_partial_stays_a_positional_parameter() -> None:
    placeholder: Any = vars(functools)["Placeholder"]
    a, b, c = A(), B(), C()
    functoid = Functoid.of(functools.partial(three, placeholder, b))
    assert shapes(functoid) == [
        ("a", A_KEY, Passing.POSITIONAL, False, False),
        required("c", C_KEY),
    ]
    assert functoid.call({"a": a, "c": c}) == (a, b, c)


def test_variadic_parameters_are_ignored() -> None:
    def make(a: A, *args: int, b: B, **kwargs: str) -> tuple[A, B, tuple[int, ...], dict[str, str]]:
        return (a, b, args, kwargs)

    functoid = Functoid.of(make)
    assert shapes(functoid) == [required("a", A_KEY), required("b", B_KEY)]
    a, b = A(), B()
    assert functoid.call({"a": a, "b": b}) == (a, b, (), {})


def test_unannotated_variadic_parameters_are_ignored_too() -> None:
    assert Functoid.of(lambda *args, **kwargs: (args, kwargs)).params == ()


def test_a_decorated_function_is_read_through_its_wrapper() -> None:
    def logged[**P, R](fn: Callable[P, R]) -> Callable[P, R]:
        @functools.wraps(fn)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            return fn(*args, **kwargs)

        return wrapper

    @logged
    def make(a: A) -> A:
        return a

    functoid = Functoid.of(make)
    assert shapes(functoid) == [required("a", A_KEY)]
    assert functoid.name.endswith(".make")


def test_an_object_that_wraps_a_function_is_read_through_what_it_wraps() -> None:
    @functools.cache
    def cached(a: A, b: B | None = None) -> tuple[A, B | None]:
        return (a, b)

    class Traced:
        def __init__(self, fn: Callable[..., object]) -> None:
            functools.update_wrapper(self, fn)
            self.fn = fn

        def __call__(self, *args: object, **kwargs: object) -> object:
            return self.fn(*args, **kwargs)

    a = A()
    for fn in (cached, Traced(three), functools.partial(Traced(three), c=C())):
        functoid = Functoid.of(fn)
        assert shapes(functoid)[0] == required("a", A_KEY), fn
        assert functoid.name == callable_name(fn)
    assert Functoid.of(cached).name.endswith(".cached")
    assert Functoid.of(cached).call({"a": a}) == (a, None)
    assert Functoid.of(Traced(three)).name == f"{MODULE}.three"
    origin = Functoid.of(Traced(three)).origin
    assert origin is not None and origin.file == __file__


# ---- names and origins ----


def test_a_functoid_is_named_after_its_callable() -> None:
    assert Functoid.of(three).name == f"{MODULE}.three"
    assert Functoid.of(A).name == f"{MODULE}.A"
    assert Functoid.of(Maker("p").make).name == f"{MODULE}.Maker.make"
    assert Functoid.of(Maker.create).name == f"{MODULE}.Maker.create"
    assert Functoid.of(Maker("p")).name == f"{MODULE}.Maker"
    assert Functoid.of(functools.partial(three, A())).name == f"{MODULE}.three"
    assert Functoid.of(lambda: 1).name.endswith(".<locals>.<lambda>")
    assert callable_name(three) == f"{MODULE}.three"


def test_a_functoid_knows_where_its_callable_is_defined() -> None:
    line = here(2)

    def make() -> int:
        return 1

    assert Functoid.of(make).origin == Origin(__file__, line)
    assert Functoid.of(functools.partial(make)).origin == Origin(__file__, line)
    origin = Functoid.of(A).origin
    assert origin is not None and origin.file == __file__
    assert Functoid.pure(1).origin is None


def test_a_functoid_is_rendered_with_its_parameters() -> None:
    def make(a: A, b: B | None, c: Annotated[C, Id("main")]) -> int:
        raise NotImplementedError

    functoid = Functoid.of(make).add_dependency(key_of(int))
    assert str(functoid) == f"{functoid.name}(A, B?, C@main, +int)"
    assert repr(functoid) == f"Functoid({functoid})"


# ---- optional parameters ----


def test_the_four_combinations_of_default_and_none() -> None:
    marker = B()

    def make(
        plain: A,
        with_default: B = marker,
        nullable: B | None = None,
        *,
        nullable_without_default: C | None,
    ) -> int:
        raise NotImplementedError

    params = {param.name: param for param in Functoid.of(make).params}
    assert params["plain"] == Param("plain", A_KEY, Passing.KEYWORD, False, False, None)
    assert params["with_default"] == Param(
        "with_default", B_KEY, Passing.KEYWORD, True, True, marker
    )
    assert params["nullable"] == Param("nullable", B_KEY, Passing.KEYWORD, True, True, None)
    assert params["nullable_without_default"] == Param(
        "nullable_without_default", C_KEY, Passing.KEYWORD, True, False, None
    )


def test_both_spellings_of_an_optional_parameter_are_the_same() -> None:
    def new(a: A | None, b: None | B) -> int:
        raise NotImplementedError

    def classic(a: A, b: B) -> int:
        raise NotImplementedError

    classic.__annotations__.update(a=old("Optional")[A], b=old("Union")[None, B])

    assert shapes(Functoid.of(new)) == shapes(Functoid.of(classic))
    assert shapes(Functoid.of(new)) == [
        ("a", A_KEY, Passing.KEYWORD, True, False),
        ("b", B_KEY, Passing.KEYWORD, True, False),
    ]


def test_annotated_names_the_dependency_of_a_parameter() -> None:
    def make(a: Annotated[A, Id("main")], b: Annotated[B, "documentation"]) -> int:
        raise NotImplementedError

    assert shapes(Functoid.of(make)) == [required("a", DIKey.of(A, "main")), required("b", B_KEY)]


def test_both_nestings_of_optional_and_annotated() -> None:
    def make(
        inside: Annotated[A | None, Id("x")],
        around: Annotated[A, Id("x")] | None,
        classic: A,
        doubly: Annotated[Annotated[A, Id("x")] | None, "documentation"],
    ) -> int:
        raise NotImplementedError

    make.__annotations__["classic"] = old("Optional")[Annotated[A, Id("x")]]

    named: DIKey[object] = DIKey.of(A, "x")
    assert shapes(Functoid.of(make)) == [
        (name, named, Passing.KEYWORD, True, False)
        for name in ("inside", "around", "classic", "doubly")
    ]


def test_a_union_of_several_types_is_refused() -> None:
    def make(a: A | B, b: A | B | None, c: Annotated[A | B | None, Id("x")]) -> int:
        raise NotImplementedError

    error = refusal(make)
    name = callable_name(make)
    assert error.problems == (
        f"{name}: the parameter 'a' cannot be injected: the union A | B is not a key: "
        "a component has one type, and only a parameter can be optional (X | None)",
        f"{name}: the parameter 'b' cannot be injected: A | B | None is a union of several types: "
        "an optional parameter has one type besides None",
        f"{name}: the parameter 'c' cannot be injected: A | B | None is a union of several types: "
        "an optional parameter has one type besides None",
    )


def test_an_unnamed_logger_is_a_candidate_for_automatic_injection() -> None:
    def make(log: logging.Logger, named: Annotated[logging.Logger, Id("audit")], a: A) -> int:
        raise NotImplementedError

    assert [param.auto_logger for param in Functoid.of(make).params] == [True, False, False]


# ---- annotations that are strings ----


def test_string_annotations_are_resolved() -> None:
    def make(a: "A", b: "B | None", c: "list[C]", d: list["C"]) -> "int":
        raise NotImplementedError

    assert shapes(Functoid.of(make)) == [
        required("a", A_KEY),
        ("b", B_KEY, Passing.KEYWORD, True, False),
        required("c", key_of(list[C])),
        required("d", key_of(list[C])),
    ]


def test_an_unresolvable_annotation_of_the_result_does_not_matter() -> None:
    def make(a: "A") -> int:
        raise NotImplementedError

    make.__annotations__["return"] = "Undefined"
    assert shapes(Functoid.of(make)) == [required("a", A_KEY)]


_FUTURE_SOURCE = """
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Annotated, Optional

from izumi.distage import Id


class Dep:
    pass


class Service:
    def __init__(self, dep: Dep, maybe: Dep | None, named: Annotated[Dep, Id("n")], log: logging.Logger):
        self.dep = dep


@dataclass
class Record:
    dep: Dep
    maybe: Optional[Dep] = None
    cache: dict[str, Dep] = field(init=False, default_factory=dict)


def make(dep: Dep, deps: list[Dep], *, flag: bool = False) -> Service:
    raise NotImplementedError


async def make_async(dep: Dep) -> Service:
    raise NotImplementedError


def broken(dep: Dep, missing: Undefined, other) -> Unknown:
    raise NotImplementedError


class Late:
    def __init__(self, later: Later) -> None:
        self.later = later


class Later:
    pass
"""


@pytest.fixture
def future_module() -> Iterator[types.ModuleType]:
    """A real module that was compiled with `from __future__ import annotations`."""
    name = "tests_definition_future_annotations"
    module = types.ModuleType(name)
    sys.modules[name] = module
    try:
        exec(compile(_FUTURE_SOURCE, f"{name}.py", "exec"), module.__dict__)
        yield module
    finally:
        del sys.modules[name]


def test_a_module_with_postponed_annotations_is_injected(future_module: types.ModuleType) -> None:
    dep: DIKey[object] = key_of(future_module.Dep)
    assert shapes(Functoid.of(future_module.Service)) == [
        required("dep", dep),
        ("maybe", dep, Passing.KEYWORD, True, False),
        required("named", dep.named("n")),
        required("log", key_of(logging.Logger)),
    ]
    assert shapes(Functoid.of(future_module.Record)) == [
        required("dep", dep),
        ("maybe", dep, Passing.KEYWORD, True, True),
    ]
    assert shapes(Functoid.of(future_module.make)) == [
        required("dep", dep),
        required("deps", key_of(sub(list, future_module.Dep))),
        ("flag", key_of(bool), Passing.KEYWORD, True, True),
    ]
    assert Functoid.of(future_module.make_async).is_async
    assert shapes(Functoid.of(future_module.Late)) == [
        required("later", key_of(future_module.Later))
    ]


def test_postponed_annotations_that_cannot_be_resolved_are_refused_by_parameter(
    future_module: types.ModuleType,
) -> None:
    error = refusal(future_module.broken)
    name = "tests_definition_future_annotations.broken"
    assert error.problems == (
        f"{name}: the parameter 'missing' has an annotation that cannot be resolved "
        "(NameError: name 'Undefined' is not defined)",
        f"{name}: the parameter 'other' has no annotation, "
        "so it is not known which component it receives",
    )


_LAZY_SOURCE = """
class Dep:
    pass


def fine(dep: Dep, late: Late) -> Unknown:
    raise NotImplementedError


def broken(dep: Dep, missing: Undefined, late: Late) -> Unknown:
    raise NotImplementedError


class Late:
    pass
"""


@pytest.mark.skipif(sys.version_info < (3, 14), reason="annotations are evaluated lazily from 3.14")
def test_lazily_evaluated_annotations_are_resolved_or_refused_by_parameter() -> None:
    name = "tests_definition_lazy_annotations"
    module = types.ModuleType(name)
    sys.modules[name] = module
    try:
        exec(compile(_LAZY_SOURCE, f"{name}.py", "exec"), module.__dict__)
        assert shapes(Functoid.of(module.fine)) == [
            required("dep", key_of(module.Dep)),
            required("late", key_of(module.Late)),
        ]
        error = refusal(module.broken)
    finally:
        del sys.modules[name]
    assert len(error.problems) == 1
    assert error.problems[0].startswith(
        f"{name}.broken: the parameter 'missing' has an annotation that cannot be resolved (NameError"
    )


# ---- what is refused ----


def test_a_parameter_without_an_annotation_is_refused_and_never_skipped() -> None:
    def make(a: A, b, c=3):
        raise NotImplementedError

    error = refusal(make)
    name = callable_name(make)
    assert error.problems == (
        f"{name}: the parameter 'b' has no annotation, so it is not known which component it receives",
        f"{name}: the parameter 'c' has no annotation, so it is not known which component it receives",
    )
    assert error.key is None


def test_a_lambda_with_parameters_is_refused() -> None:
    error = refusal(lambda a: a)
    assert "<lambda>: the parameter 'a' has no annotation" in str(error)


def test_an_annotation_that_cannot_be_resolved_is_refused() -> None:
    def make(a: int) -> int:
        raise NotImplementedError

    make.__annotations__["a"] = "Undefined"
    error = refusal(make)
    assert error.problems == (
        f"{callable_name(make)}: the parameter 'a' has an annotation that cannot be resolved "
        "(NameError: name 'Undefined' is not defined)",
    )


@pytest.mark.parametrize(
    ("annotation", "reason"),
    [
        (Any, "Any is not a key"),
        (object, "object is not a key"),
        (None, "None is not a key"),
        (A | B, r"the union A \| B is not a key"),
        (42, "42 is not a type"),
    ],
)
def test_an_annotation_that_is_not_a_key_is_refused(annotation: object, reason: str) -> None:
    def make(a: A, bad: int) -> int:
        raise NotImplementedError

    make.__annotations__["bad"] = annotation
    with pytest.raises(
        DefinitionError, match=f"make: the parameter 'bad' cannot be injected: {reason}"
    ):
        Functoid.of(make)


def test_a_refusal_points_at_the_line_of_the_caller() -> None:
    line = here(2)
    with pytest.raises(DefinitionError) as raised:
        Functoid.of(lambda a: a)
    assert raised.value.origin == Origin(__file__, line)
    assert str(raised.value).startswith(f"{this_file(__file__)}:{line}: ")


def test_a_callable_whose_signature_cannot_be_read_is_refused() -> None:
    assert "the signature of builtins.getattr cannot be read" in str(refusal(getattr))
    assert "the signature of builtins.str cannot be read" in str(refusal(str))


def test_what_is_not_callable_is_refused() -> None:
    assert str(refusal(42)).endswith("42 is not callable")
    assert "is not callable" in str(refusal(A()))


def test_a_generator_function_is_refused_as_a_resource() -> None:
    def generate(a: A) -> Iterator[A]:
        yield a

    async def generate_async(a: A) -> AsyncIterator[A]:
        yield a

    for fn in (generate, generate_async, functools.partial(generate)):
        error = refusal(fn)
        assert f"{callable_name(fn)} is a generator function: it is a resource" in str(error)
        assert "Lifecycle.from_generator" in str(error)


def test_callables_are_classified_by_their_declaration() -> None:
    async def coroutine() -> int:
        return 1

    def generator() -> Iterator[int]:
        yield 1

    async def async_generator() -> AsyncIterator[int]:
        yield 1

    class AsyncCallable:
        async def __call__(self) -> int:
            return 1

    assert callable_kind(three) is CallableKind.PLAIN
    assert callable_kind(A) is CallableKind.PLAIN
    assert callable_kind(coroutine) is CallableKind.COROUTINE
    assert callable_kind(functools.partial(coroutine)) is CallableKind.COROUTINE
    assert callable_kind(AsyncCallable()) is CallableKind.COROUTINE
    assert callable_kind(generator) is CallableKind.GENERATOR
    assert callable_kind(async_generator) is CallableKind.ASYNC_GENERATOR


# ---- calling ----


def test_call_passes_every_argument_by_the_mode_of_its_parameter() -> None:
    def make(a: A, /, b: B, *, c: C) -> tuple[A, B, C]:
        return (a, b, c)

    a, b, c = A(), B(), C()
    assert Functoid.of(make).call({"c": c, "a": a, "b": b}) == (a, b, c)


def test_an_absent_keyword_parameter_with_a_default_gets_its_default() -> None:
    marker = B()
    seen: list[dict[str, object]] = []

    def make(b: B = marker, **kwargs: object) -> B:
        seen.append(kwargs)
        return b

    assert Functoid.of(make).call({}) is marker
    other = B()
    assert Functoid.of(make).call({"b": other}) is other
    assert seen == [{}, {}]


def test_an_absent_parameter_without_a_default_gets_none() -> None:
    def make(a: A | None, /, b: B | None, *, c: C | None) -> tuple[A | None, B | None, C | None]:
        return (a, b, c)

    assert Functoid.of(make).call({}) == (None, None, None)
    b = B()
    assert Functoid.of(make).call({"b": b}) == (None, b, None)


def test_an_absent_positional_parameter_gets_its_default_explicitly() -> None:
    marker = A()

    def make(a: A = marker, b: B | None = None, /, c: C | None = None) -> tuple[object, ...]:
        return (a, b, c)

    assert Functoid.of(make).call({}) == (marker, None, None)
    b = B()
    assert Functoid.of(make).call({"b": b}) == (marker, b, None)


def test_a_present_none_is_passed_as_a_value() -> None:
    marker = B()

    def make(b: B | None = marker) -> B | None:
        return b

    assert Functoid.of(make).call({"b": None}) is None


def test_a_missing_required_argument_is_an_assertion() -> None:
    with pytest.raises(AssertionError, match="no argument for the parameter 'b'"):
        Functoid.of(three).call({"a": A(), "c": C()})


def test_an_argument_without_a_parameter_is_an_assertion() -> None:
    with pytest.raises(AssertionError, match="has no parameters \\['zzz'\\]"):
        Functoid.of(lambda: 1).call({"zzz": 1})


def test_an_exception_of_the_callable_propagates_unchanged() -> None:
    def fail() -> int:
        raise ValueError("boom")

    with pytest.raises(ValueError, match="boom"):
        Functoid.of(fail).call({})


# ---- asynchronous callables ----


async def make_async(a: A) -> tuple[str, A]:
    await asyncio.sleep(0)
    return ("made", a)


def test_an_async_function_gives_an_awaitable() -> None:
    functoid = Functoid.of(make_async)
    assert functoid.is_async
    assert shapes(functoid) == [required("a", A_KEY)]
    a = A()
    pending: Any = functoid.call({"a": a})
    assert isinstance(pending, Awaitable)
    assert run(pending) == ("made", a)


def test_async_methods_partials_and_callable_objects_are_async() -> None:
    class Worker:
        async def make(self, a: A) -> A:
            return a

        async def __call__(self, a: A) -> A:
            return a

    a = A()
    for fn in (
        Worker().make,
        Worker(),
        functools.partial(Worker().make),
        functools.partial(Worker()),
    ):
        functoid = Functoid.of(fn)
        assert functoid.is_async, fn
        assert run(functoid.call({"a": a})) is a


def test_a_coroutine_from_a_callable_that_is_not_async_is_refused_when_called() -> None:
    functoid = Functoid.of(lambda: make_async(A()))
    assert not functoid.is_async
    with pytest.raises(DefinitionError, match="returned a coroutine, but it is not declared with"):
        functoid.call({})


# ---- combinators ----


def test_map_transforms_the_result_and_keeps_the_parameters() -> None:
    base = Functoid.of(three)
    mapped = base.map(lambda made: len(made))
    assert untyped(mapped) is not base
    assert mapped.params == base.params and mapped.name == base.name
    assert mapped.call({"a": A(), "b": B(), "c": C()}) == 3
    assert isinstance(base.call({"a": A(), "b": B(), "c": C()}), tuple)
    assert mapped.map(lambda n: n + 1).call({"a": A(), "b": B(), "c": C()}) == 4


def test_map_of_an_async_functoid_receives_the_awaited_result() -> None:
    mapped = Functoid.of(make_async).map(lambda made: made[0].upper())
    assert mapped.is_async
    assert run(mapped.call({"a": A()})) == "MADE"


def test_map_async_makes_the_functoid_async() -> None:
    async def double(n: int) -> int:
        await asyncio.sleep(0)
        return n * 2

    from_sync = Functoid.of(lambda: 2).map_async(double)
    assert from_sync.is_async
    assert run(from_sync.call({})) == 4

    async def two() -> int:
        return 2

    from_async = Functoid.of(two).map_async(double).map(lambda n: n + 1)
    assert run(from_async.call({})) == 5


def test_pure_needs_nothing_and_gives_the_value() -> None:
    value = A()
    functoid = Functoid.pure(value)
    assert functoid.params == () and functoid.dependencies() == ()
    assert not functoid.is_async
    assert functoid.call({}) is value
    assert functoid.name == "value"


def test_annotate_arg_names_the_dependency_of_one_parameter() -> None:
    def make(primary: A, replica: A) -> tuple[A, A]:
        return (primary, replica)

    base = Functoid.of(make)
    named = base.annotate_arg("primary", "p").annotate_arg("replica", "r")
    assert named.dependencies() == (DIKey.of(A, "p"), DIKey.of(A, "r"))
    assert base.dependencies() == (A_KEY,)
    p, r = A(), A()
    assert named.call({"primary": p, "replica": r}) == (p, r)
    assert named.annotate_arg("primary", "other").params[0].key == DIKey.of(A, "other")


def test_annotate_arg_refuses_an_unknown_parameter() -> None:
    line = here(2)
    with pytest.raises(DefinitionError) as raised:
        Functoid.of(three).annotate_arg("d", "x")
    assert raised.value.problems == (f"{MODULE}.three has no parameter 'd' (it has: a, b, c)",)
    assert raised.value.origin == Origin(__file__, line)
    with pytest.raises(DefinitionError, match=r"has no parameter 'x' \(it has: none\)"):
        Functoid.pure(1).annotate_arg("x", "y")


def test_annotate_arg_refuses_an_added_dependency_and_an_empty_name() -> None:
    functoid = Functoid.of(three).add_dependency(key_of(int))
    with pytest.raises(DefinitionError, match="is an added dependency: name its key instead"):
        functoid.annotate_arg("+int", "x")
    with pytest.raises(DefinitionError, match="is empty"):
        functoid.annotate_arg("a", "")


def test_add_dependency_orders_construction_without_passing_anything() -> None:
    base = Functoid.of(lambda: "made")
    extended = base.add_dependency(A_KEY, DIKey.of(B, "x"))
    assert base.params == ()
    assert extended.params == (
        Param("+A", A_KEY, Passing.NOT_PASSED, False, False, None),
        Param("+B@x", DIKey.of(B, "x"), Passing.NOT_PASSED, False, False, None),
    )
    assert extended.dependencies() == (A_KEY, DIKey.of(B, "x"))
    assert extended.call({"+A": A(), "+B@x": B()}) == "made"
    assert extended.add_dependency(A_KEY).params == extended.params


def test_dependencies_lists_every_key_once_in_order() -> None:
    def make(first: B, second: A, third: B, fourth: Annotated[B, Id("x")]) -> int:
        raise NotImplementedError

    assert Functoid.of(make).dependencies() == (B_KEY, A_KEY, DIKey.of(B, "x"))


def test_a_functoid_is_immutable() -> None:
    functoid = Functoid.of(three)
    for attribute in ("params", "name", "is_async"):
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(functoid, attribute, None)
    with pytest.raises(dataclasses.FrozenInstanceError):
        untyped(functoid.params[0]).key = B_KEY
    assert isinstance(functoid.params, tuple)


def test_functoids_are_compared_by_identity() -> None:
    assert Functoid.of(three) != Functoid.of(three)
    functoid = Functoid.of(three)
    assert functoid == functoid and len({functoid, functoid}) == 1


# ---- the constructors for lifecycles and modifications ----


def test_of_generator_gives_the_generator_that_nothing_has_advanced() -> None:
    started: list[bool] = []

    def generate(a: A) -> Iterator[A]:
        started.append(True)
        yield a

    functoid = Functoid.of_generator(generate)
    assert shapes(functoid) == [required("a", A_KEY)]
    a = A()
    generator: Any = functoid.call({"a": a})
    assert not started
    assert list(generator) == [a]


def test_of_generator_refuses_what_is_not_a_generator_function() -> None:
    with pytest.raises(DefinitionError, match=f"{MODULE}.three is not a generator function"):
        Functoid.of_generator(untyped(three))


def test_of_modifier_gives_the_first_parameter_the_modified_key() -> None:
    def modify(component, b: B, flag: bool = False):
        return (component, b, flag)

    functoid = Functoid.of_modifier(modify, A_KEY)
    assert functoid.params[0] == Param("component", A_KEY, Passing.KEYWORD, False, False, None)
    assert shapes(functoid)[1:] == [
        required("b", B_KEY),
        ("flag", key_of(bool), Passing.KEYWORD, True, True),
    ]
    a, b = A(), B()
    assert functoid.call({"component": a, "b": b}) == (a, b, False)
    assert Functoid.of_modifier(lambda component: component, A_KEY).call({"component": a}) is a


def test_of_modifier_ignores_the_annotation_of_the_first_parameter() -> None:
    def modify(component: int, b: B) -> int:
        raise NotImplementedError

    modify.__annotations__["component"] = "Undefined | None"
    functoid = Functoid.of_modifier(modify, A_KEY)
    assert shapes(functoid) == [required("component", A_KEY), required("b", B_KEY)]

    async def modify_async(component: A, /) -> A:
        return component

    positional = Functoid.of_modifier(modify_async, A_KEY)
    assert positional.is_async
    assert shapes(positional) == [("component", A_KEY, Passing.POSITIONAL, False, False)]


def test_of_modifier_refuses_what_of_refuses_for_the_other_parameters() -> None:
    with pytest.raises(DefinitionError, match="the parameter 'b' has no annotation"):
        Functoid.of_modifier(lambda component, b: (component, b), A_KEY)


def test_of_modifier_refuses_a_callable_without_a_parameter() -> None:
    with pytest.raises(DefinitionError, match="has no parameter to receive the A it modifies"):
        Functoid.of_modifier(lambda: 1, A_KEY)
    with pytest.raises(DefinitionError, match="has no parameter to receive the A it modifies"):
        Functoid.of_modifier(lambda *args: args, A_KEY)


# ---- corrections after the review ----


def test_added_dependencies_that_render_alike_are_all_kept() -> None:
    def scope() -> type:
        class Service:
            pass

        return Service

    first, second = key_of(scope()), key_of(scope())
    assert first != second and str(first) == str(second)
    functoid = Functoid.of(lambda: "made").add_dependency(first, second, first)
    assert functoid.dependencies() == (first, second)
    names = [param.name for param in functoid.params]
    assert names[0] == "+Service" and len(set(names)) == 2
    assert functoid.add_dependency(second, first).params == functoid.params
    assert functoid.call({names[0]: 1, names[1]: 2}) == "made"


def test_an_added_dependency_is_kept_beside_a_parameter_of_the_same_key() -> None:
    functoid = Functoid.of(three).add_dependency(A_KEY)
    assert [param.name for param in functoid.params] == ["a", "b", "c", "+A"]


def test_an_annotation_that_raises_when_it_is_evaluated_is_refused_by_parameter() -> None:
    def make(a: A, dep: int) -> int:
        raise NotImplementedError

    make.__annotations__["dep"] = "1 / 0"
    assert refusal(make).problems == (
        f"{callable_name(make)}: the parameter 'dep' has an annotation that cannot be resolved "
        "(ZeroDivisionError: division by zero)",
    )


_FAILING_LAZY_SOURCE = """
class Dep:
    pass


def make(dep: 1 / 0):
    raise NotImplementedError


def broken(dep: Dep, failing: 1 / 0) -> Dep:
    raise NotImplementedError


def without_parameters() -> 1 / 0:
    return "made"


class Broken:
    def __init__(self, failing: [].missing) -> None:
        pass

    def method(self, failing: [].missing) -> None:
        pass

    def __call__(self, failing: [].missing) -> None:
        pass
"""


@pytest.mark.skipif(sys.version_info < (3, 14), reason="annotations are evaluated lazily from 3.14")
def test_a_lazily_evaluated_annotation_that_raises_is_refused_by_parameter() -> None:
    name = "tests_definition_failing_lazy_annotations"
    module = types.ModuleType(name)
    sys.modules[name] = module
    try:
        exec(compile(_FAILING_LAZY_SOURCE, f"{name}.py", "exec"), module.__dict__)
        assert Functoid.of(module.without_parameters).call({}) == "made"
        made = refusal(module.make)
        broken = refusal(module.broken)
        instance = object.__new__(module.Broken)
        of_class = [refusal(fn) for fn in (module.Broken, instance.method, instance)]
        modifier = Functoid.of_modifier(module.make, A_KEY)
    finally:
        del sys.modules[name]
    division = "ZeroDivisionError: division by zero, raised while the annotations were evaluated"
    assert made.problems == (
        f"{name}.make: the parameter 'dep' has an annotation that cannot be resolved ({division})",
    )
    # the annotations of one function are evaluated together: which of them raised is not known
    assert broken.problems == tuple(
        f"{name}.broken: the parameter {parameter!r} has an annotation that cannot be resolved "
        f"({division})"
        for parameter in ("dep", "failing")
    )
    for error in of_class:
        assert len(error.problems) == 1
        assert (
            "the parameter 'failing' has an annotation that cannot be resolved (AttributeError"
            in (error.problems[0])
        )
    assert shapes(modifier) == [required("dep", A_KEY)]


def test_a_wrapper_chain_that_cannot_be_followed_is_refused() -> None:
    def looped(a: A) -> A:
        return a

    untyped(looped).__wrapped__ = looped

    class Looped:
        def __init__(self) -> None:
            self.__wrapped__ = self

        def __call__(self, a: A) -> A:
            return a

    for fn in (looped, Looped(), functools.partial(Looped())):
        error = refusal(fn)
        assert "cannot be read" in error.problems[0] or "cannot be followed" in error.problems[0]
    assert callable_name(Looped()).endswith("Looped")
