"""Functoids: callables together with the list of what they need."""

from __future__ import annotations

import enum
import functools
import inspect
import logging
import sys
import types
import typing
from collections.abc import AsyncIterator, Awaitable, Callable, Coroutine, Iterator, Mapping
from dataclasses import dataclass, replace
from typing import Any, Generic, TypeVar, overload

from izumi.distage.keys import (
    DefinitionError,
    DIKey,
    is_annotated,
    is_union,
    key_of,
    split_optional,
)
from izumi.distage.origin import Origin

if sys.version_info >= (3, 14):
    import annotationlib

    def _bare(function: object) -> types.FunctionType | None:
        """A copy of a function written in Python, without its annotations."""
        if not isinstance(function, types.FunctionType):
            return None
        bare = types.FunctionType(
            function.__code__,
            function.__globals__,
            function.__name__,
            function.__defaults__,
            function.__closure__,
        )
        bare.__kwdefaults__ = function.__kwdefaults__
        return bare

    def _without_annotations(target: object) -> Callable[..., object] | None:
        """A callable with the parameters of `target` and no annotations, if there is a function."""
        if isinstance(target, types.MethodType):
            function = _bare(_unwrapped(target.__func__))
            return None if function is None else types.MethodType(function, target.__self__)
        wrapped = _unwrapped(target)
        if isinstance(wrapped, types.FunctionType):
            return _bare(wrapped)
        if wrapped is target and not isinstance(target, type) and not inspect.isroutine(target):
            # an object with __call__
            function = _bare(getattr(type(target), _CALL))
            return None if function is None else types.MethodType(function, target)
        return None

    def _signature(target: Callable[..., object]) -> inspect.Signature:
        try:
            # The annotations are not needed here. As strings they do not depend on what the
            # names in them mean.
            return inspect.signature(target, annotation_format=annotationlib.Format.STRING)
        except Exception:
            # An annotation raises even so, as `1 / 0` does: read the parameters without them.
            bare = _without_annotations(target)
            if bare is None:
                raise
            return inspect.signature(bare)

    def _raw_annotations(owner: Callable[..., object]) -> dict[str, object]:
        try:
            # keeps what can be evaluated, with the names of enclosing scopes
            return dict(
                annotationlib.get_annotations(owner, format=annotationlib.Format.FORWARDREF)
            )
        except Exception:
            # An annotation raises something else than a NameError when it is evaluated. Only
            # the source of each annotation tells them apart then, if that can be had.
            return dict(annotationlib.get_annotations(owner, format=annotationlib.Format.STRING))

    # What a partial application leaves open among its positional arguments.
    _PLACEHOLDERS: tuple[object, ...] = (functools.Placeholder,)
else:

    def _signature(target: Callable[..., object]) -> inspect.Signature:
        return inspect.signature(target)

    def _raw_annotations(owner: Callable[..., object]) -> dict[str, object]:
        return inspect.get_annotations(owner)

    _PLACEHOLDERS: tuple[object, ...] = ()


# Declared with explicit variance for the reason given at `izumi.distage.keys.T_co`.
T_co = TypeVar("T_co", covariant=True)

_INIT = "__init__"
_NEW = "__new__"
_CALL = "__call__"
# The attribute by which `typing` marks a protocol class itself, as distinct from the classes that
# implement it; `typing.is_protocol` reads it from Python 3.13 on.
_PROTOCOL_MARK = "_is_protocol"
_VARIADIC = (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD)
_ADDED_DEPENDENCY_PREFIX = "+"

type _Invoke[R] = Callable[[tuple[object, ...], Mapping[str, object]], R]


class Passing(enum.Enum):
    """How the value of a parameter reaches the callable."""

    POSITIONAL = enum.auto()
    KEYWORD = enum.auto()
    # The dependency only orders construction: it is made before the callable runs.
    NOT_PASSED = enum.auto()


