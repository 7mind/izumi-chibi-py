"""
The DSL that modules are written in.

`ModuleDef` is a builder: every definition is registered when it is started, and `freeze` gives the
module of what is defined so far. The objects that `make`, `many`, `modify` and `make_subcontext`
return are cursors on the definition they started, not reusable templates. Every method validates
its arguments at once and raises `DefinitionError` with the position of the caller.
"""

from __future__ import annotations

import builtins
import enum
import types
import typing
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from izumi.distage.axis import Axis, choices_problems
from izumi.distage.bindings import (
    Binding,
    BindingKind,
    FactoryImpl,
    FunctoidImpl,
    Implementation,
    Module,
    ModuleBuilder,
    RefImpl,
    ResourceImpl,
    SubcontextImpl,
    ValueImpl,
    as_module,
)
from izumi.distage.factory import Factory
from izumi.distage.functoid import Functoid, Passing
from izumi.distage.keys import DefinitionError, DIKey, key_of
from izumi.distage.lifecycle import Lifecycle
from izumi.distage.origin import Origin
from izumi.distage.subcontext import Subcontext


def _error(problem: str, key: DIKey[object] | None) -> DefinitionError:
    return DefinitionError([problem], origin=Origin.of_caller(), key=key)


@contextmanager
def _defining(key: DIKey[object]) -> Iterator[None]:
    """Say which binding a definition error is about, if the error does not say it itself."""
    try:
        yield
    except DefinitionError as error:
        if error.key is not None:
            raise
        raise DefinitionError(error.problems, origin=error.origin, key=key) from None


def _key(tpe: type[object] | DIKey[object], name: str | None) -> DIKey[object]:
    if isinstance(tpe, DIKey):
        if name is not None:
            raise _error(
                f"the key {tpe} is given together with the name {name!r}: name the key itself", None
            )
        return tpe
    return key_of(tpe, name)


def _named(key: DIKey[object], name: str) -> DIKey[object]:
    if key.name is not None:
        raise _error(f"the key has the name {key.name!r} already and cannot be named {name!r}", key)
    with _defining(key):
        return key.named(name)


def _tag(tags: list[Axis], choices: tuple[Axis, ...], key: DIKey[object]) -> None:
    problems = choices_problems([*tags, *choices])
    if problems:
        raise DefinitionError(problems, origin=Origin.of_caller(), key=key)
    tags.extend(choice for choice in dict.fromkeys(choices) if choice not in tags)


def _class_functoid(cls: object, key: DIKey[object]) -> Functoid[object]:
    if not isinstance(cls, type) and not isinstance(typing.get_origin(cls), type):
        raise _error(f"{cls!r} is not a class: a function is bound with func()", key)
    with _defining(key):
        constructor: Callable[..., object] = typing.cast(Callable[..., object], cls)
        return Functoid.of(constructor)


def _function_functoid(fn: Callable[..., object], key: DIKey[object]) -> Functoid[object]:
    with _defining(key):
        return Functoid.of(fn)


def _given_functoid(functoid: object, key: DIKey[object]) -> Functoid[object]:
    if not isinstance(functoid, Functoid):
        raise _error(f"{functoid!r} is not a Functoid: a function is bound with func()", key)
    return typing.cast(Functoid[object], functoid)


def _given_lifecycle(resource: object, key: DIKey[object]) -> Lifecycle[object]:
    if not isinstance(resource, Lifecycle):
        raise _error(
            f"{resource!r} is not a Lifecycle: make one with Lifecycle.make, "
            "Lifecycle.from_context_manager or Lifecycle.from_generator",
            key,
        )
    return typing.cast(Lifecycle[object], resource)


class _Stage(enum.Enum):
    OPEN = enum.auto()
    USING = enum.auto()
    FINISHED = enum.auto()


@dataclass(slots=True)
class _Alias:
    key: DIKey[object]
    origin: Origin


