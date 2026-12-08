"""The input of planning: a module, roots and an activation."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from izumi.distage.axis import Activation
from izumi.distage.bindings import Module, ModuleBuilder
from izumi.distage.keys import DefinitionError, DIKey
from izumi.distage.origin import Origin
from izumi.distage.roots import Roots


@dataclass(frozen=True, slots=True, init=False)
class PlannerInput:
    """
    What a plan is computed from: the module of the given modules, in order; the roots, by default
    everything; and the activation, by default the empty one.

    A `ModuleDef` among the modules is frozen when the input is constructed: later changes of it
    do not show in the input.
    """

    module: Module
    roots: Roots
    activation: Activation

    def __init__(
        self,
        modules: Sequence[Module | ModuleBuilder],
        roots: Roots | None = None,
        activation: Activation | None = None,
    ) -> None:
        if isinstance(modules, Module) or callable(getattr(modules, "freeze", None)):
            raise DefinitionError(
                ["PlannerInput takes a sequence of modules: write PlannerInput([module])"],
                origin=Origin.of_caller(),
                key=None,
            )
        object.__setattr__(self, "module", Module.of(*modules))
        object.__setattr__(self, "roots", Roots.everything() if roots is None else roots)
        object.__setattr__(
            self, "activation", Activation.empty() if activation is None else activation
        )

    def with_roots(self, roots: Roots) -> PlannerInput:
        """Return the input with other roots."""
        return PlannerInput([self.module], roots, self.activation)

    def with_activation(self, activation: Activation) -> PlannerInput:
        """Return the input with another activation."""
        return PlannerInput([self.module], self.roots, activation)

    def with_modules(self, *more: Module | ModuleBuilder) -> PlannerInput:
        """Return the input with further modules after those it has."""
        return PlannerInput([self.module, *more], self.roots, self.activation)

    @staticmethod
    def target(
        modules: Sequence[Module | ModuleBuilder], *targets: type[object] | DIKey[object]
    ) -> PlannerInput:
        """The input for the given roots under the empty activation."""
        return PlannerInput(modules, Roots.target(*targets))

    @staticmethod
    def everything(modules: Sequence[Module | ModuleBuilder]) -> PlannerInput:
        """The input for every key of the modules under the empty activation."""
        return PlannerInput(modules, Roots.everything())