@dataclass(frozen=True, slots=True)
class Param:
    """
    One parameter of a functoid.

    `name` is the name of the parameter, or ``+<key>`` for a dependency added with
    `Functoid.add_dependency` (``+<key>#2`` and so on when added keys render alike). `optional` says that the dependency may be absent: the type of the
    parameter is ``X | None`` or the callable has a default for it. `default` is that default, and
    `None` when `has_default` is false.
    """

    name: str
    key: DIKey[object]
    passing: Passing
    optional: bool
    has_default: bool
    default: object

    @property
    def auto_logger(self) -> bool:
        """Whether the parameter is an unnamed `logging.Logger`: a candidate for automatic injection."""
        return self.key.tpe is logging.Logger and self.key.name is None


@dataclass(frozen=True, slots=True)
class _Shape:
    """What a callable looks like to the one who calls it."""

    # the parameters that a caller fills, without the receiver of a method or a constructor
    parameters: tuple[inspect.Parameter, ...]
    # the function that carries the annotations; None when nothing declares parameters
    owner: Callable[..., object] | None
    # the function or class that the callable is named after
    described: object


def _unreadable(described: object, error: Exception) -> DefinitionError:
    return DefinitionError(
        [f"the signature of {_name_of(described)} cannot be read: {error}"],
        origin=Origin.of_caller(),
        key=None,
    )


def _read_parameters(target: Callable[..., object], described: object) -> list[inspect.Parameter]:
    try:
        return list(_signature(target).parameters.values())
    except (ValueError, TypeError) as error:
        raise _unreadable(described, error) from None


def _without_receiver(parameters: list[inspect.Parameter]) -> list[inspect.Parameter]:
    """Drop the first parameter of an unbound method, whatever its name."""
    if parameters and parameters[0].kind is not inspect.Parameter.VAR_POSITIONAL:
        return parameters[1:]
    return parameters


def _shape_of_class(cls: type) -> _Shape:
    """
    A class is called through `__init__`, or through `__new__` when it has no `__init__` of its
    own. `inspect.signature` of the class is not asked: it prefers `__new__`, and a `__new__` that
    passes everything on would hide the parameters of `__init__`. For the same reason the
    `__call__` of a metaclass counts only if it names parameters of its own.
    """
    if inspect.isabstract(cls) or getattr(cls, _PROTOCOL_MARK, False) is True:
        raise DefinitionError(
            [
                f"{_name_of(cls)} is an abstract class or a protocol and cannot be constructed: "
                "bind a class that implements it"
            ],
            origin=Origin.of_caller(),
            key=None,
        )
    init: object = getattr(cls, _INIT)
    new: object = getattr(cls, _NEW)
    for constructor in (getattr(type(cls), _CALL), init, new):
        if inspect.isfunction(constructor):
            parameters = _without_receiver(_read_parameters(constructor, cls))
            passes_everything_on = all(parameter.kind in _VARIADIC for parameter in parameters)
            if constructor is init or constructor is new or not passes_everything_on:
                return _Shape(tuple(parameters), constructor, cls)
    if init is getattr(object, _INIT) and new is getattr(object, _NEW):
        return _Shape((), None, cls)
    # The constructor is not written in Python: only the interpreter knows how the class is called.
    return _Shape(tuple(_read_parameters(cls, cls)), None, cls)


def _shape_of_partial(partial: functools.partial[object]) -> _Shape:
    """The parameters that a partial application leaves open."""
    inner = _shape(partial.func)
    try:
        bound = inspect.Signature(inner.parameters).bind_partial(*partial.args, **partial.keywords)
    except TypeError as error:
        raise DefinitionError(
            [f"the partial application of {_name_of(inner.described)} does not fit it: {error}"],
            origin=Origin.of_caller(),
            key=None,
        ) from None
    remaining: list[inspect.Parameter] = []
    for parameter in inner.parameters:
        if parameter.kind in _VARIADIC:
            continue
        if parameter.name not in bound.arguments:
            remaining.append(parameter)
        elif any(bound.arguments[parameter.name] is placeholder for placeholder in _PLACEHOLDERS):
            # the partial fills a placeholder with a positional argument of the call
            remaining.append(parameter.replace(kind=inspect.Parameter.POSITIONAL_ONLY))
    return _Shape(tuple(remaining), inner.owner, inner.described)