@dataclass(slots=True)
class _Make:
    """The state of a definition started with `make`."""

    key: DIKey[object]
    origin: Origin
    tags: list[Axis]
    annotations: list[object]
    aliases: list[_Alias]
    stage: _Stage
    built: tuple[Binding, ...]

    def lacking(self) -> str | None:
        if self.stage is _Stage.FINISHED:
            return None
        return "no implementation: finish the definition with a method of using()"

    def bindings(self) -> tuple[Binding, ...]:
        return self.built

    def require(self, stage: _Stage, method: str) -> None:
        if self.stage is stage:
            return
        if self.stage is _Stage.FINISHED:
            raise _error(
                f"{method}() on a finished definition: it has its implementation", self.key
            )
        if self.stage is _Stage.USING:
            raise _error(
                f"{method}() after using(): only the implementation can follow using()", self.key
            )
        raise _error(f"{method}() before using()", self.key)

    def check_aliases(self, key: DIKey[object]) -> None:
        """Refuse aliases that cannot stand beside `key`, the key that the definition has or gets."""
        seen: set[DIKey[object]] = set()
        for alias in self.aliases:
            if alias.key == key:
                raise _error("an alias must differ from the key it is an alias of", self.key)
            if alias.key in seen:
                raise _error(f"the alias {alias.key} is given twice", self.key)
            seen.add(alias.key)

    def finish(self, implementation: Implementation) -> None:
        tags = frozenset(self.tags)
        main = Binding(
            self.key, BindingKind.MAKE, tags, implementation, self.origin, tuple(self.annotations)
        )
        aliases = [
            Binding(alias.key, BindingKind.MAKE, tags, RefImpl(self.key, False), alias.origin, ())
            for alias in self.aliases
        ]
        self.built = (main, *aliases)
        self.stage = _Stage.FINISHED


@dataclass(slots=True)
class _Element:
    implementation: Implementation
    origin: Origin
    tags: list[Axis]
    built: Binding | None


@dataclass(slots=True)
class _Set:
    """The state of a definition started with `many`."""

    key: DIKey[object]
    origin: Origin
    elements: list[_Element]
    declaration: Binding | None

    def lacking(self) -> str | None:
        return None

    def bindings(self) -> tuple[Binding, ...]:
        if self.declaration is None:
            self.declaration = Binding(
                self.key, BindingKind.SET, frozenset(), None, self.origin, ()
            )
        built: list[Binding] = [self.declaration]
        for element in self.elements:
            if element.built is None:
                element.built = Binding(
                    self.key,
                    BindingKind.ELEMENT,
                    frozenset(element.tags),
                    element.implementation,
                    element.origin,
                    (),
                )
            built.append(element.built)
        return tuple(built)


@dataclass(slots=True)
class _Modify:
    """The state of a definition started with `modify`."""

    key: DIKey[object]
    origin: Origin
    tags: list[Axis]
    built: Binding | None

    def lacking(self) -> str | None:
        return None if self.built is not None else "no function: finish the definition with by()"

    def bindings(self) -> tuple[Binding, ...]:
        assert self.built is not None, f"the modification of {self.key} is unfinished"
        return (self.built,)

    def require_open(self, method: str) -> None:
        if self.built is not None:
            raise _error(f"{method}() on a finished definition: it has its function", self.key)


@dataclass(slots=True)
class _Sub:
    """The state of a definition started with `make_subcontext`."""

    key: DIKey[object]
    result: DIKey[object]
    origin: Origin
    tags: list[Axis]
    module: Module | None
    local_keys: list[DIKey[object]]
    built: Binding | None

    def lacking(self) -> str | None:
        return None if self.module is not None else "no module: give it with with_submodule()"

    def bindings(self) -> tuple[Binding, ...]:
        assert self.module is not None, f"the subcontext {self.key} is unfinished"
        if self.built is None:
            implementation = SubcontextImpl(self.module, tuple(self.local_keys), self.result)
            self.built = Binding(
                self.key, BindingKind.MAKE, frozenset(self.tags), implementation, self.origin, ()
            )
        return (self.built,)


