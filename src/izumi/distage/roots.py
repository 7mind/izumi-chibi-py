"""Roots: the components a plan is made for."""

from __future__ import annotations

from dataclasses import dataclass

from izumi.distage.keys import DefinitionError, DIKey, key_of
from izumi.distage.origin import Origin


@dataclass(frozen=True, slots=True)
class Roots:
    """
    What a plan must make: the given keys, or everything a module binds.

    `Roots.target` names required roots. `Roots.everything()` makes every key of the module a
    root, as far as the activation leaves it a binding. The two cannot be combined in one value:
    `is_everything` excludes `keys`.
    """

    keys: tuple[DIKey[object], ...]
    is_everything: bool

    def __post_init__(self) -> None:
        if self.is_everything and self.keys:
            raise DefinitionError(
                ["roots are either everything or the given keys, not both"],
                origin=Origin.of_caller(),
                key=None,
            )
        object.__setattr__(self, "keys", tuple(dict.fromkeys(self.keys)))

    @staticmethod
    def target(*targets: type[object] | DIKey[object]) -> Roots:
        """The roots of the given keys; a type stands for its unnamed key."""
        return Roots(
            tuple(target if isinstance(target, DIKey) else key_of(target) for target in targets),
            False,
        )

    @staticmethod
    def everything() -> Roots:
        """Every key that the module binds."""
        return Roots((), True)

    @staticmethod
    def empty() -> Roots:
        """No roots."""
        return Roots((), False)

    def __add__(self, other: Roots) -> Roots:
        """Return the roots of both, each key once; everything absorbs given keys."""
        if self.is_everything or other.is_everything:
            return Roots.everything()
        return Roots((*self.keys, *other.keys), False)

    def __str__(self) -> str:
        if self.is_everything:
            return "everything"
        return ", ".join(str(key) for key in self.keys) or "(none)"