def _shape(fn: object) -> _Shape:
    if isinstance(fn, functools.partial):
        return _shape_of_partial(typing.cast(functools.partial[object], fn))
    if not callable(fn) or is_annotated(fn) or is_union(fn):
        raise DefinitionError([f"{fn!r} is not callable"], origin=Origin.of_caller(), key=None)
    if isinstance(fn, type):
        return _shape_of_class(fn)
    origin = typing.get_origin(fn)
    if isinstance(origin, type):
        # a parameterised generic class, such as Box[int]: it is called as the class is
        return _shape_of_class(origin)
    described = _described(fn)
    if isinstance(fn, types.MethodType):
        return _Shape(tuple(_read_parameters(fn, described)), fn.__func__, described)
    if inspect.isroutine(fn):
        return _Shape(tuple(_read_parameters(fn, described)), fn, described)
    wrapped = _unwrapped(fn)
    if wrapped is None:
        raise DefinitionError(
            [
                f"the chain of __wrapped__ of {_name_of(described)} cannot be followed: "
                "it leads back to itself"
            ],
            origin=Origin.of_caller(),
            key=None,
        )
    if wrapped is not fn:
        # an object that wraps a callable, as functools.cache makes one: the signature is read
        # through it, and the annotations are those of what it wraps
        return _Shape(tuple(_read_parameters(fn, described)), _shape(wrapped).owner, described)
    return _Shape(tuple(_read_parameters(fn, described)), type(fn).__call__, described)


def _unwrapped(fn: object) -> object | None:
    """What the chain of ``__wrapped__`` of a callable leads to; `None` if it cannot be followed."""
    if not callable(fn):
        return fn
    try:
        wrapped: object = inspect.unwrap(fn)
    except ValueError:
        return None
    return wrapped


def _described(fn: object) -> object:
    """The function or class that a callable is named after."""
    target = fn
    while isinstance(target, functools.partial):
        target = typing.cast(functools.partial[object], target).func
    if isinstance(target, types.MethodType):
        return target.__func__
    if isinstance(target, type) or inspect.isroutine(target):
        return target
    origin = typing.get_origin(target)
    if isinstance(origin, type):
        return origin
    wrapped = _unwrapped(target)
    return type(target) if wrapped is None or wrapped is target else _described(wrapped)


def callable_name(fn: object) -> str:
    """Name a callable as ``package.module.QualName``, after the function or class behind it."""
    return _name_of(_described(fn))


def _name_of(described: object) -> str:
    """Name a function or a class as ``package.module.QualName``."""
    module: object = getattr(described, "__module__", None)
    qualname: object = getattr(described, "__qualname__", None)
    if not isinstance(qualname, str):
        return repr(described)
    return f"{module}.{qualname}" if isinstance(module, str) else qualname


def _origin_of(described: object) -> Origin | None:
    """Where a function or a class is defined, if its source is known."""
    wrapped = _unwrapped(described)
    target = described if wrapped is None else wrapped
    code: object = getattr(target, "__code__", None)
    if isinstance(code, types.CodeType):
        return Origin(code.co_filename, code.co_firstlineno)
    if isinstance(target, type):
        try:
            file = inspect.getsourcefile(target)
            _, line = inspect.getsourcelines(target)
        except (OSError, TypeError):
            return None
        return None if file is None else Origin(file, line)
    return None


class CallableKind(enum.Enum):
    """What calling a callable gives, as its declaration says."""

    PLAIN = enum.auto()
    COROUTINE = enum.auto()
    GENERATOR = enum.auto()
    ASYNC_GENERATOR = enum.auto()