class MakeDSL[T]:
    """
    The definition of the component of a key, started with ``module.make(T)``::

        module.make(Database).named("replica").tagged(Repo.Prod).using().type(PostgresDatabase)

    `named`, `tagged`, `aliased` and `annotated` may come in any order; `using` leads to the
    implementation, which finishes the definition.
    """

    __slots__ = ("_definition",)

    def __init__(self, definition: _Make) -> None:
        self._definition = definition

    def named(self, name: str) -> MakeDSL[T]:
        """Give the key a name. A key that has a name already cannot be named."""
        definition = self._definition
        definition.require(_Stage.OPEN, "named")
        named = _named(definition.key, name)
        definition.check_aliases(named)
        definition.key = named
        return self

    def tagged(self, *choices: Axis) -> MakeDSL[T]:
        """
        Make the binding, and its aliases, conditional: it applies only when the activation has
        all the given choices. Repeated calls add to the condition; a second choice of one axis is
        an error.
        """
        definition = self._definition
        definition.require(_Stage.OPEN, "tagged")
        _tag(definition.tags, choices, definition.key)
        return self

    def aliased[U](self, tpe: type[U] | DIKey[U], name: str | None = None) -> MakeDSL[T]:
        """
        Make the same component available under another key as well, under the same condition.
        Repeated calls add aliases. Annotations are not copied to an alias.
        """
        definition = self._definition
        definition.require(_Stage.OPEN, "aliased")
        with _defining(definition.key):
            alias = _key(tpe, name)
        definition.aliases.append(_Alias(alias, Origin.of_caller()))
        try:
            definition.check_aliases(definition.key)
        except DefinitionError:
            definition.aliases.pop()
            raise
        return self

    def annotated(self, *values: object) -> MakeDSL[T]:
        """
        Attach values to the definition. Planning ignores them: tools that read modules get them
        from `Binding.annotations`. Repeated calls add values.
        """
        definition = self._definition
        definition.require(_Stage.OPEN, "annotated")
        definition.annotations.extend(values)
        return self

    def using(self) -> UsingDSL[T]:
        """Go on to the implementation."""
        definition = self._definition
        definition.require(_Stage.OPEN, "using")
        definition.stage = _Stage.USING
        return UsingDSL(definition)


