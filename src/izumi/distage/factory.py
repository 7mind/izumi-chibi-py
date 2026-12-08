"""Factories: components that make further objects on demand."""

from __future__ import annotations


class Factory[X]:
    """
    Makes an ``X`` on demand, any number of times: some parameters of its constructor are injected
    when the factory is made, the others are given by whoever asks for an ``X``.

    A factory is bound under the key ``Factory[X]`` with ``using().factory_type(...)`` or
    ``using().factory_func(...)``.
    """