def callable_kind(fn: object) -> CallableKind:
    """
    Classify a callable by the declaration of the function that runs when it is called: the
    function itself, the one behind a bound method or a partial application, or ``__call__`` of
    an object. A class is `PLAIN`.
    """
    target = fn
    while isinstance(target, functools.partial):
        target = typing.cast(functools.partial[object], target).func
    if not (isinstance(target, type) or inspect.isroutine(target)):
        target = type(target).__call__
    if inspect.iscoroutinefunction(target):
        return CallableKind.COROUTINE
    if inspect.isgeneratorfunction(target):
        return CallableKind.GENERATOR
    if inspect.isasyncgenfunction(target):
        return CallableKind.ASYNC_GENERATOR
    return CallableKind.PLAIN


_GENERATORS = (CallableKind.GENERATOR, CallableKind.ASYNC_GENERATOR)


def _annotation_probe() -> None:
    """A function without content: its code is the body of the probes of `_resolve_one`."""


def _resolve_one(owner: Callable[..., object], name: str, raw: object) -> object:
    """Resolve one annotation the way `typing.get_type_hints` resolves those of `owner`."""
    wrapped = _unwrapped(owner)
    namespace: dict[str, Any] = getattr(owner if wrapped is None else wrapped, "__globals__", {})
    probe = types.FunctionType(_annotation_probe.__code__, namespace)
    probe.__annotations__ = {name: raw}
    probe.__type_params__ = getattr(owner, "__type_params__", ())
    return typing.get_type_hints(probe, include_extras=True)[name]


def _hints(
    owner: Callable[..., object], names: list[str]
) -> tuple[dict[str, object], dict[str, str]]:
    """
    Resolve the annotations of the named parameters. Return the resolved ones and, for every
    annotation that cannot be resolved, the reason.
    """
    try:
        return typing.get_type_hints(owner, include_extras=True), {}
    except Exception:
        # Some annotation of the function cannot be evaluated: find out which. One that does not
        # belong to a parameter, such as that of the result, does not matter.
        pass
    resolved: dict[str, object] = {}
    failed: dict[str, str] = {}
    try:
        raw = _raw_annotations(owner)
    except Exception as error:
        # The annotations of a function are evaluated together when they are evaluated lazily:
        # which of them raised cannot be told, and none of them is known.
        reason = f"{type(error).__name__}: {error}, raised while the annotations were evaluated"
        return resolved, dict.fromkeys(names, reason)
    for name in names:
        if name not in raw:
            continue
        try:
            resolved[name] = _resolve_one(owner, name, raw[name])
        except Exception as error:
            failed[name] = f"{type(error).__name__}: {error}"
    return resolved, failed


def _param(parameter: inspect.Parameter, annotation: object) -> Param:
    form, optional_by_type = split_optional(annotation)
    has_default = parameter.default is not inspect.Parameter.empty
    positional = parameter.kind is inspect.Parameter.POSITIONAL_ONLY
    return Param(
        name=parameter.name,
        key=key_of(form),
        passing=Passing.POSITIONAL if positional else Passing.KEYWORD,
        optional=optional_by_type or has_default,
        has_default=has_default,
        default=parameter.default if has_default else None,
    )


def _component_param(parameter: inspect.Parameter, component: DIKey[object]) -> Param:
    """The parameter of a modification that receives the component, whatever its annotation says."""
    has_default = parameter.default is not inspect.Parameter.empty
    positional = parameter.kind is inspect.Parameter.POSITIONAL_ONLY
    return Param(
        name=parameter.name,
        key=component,
        passing=Passing.POSITIONAL if positional else Passing.KEYWORD,
        optional=False,
        has_default=has_default,
        default=parameter.default if has_default else None,
    )