class UsingDSL[T]:
    """
    The choice of an implementation, reached with ``using()``. Every method finishes the
    definition and returns nothing.

    That an implementation fits the key is the business of the static signatures: nothing is
    checked with `isinstance` when a component is made.
    """

    __slots__ = ("_definition",)

    def __init__(self, definition: _Make) -> None:
        self._definition = definition

    def value(self, instance: T) -> None:
        """Bind the key to a value that exists already."""
        self._definition.require(_Stage.USING, "value")
        self._definition.finish(ValueImpl(instance))

    def type(self, cls: builtins.type[T]) -> None:
        """Bind the key to a class: its constructor is called, with its parameters injected."""
        definition = self._definition
        definition.require(_Stage.USING, "type")
        definition.finish(FunctoidImpl(_class_functoid(cls, definition.key)))

    def func(self, fn: Callable[..., T] | Callable[..., Awaitable[T]]) -> None:
        """Bind the key to a function, synchronous or ``async def``, with its parameters injected."""
        definition = self._definition
        definition.require(_Stage.USING, "func")
        definition.finish(FunctoidImpl(_function_functoid(fn, definition.key)))

    def functoid(self, functoid: Functoid[T]) -> None:
        """Bind the key to a functoid."""
        definition = self._definition
        definition.require(_Stage.USING, "functoid")
        definition.finish(FunctoidImpl(_given_functoid(functoid, definition.key)))

    def from_resource(self, resource: Lifecycle[T]) -> None:
        """Bind the key to a resource: it is released when the locator that holds it is closed."""
        definition = self._definition
        definition.require(_Stage.USING, "from_resource")
        definition.finish(ResourceImpl(_given_lifecycle(resource, definition.key)))

    def ref(self, tpe: builtins.type[T] | DIKey[T], name: str | None = None) -> None:
        """Bind the key to the component of another key, whose type is a ``T``."""
        definition = self._definition
        definition.require(_Stage.USING, "ref")
        with _defining(definition.key):
            target = _key(tpe, name)
        if target == definition.key:
            raise _error("the binding refers to its own key", definition.key)
        definition.finish(RefImpl(target, False))

    def factory_type[X](self: UsingDSL[Factory[X]], cls: builtins.type[X]) -> None:
        """
        Bind the key ``Factory[X]`` to a factory around a class: the parameters of its constructor
        that have components are injected, the others are given to ``create``.
        """
        definition = self._definition
        definition.require(_Stage.USING, "factory_type")
        product = _product(definition.key, "factory_type")
        definition.finish(FactoryImpl(_class_functoid(cls, definition.key), product))

    def factory_func[X](
        self: UsingDSL[Factory[X]], fn: Callable[..., X] | Callable[..., Awaitable[X]]
    ) -> None:
        """Bind the key ``Factory[X]`` to a factory around a function; see `factory_type`."""
        definition = self._definition
        definition.require(_Stage.USING, "factory_func")
        product = _product(definition.key, "factory_func")
        definition.finish(FactoryImpl(_function_functoid(fn, definition.key), product))


def _product(key: DIKey[object], method: str) -> object:
    """The type form ``X`` of a key ``Factory[X]``."""
    if typing.get_origin(key.tpe) is not Factory:
        raise _error(f"{method}() binds a key Factory[X], and {key} is not one", key)
    (product,) = typing.get_args(key.tpe)
    return product


class SetDSL[T]:
    """
    The definition of a set, started with ``module.many(T)``: the component of the key ``set[T]``,
    a built-in `set` of its members. The set is declared at once, so ``many(T)`` alone declares an
    empty set; elements are added one by one, possibly in several modules::

        module.many(Plugin).add_type(AuditPlugin).tagged(Repo.Prod).add_value(metrics)

    Every element has its own condition; a set itself has none.
    """

    __slots__ = ("_definition",)

    def __init__(self, definition: _Set) -> None:
        self._definition = definition

    def _add(self, implementation: Implementation) -> SetDSL[T]:
        self._definition.elements.append(_Element(implementation, Origin.of_caller(), [], None))
        return self

    def named(self, name: str) -> SetDSL[T]:
        """Give the key of the set a name. Only before the first element."""
        definition = self._definition
        if definition.elements:
            raise _error(
                "named() after an element: name the set before its elements", definition.key
            )
        definition.key = _named(definition.key, name)
        definition.declaration = None
        return self

    def add_value(self, instance: T) -> SetDSL[T]:
        """Add an element that exists already."""
        return self._add(ValueImpl(instance))

    def add_type(self, cls: type[T]) -> SetDSL[T]:
        """Add an element made by the constructor of a class."""
        return self._add(FunctoidImpl(_class_functoid(cls, self._definition.key)))

    def add_func(self, fn: Callable[..., T] | Callable[..., Awaitable[T]]) -> SetDSL[T]:
        """Add an element made by a function, synchronous or ``async def``."""
        return self._add(FunctoidImpl(_function_functoid(fn, self._definition.key)))

    def add_functoid(self, functoid: Functoid[T]) -> SetDSL[T]:
        """Add an element made by a functoid."""
        return self._add(FunctoidImpl(_given_functoid(functoid, self._definition.key)))

    def ref(self, tpe: type[T] | DIKey[T], name: str | None = None) -> SetDSL[T]:
        """Add the component of another key as an element."""
        with _defining(self._definition.key):
            target = _key(tpe, name)
        return self._add(RefImpl(target, False))

    def weak(self, tpe: type[T] | DIKey[T], name: str | None = None) -> SetDSL[T]:
        """
        Add the component of another key as an element only if something else needs that
        component: a weak reference does not make it needed.
        """
        with _defining(self._definition.key):
            target = _key(tpe, name)
        return self._add(RefImpl(target, True))

    def tagged(self, *choices: Axis) -> SetDSL[T]:
        """
        Make the element added last conditional: it is in the set only when the activation has all
        the given choices. Before any element it is an error.
        """
        definition = self._definition
        if not definition.elements:
            raise _error(
                "tagged() before an element: a set has no condition, its elements have",
                definition.key,
            )
        last = definition.elements[-1]
        _tag(last.tags, choices, definition.key)
        last.built = None
        return self


