"""Factories: components that make further objects on demand."""

from __future__ import annotations

import typing
from collections.abc import Awaitable, Mapping

from izumi.distage.errors import DistageError, FactoryArgumentError
from izumi.distage.functoid import Functoid, Param
from izumi.distage.keys import DIKey


class Factory[X]:
    """
    Makes an ``X`` on demand, any number of times: some parameters of its constructor are injected
    when the factory is made, the others are given by whoever asks for an ``X``.

    A factory is bound under the key ``Factory[X]`` with ``using().factory_type(...)`` or
    ``using().factory_func(...)``. A parameter of the constructor whose key can have a component
    is injected, once, when the factory is made; the others are the *assisted* parameters, which
    `create` takes. What a factory makes belongs to its caller: the locator neither shares nor
    releases it. A factory may be used from several threads at once.
    """

    __slots__ = ("_assisted", "_functoid", "_injected", "_key")

    def __init__(
        self,
        key: DIKey[object],
        functoid: Functoid[object],
        injected: Mapping[str, object],
        assisted: tuple[Param, ...],
    ) -> None:
        """
        Not part of the API: factories are made by executing plans. `injected` has the arguments
        that were resolved, by parameter name, and `assisted` the parameters that `create` fills,
        in the order of the constructor.
        """
        names = {param.name for param in functoid.params}
        assert injected.keys() <= names, f"{functoid.name} has no parameters {sorted(injected)}"
        assert all(param in functoid.params for param in assisted), (
            f"assisted parameters that {functoid.name} does not have"
        )
        assert not injected.keys() & {param.name for param in assisted}, (
            f"parameters of {functoid.name} that are both injected and assisted"
        )
        self._key = key
        self._functoid = functoid
        self._injected = dict(injected)
        self._assisted = assisted

    def _arguments(
        self, args: tuple[object, ...], kwargs: Mapping[str, object]
    ) -> dict[str, object]:
        """Join the injected arguments with those of one call, or raise for all that do not fit."""
        assisted = self._assisted
        problems: list[str] = []
        if len(args) > len(assisted):
            problems.append(
                f"{len(args)} positional arguments for {len(assisted)} assisted parameters"
            )
        given: dict[str, object] = {
            param.name: value for param, value in zip(assisted, args, strict=False)
        }
        names = {param.name for param in assisted}
        for name, value in kwargs.items():
            if name in given:
                problems.append(f"{name!r} is given by position and by name")
            elif name in names:
                given[name] = value
            elif any(param.name == name for param in self._functoid.params):
                problems.append(f"{name!r} is injected and cannot be given")
            else:
                problems.append(f"no parameter {name!r}")
        problems.extend(
            f"{param.name!r} ({param.key}) is not given"
            for param in assisted
            if param.name not in given and not param.optional
        )
        if problems:
            listed = ", ".join(param.name for param in assisted) or "none"
            raise FactoryArgumentError(
                f"{self._key} of {self._functoid.name}: {'; '.join(problems)} "
                f"(assisted parameters: {listed})"
            )
        return {**self._injected, **given}

    def create(self, /, *args: object, **kwargs: object) -> X:
        """
        Make an ``X``. The assisted parameters, in the order of the constructor, are filled by
        the positional arguments and then by parameter name; one that is optional may be left
        out, and then receives its default, or `None`.

        Raises `FactoryArgumentError`, naming the parameters, for too many, unknown, repeated or
        missing arguments, and, for arguments that fit, `DistageError` when the constructor is
        declared with ``async def``: `create_async` awaits those. An exception of the constructor
        propagates unchanged.
        """
        arguments = self._arguments(args, kwargs)
        if self._functoid.is_async:
            raise DistageError(
                f"{self._key}: {self._functoid.name} is declared with `async def`: "
                "make the object with `await factory.create_async(...)`"
            )
        return typing.cast(X, self._functoid.call(arguments))

    async def create_async(self, /, *args: object, **kwargs: object) -> X:
        """Make an ``X`` as `create` does, and await a constructor declared with ``async def``."""
        made = self._functoid.call(self._arguments(args, kwargs))
        if self._functoid.is_async:
            return await typing.cast(Awaitable[X], made)
        return typing.cast(X, made)