def _params(shape: _Shape, name: str, component: DIKey[object] | None) -> tuple[Param, ...]:
    """
    Turn the parameters of a callable into those of a functoid, or raise for all that cannot be.
    With `component`, the first parameter receives the component of that key and needs no
    annotation.
    """
    parameters = [parameter for parameter in shape.parameters if parameter.kind not in _VARIADIC]
    params: list[Param] = []
    if component is not None:
        if not parameters:
            raise DefinitionError(
                [f"{name} has no parameter to receive the {component} it modifies"],
                origin=Origin.of_caller(),
                key=None,
            )
        params.append(_component_param(parameters[0], component))
        parameters = parameters[1:]
    if not parameters:
        return tuple(params)
    hints: dict[str, object] = {}
    unresolved: dict[str, str] = {}
    if shape.owner is not None:
        hints, unresolved = _hints(shape.owner, [parameter.name for parameter in parameters])
    problems: list[str] = []
    for parameter in parameters:
        where = f"{name}: the parameter {parameter.name!r}"
        if parameter.name in unresolved:
            problems.append(
                f"{where} has an annotation that cannot be resolved ({unresolved[parameter.name]})"
            )
        elif parameter.name not in hints:
            problems.append(
                f"{where} has no annotation, so it is not known which component it receives"
            )
        else:
            try:
                params.append(_param(parameter, hints[parameter.name]))
            except DefinitionError as error:
                problems.extend(
                    f"{where} cannot be injected: {reason}" for reason in error.problems
                )
    if problems:
        raise DefinitionError(problems, origin=Origin.of_caller(), key=None)
    return tuple(params)


def _refuse_generator(fn: object) -> None:
    if callable_kind(fn) in _GENERATORS:
        raise DefinitionError(
            [
                f"{callable_name(fn)} is a generator function: it is a resource, "
                "bind it with from_resource(Lifecycle.from_generator(...))"
            ],
            origin=Origin.of_caller(),
            key=None,
        )