class ModifyDSL[T]:
    """
    A modification of the component of a key, started with ``module.modify(T)``::

        module.modify(Logger).by(lambda logger, name: logger.getChild(name.value))

    The modifications of a key whose condition the activation satisfies are applied in the order
    of their definition, after the component was made and before anything receives it.
    """

    __slots__ = ("_definition",)

    def __init__(self, definition: _Modify) -> None:
        self._definition = definition

    def named(self, name: str) -> ModifyDSL[T]:
        """Select the named component. A key that has a name already cannot be named."""
        definition = self._definition
        definition.require_open("named")
        definition.key = _named(definition.key, name)
        return self

    def tagged(self, *choices: Axis) -> ModifyDSL[T]:
        """Make the modification conditional; repeated calls add to the condition."""
        definition = self._definition
        definition.require_open("tagged")
        _tag(definition.tags, choices, definition.key)
        return self

    def by(self, fn: Callable[..., T] | Callable[..., Awaitable[T]] | Functoid[T]) -> None:
        """
        Give the function that modifies the component and finish the definition. Its first
        parameter receives the component as it is so far, whatever its annotation says, and is not
        a dependency; the other parameters are injected; the result replaces the component. A
        function without a parameter is an error.
        """
        definition = self._definition
        definition.require_open("by")
        functoid: Functoid[object]
        if isinstance(fn, Functoid):
            functoid = typing.cast(Functoid[object], fn)
            if not functoid.params or functoid.params[0].passing is Passing.NOT_PASSED:
                raise _error(
                    f"{functoid.name} has no parameter to receive the {definition.key} it modifies",
                    definition.key,
                )
        else:
            with _defining(definition.key):
                functoid = Functoid.of_modifier(fn, definition.key)
        definition.built = Binding(
            definition.key,
            BindingKind.MODIFY,
            frozenset(definition.tags),
            FunctoidImpl(functoid),
            definition.origin,
            (),
        )


class SubcontextDSL[T]:
    """
    The definition of a subcontext, started with ``module.make_subcontext(T)``: the component of
    the key ``Subcontext[T]``, which makes a ``T`` on demand from a module of its own::

        module.make_subcontext(Handler).with_submodule(request_module).local_dependency(Request)

    The definition is finished when it has its module.
    """

    __slots__ = ("_definition",)

    def __init__(self, definition: _Sub) -> None:
        self._definition = definition

    def named(self, name: str) -> SubcontextDSL[T]:
        """Give the key of the subcontext a name; what a run produces stays the unnamed ``T``."""
        definition = self._definition
        definition.key = _named(definition.key, name)
        definition.built = None
        return self

    def tagged(self, *choices: Axis) -> SubcontextDSL[T]:
        """
        Make the binding conditional; repeated calls add to the condition. The bindings inside the
        module of the subcontext have their own conditions.
        """
        definition = self._definition
        _tag(definition.tags, choices, definition.key)
        definition.built = None
        return self

    def with_submodule(self, submodule: Module | ModuleBuilder) -> SubcontextDSL[T]:
        """
        Give the module that one run is made from. Required, once. A `ModuleDef` is frozen at the
        call.
        """
        definition = self._definition
        if definition.module is not None:
            raise _error("with_submodule() twice: a subcontext has one module", definition.key)
        with _defining(definition.key):
            definition.module = as_module(submodule)
        return self

    def local_dependency[V](
        self, tpe: type[V] | DIKey[V], name: str | None = None
    ) -> SubcontextDSL[T]:
        """
        Declare a key that the caller of every run supplies. It is never looked for in the
        surrounding module. A key given twice is an error.
        """
        definition = self._definition
        with _defining(definition.key):
            key = _key(tpe, name)
        if key in definition.local_keys:
            raise _error(f"the local dependency {key} is given twice", definition.key)
        definition.local_keys.append(key)
        definition.built = None
        return self


