"""Locators: the components that an executed plan made."""

from __future__ import annotations

from izumi.distage.keys import DIKey


class Locator:
    """
    The components that an executed plan made, and access to them.

    This is the part that planning needs: an injector with a parent locator treats the keys the
    parent has as available from outside. The execution of plans gives the class its content.
    """

    def has(self, key: DIKey[object] | type[object], name: str | None = None) -> bool:
        """Report whether the locator, or one of its parents, has a component of the key."""
        raise NotImplementedError