def _guarded(fn: Callable[..., object], name: str, described: object) -> _Invoke[object]:
    """Call `fn`, and refuse a coroutine that a function not declared as asynchronous returns."""

    def invoke(args: tuple[object, ...], kwargs: Mapping[str, object]) -> object:
        result = fn(*args, **kwargs)
        if inspect.iscoroutine(result):
            result.close()
            raise DefinitionError(
                [
                    f"{name} returned a coroutine, but it is not declared with `async def`: "
                    "what is asynchronous must be known before it is called"
                ],
                origin=_origin_of(described),
                key=None,
            )
        return result

    return invoke


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Functoid(Generic[T_co]):
    """
    A callable together with the list of what it needs. It is what a binding is made of.

    The planner reads the parameters of a functoid and never runs it, so everything a computation
    needs is declared: nothing can ask for a component while a functoid runs.

    A functoid is made by `Functoid.of` or `Functoid.pure` and is immutable; `map`, `map_async`,
    `annotate_arg` and `add_dependency` return new functoids. Its fields are `params`, the
    parameters in order; `name`, the callable as ``package.module.QualName``, for plans, messages
    and loggers; and `is_async`, whether calling it gives an awaitable. A functoid is asynchronous
    when its callable is declared with ``async def``; a callable that is not and returns a
    coroutine all the same is refused when it is called.
    """

    params: tuple[Param, ...]
    name: str
    is_async: bool
    _described: object
    # exactly one of the two is set, according to is_async
    _invoke: _Invoke[T_co] | None
    _invoke_async: _Invoke[Awaitable[T_co]] | None

    @overload
    @staticmethod
    def of[R](fn: Callable[..., Coroutine[Any, Any, R]]) -> Functoid[R]: ...

    @overload
    @staticmethod
    def of[R](fn: Callable[..., R]) -> Functoid[R]: ...

    @staticmethod
    def of(fn: Callable[..., object]) -> Functoid[object]:
        """
        Make the functoid of a function, a lambda, a bound method, a class (its constructor), a
        `functools.partial` of those, or an object with ``__call__``.

        Every parameter becomes a dependency on the key of its annotation, with these rules:

        - ``*args`` and ``**kwargs`` are ignored, and so is what a partial has bound;
        - a parameter of type ``X | None`` or with a default is optional;
        - positional-only parameters are passed by position, all others by name;
        - the first parameter of a method or of a constructor is not a parameter here. A class is
          read through ``__init__``, or through ``__new__`` when it has no ``__init__`` of its own;
          the ``__call__`` of its metaclass comes first if it names parameters.

        Raises `DefinitionError`, naming the callable and the parameter, for a parameter without
        an annotation, with one that cannot be resolved, or with one that is not a key; for a
        callable whose signature cannot be read; for an abstract class or a protocol, which cannot
        be constructed; and for a generator function, which is a resource
        (`Lifecycle.from_generator`).
        """
        _refuse_generator(fn)
        return Functoid._extract(fn, None)

    @overload
    @staticmethod
    def of_modifier[R](
        fn: Callable[..., Coroutine[Any, Any, R]], key: DIKey[object]
    ) -> Functoid[R]: ...

    @overload
    @staticmethod
    def of_modifier[R](fn: Callable[..., R], key: DIKey[object]) -> Functoid[R]: ...

    @staticmethod
    def of_modifier(fn: Callable[..., object], key: DIKey[object]) -> Functoid[object]:
        """
        Make the functoid of a function that modifies the component of `key`: its first parameter
        receives that component, whatever its annotation says, and may have none. The other
        parameters follow the rules of `Functoid.of`. A callable without a parameter is refused.
        """
        _refuse_generator(fn)
        return Functoid._extract(fn, key)

    @staticmethod
    def of_generator[R](
        fn: Callable[..., Iterator[R]] | Callable[..., AsyncIterator[R]],
    ) -> Functoid[Iterator[R] | AsyncIterator[R]]:
        """
        Make the functoid of a generator function or an async generator function: calling it gives
        the generator, which nothing has advanced yet. It is what `Lifecycle.from_generator` is
        built from; the parameters follow the rules of `Functoid.of`.
        """
        if callable_kind(fn) not in _GENERATORS:
            raise DefinitionError(
                [f"{callable_name(fn)} is not a generator function"],
                origin=Origin.of_caller(),
                key=None,
            )
        return Functoid._extract(fn, None)

    @staticmethod
    def _extract[R](fn: Callable[..., R], component: DIKey[object] | None) -> Functoid[R]:
        shape = _shape(fn)
        name = _name_of(shape.described)
        params = _params(shape, name, component)
        if callable_kind(fn) is CallableKind.COROUTINE:
            awaited = typing.cast(Callable[..., Awaitable[R]], fn)
            return Functoid(
                params,
                name,
                True,
                shape.described,
                None,
                lambda args, kwargs: awaited(*args, **kwargs),
            )
        invoke = typing.cast(_Invoke[R], _guarded(fn, name, shape.described))
        return Functoid(params, name, False, shape.described, invoke, None)

    @staticmethod
    def pure[R](value: R) -> Functoid[R]:
        """The functoid that needs nothing and gives `value`."""
        return Functoid((), "value", False, None, lambda _args, _kwargs: value, None)

    @property
    def origin(self) -> Origin | None:
        """Where the callable is defined, if that is known."""
        return _origin_of(self._described)

    def dependencies(self) -> tuple[DIKey[object], ...]:
        """The keys of the parameters, each once, in the order of first occurrence."""
        return tuple(dict.fromkeys(param.key for param in self.params))

    def map[U](self, fn: Callable[[T_co], U]) -> Functoid[U]:
        """
        Return the functoid whose result is `fn` of this one's; the parameters stay the same. For
        an asynchronous functoid `fn` receives the awaited result.
        """
        invoke, invoke_async = self._invoke, self._invoke_async
        if invoke is not None:
            return Functoid(
                self.params,
                self.name,
                False,
                self._described,
                lambda args, kwargs: fn(invoke(args, kwargs)),
                None,
            )
        assert invoke_async is not None, "a functoid that cannot be called"

        async def mapped(args: tuple[object, ...], kwargs: Mapping[str, object]) -> U:
            return fn(await invoke_async(args, kwargs))

        return Functoid(self.params, self.name, True, self._described, None, mapped)

    def map_async[U](self, fn: Callable[[T_co], Awaitable[U]]) -> Functoid[U]:
        """
        Return the asynchronous functoid whose result is the awaited `fn` of this one's; the
        parameters stay the same.
        """
        invoke, invoke_async = self._invoke, self._invoke_async

        async def mapped(args: tuple[object, ...], kwargs: Mapping[str, object]) -> U:
            if invoke is not None:
                return await fn(invoke(args, kwargs))
            assert invoke_async is not None, "a functoid that cannot be called"
            return await fn(await invoke_async(args, kwargs))

        return Functoid(self.params, self.name, True, self._described, None, mapped)

    def annotate_arg(self, param: str, name: str) -> Functoid[T_co]:
        """Return the functoid whose parameter `param` depends on the key of its type named `name`."""
        found = [candidate for candidate in self.params if candidate.name == param]
        if not found:
            passed = [p.name for p in self.params if p.passing is not Passing.NOT_PASSED]
            raise DefinitionError(
                [f"{self.name} has no parameter {param!r} (it has: {', '.join(passed) or 'none'})"],
                origin=Origin.of_caller(),
                key=None,
            )
        if found[0].passing is Passing.NOT_PASSED:
            raise DefinitionError(
                [f"{param!r} of {self.name} is an added dependency: name its key instead"],
                origin=Origin.of_caller(),
                key=None,
            )
        renamed = replace(found[0], key=found[0].key.named(name))
        return replace(self, params=tuple(renamed if p is found[0] else p for p in self.params))

    def add_dependency(self, *keys: DIKey[object]) -> Functoid[T_co]:
        """
        Return the functoid that also depends on the given keys: they are constructed before it
        runs and are not passed to it. A key that was added before is not added again.
        """
        params = list(self.params)
        names = {param.name for param in params}
        added = {param.key for param in params if param.passing is Passing.NOT_PASSED}
        for key in keys:
            if key in added:
                continue
            added.add(key)
            # two keys may render alike, as two classes of one name do: the names stay distinct
            name = rendered = f"{_ADDED_DEPENDENCY_PREFIX}{key}"
            ordinal = 1
            while name in names:
                ordinal += 1
                name = f"{rendered}#{ordinal}"
            names.add(name)
            params.append(Param(name, key, Passing.NOT_PASSED, False, False, None))
        return replace(self, params=tuple(params))

    def call(self, arguments: Mapping[str, object]) -> T_co:
        """
        Call the functoid. `arguments` has a value for every parameter whose dependency is
        present, by the name of the parameter, and no entry for an absent one.

        An optional parameter without an entry receives nothing if it is passed by name and has a
        default (the default applies); `None` if it has no default; and its default, passed
        explicitly, if it is passed by position. A parameter that is not optional must have an
        entry, and every entry must belong to a parameter: both are assertions, since the planner
        guarantees them.

        For an asynchronous functoid (`is_async`) the result is an awaitable of the result, although
        the signature cannot say so.
        """
        unknown = arguments.keys() - {param.name for param in self.params}
        assert not unknown, f"{self.name} has no parameters {sorted(unknown)}"
        args: list[object] = []
        kwargs: dict[str, object] = {}
        for param in self.params:
            if param.name in arguments:
                value = arguments[param.name]
            else:
                assert param.optional, (
                    f"no argument for the parameter {param.name!r} of {self.name}"
                )
                if param.passing is Passing.KEYWORD and param.has_default:
                    continue
                value = param.default
            if param.passing is Passing.POSITIONAL:
                args.append(value)
            elif param.passing is Passing.KEYWORD:
                kwargs[param.name] = value
        if self._invoke is not None:
            return self._invoke(tuple(args), kwargs)
        assert self._invoke_async is not None, "a functoid that cannot be called"
        return typing.cast(T_co, self._invoke_async(tuple(args), kwargs))

    def __str__(self) -> str:
        """Render the functoid as ``name(key, key?, +key)``: ``?`` marks an optional parameter."""
        rendered: list[str] = []
        for param in self.params:
            if param.passing is Passing.NOT_PASSED:
                rendered.append(param.name)
            else:
                rendered.append(f"{param.key}?" if param.optional else str(param.key))
        return f"{self.name}({', '.join(rendered)})"

    def __repr__(self) -> str:
        return f"Functoid({self})"