class ModuleDef:
    """
    The builder of a module. Every method defines something, in order::

        class AppModule(ModuleDef):
            def __init__(self) -> None:
                super().__init__()
                self.make(Database).tagged(Repo.Prod).using().type(PostgresDatabase)
                self.many(Plugin).add_type(AuditPlugin)

    A definition is registered when it is started, and `freeze` reports the ones that were never
    finished. ``make(Annotated[X, Id("n")])`` is ``make(X).named("n")``, and so for `many`,
    `modify` and `make_subcontext`.
    """

    def __init__(self) -> None:
        self._entries: list[_Make | _Set | _Modify | _Sub | Module] = []

    def make[T](self, tpe: type[T]) -> MakeDSL[T]:
        """Start the definition of the component of the key of `tpe`."""
        definition = _Make(DIKey.of(tpe), Origin.of_caller(), [], [], [], _Stage.OPEN, ())
        self._entries.append(definition)
        return MakeDSL(definition)

    def many[T](self, tpe: type[T]) -> SetDSL[T]:
        """Declare the set of `tpe`, the component of the key ``set[tpe]``, and start adding to it."""
        element = DIKey.of(tpe)
        key = key_of(types.GenericAlias(set, (element.tpe,)), element.name)
        definition = _Set(key, Origin.of_caller(), [], None)
        self._entries.append(definition)
        return SetDSL(definition)

    def modify[T](self, tpe: type[T]) -> ModifyDSL[T]:
        """Start a modification of the component of the key of `tpe`."""
        definition = _Modify(DIKey.of(tpe), Origin.of_caller(), [], None)
        self._entries.append(definition)
        return ModifyDSL(definition)

    def make_subcontext[T](self, tpe: type[T]) -> SubcontextDSL[T]:
        """Start the definition of the subcontext that makes a `tpe`: the key ``Subcontext[tpe]``."""
        produced = DIKey.of(tpe)
        key = key_of(types.GenericAlias(Subcontext, (produced.tpe,)), produced.name)
        result = key_of(produced.tpe)
        definition = _Sub(key, result, Origin.of_caller(), [], None, [], None)
        self._entries.append(definition)
        return SubcontextDSL(definition)

    def include(self, other: Module | ModuleBuilder) -> None:
        """Add the bindings of another module at this position. A `ModuleDef` is frozen at the call."""
        self._entries.append(as_module(other))

    def freeze(self) -> Module:
        """
        Return the module of what is defined so far.

        Raises `DefinitionError` if a started definition is unfinished, naming each with its
        position and what it lacks, or if the bindings cannot be in one module (see `Module`).
        Freezing twice without a change in between gives modules of the same `Binding` objects.
        """
        unfinished: list[str] = []
        bindings: list[Binding] = []
        for entry in self._entries:
            if isinstance(entry, Module):
                bindings.extend(entry.bindings)
                continue
            lacking = entry.lacking()
            if lacking is None:
                bindings.extend(entry.bindings())
            else:
                unfinished.append(f"{entry.origin}: binding of {entry.key}: {lacking}")
        if unfinished:
            raise DefinitionError(unfinished, origin=None, key=None)
        return Module(tuple(bindings))
