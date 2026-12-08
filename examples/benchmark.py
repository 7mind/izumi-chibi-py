"""
Measures planning, verification and provisioning on generated modules, and one constructor call.

    uv run python examples/benchmark.py

The modules are those of the benchmark of Gore, the Go port: named `int` components of which
three in ten have a binding per choice of some axis, and every binding depends on two later keys.
The times are the best of several runs on whatever machine runs the script: they show orders of
magnitude, nothing more.
"""

import platform
import random
import sys
import time
import types
from collections.abc import Callable
from dataclasses import dataclass

from izumi.distage import (
    Activation,
    Axis,
    DIKey,
    Functoid,
    Injector,
    ModuleDef,
    PlannerInput,
    Roots,
)

SEED = 1
# The share of keys that have a binding per choice of some axis.
FORKING = 0.3
# How far ahead the dependencies of a binding reach, in keys.
REACH = 40
DEPENDENCIES = 2
# Every measurement is repeated at least this often and for at least this long; the best counts.
MIN_RUNS = 3
MIN_SECONDS = 1.0


@dataclass(frozen=True, slots=True)
class Size:
    keys: int
    axes: int
    choices: int


SIZES = (Size(100, 4, 2), Size(1_000, 8, 3), Size(10_000, 12, 3))


def key(number: int) -> DIKey[int]:
    return DIKey.of(int, f"k{number}")


def declare_axis(name: str, choices: int) -> type[Axis]:
    """Declare an axis at run time, as a class statement with that many members would."""

    def members(namespace: dict[str, object]) -> None:
        for choice in range(choices):
            namespace[f"C{choice}"] = choice + 1

    axis = types.new_class(name, (Axis,), exec_body=members)
    assert issubclass(axis, Axis)
    return axis


def layered_module(size: Size) -> tuple[ModuleDef, Activation]:
    """Build the module of a size and a complete activation of its axes."""
    generator = random.Random(SEED)
    axes = [declare_axis(f"Axis{number}", size.choices) for number in range(size.axes)]
    activation = Activation(*(generator.choice(list(axis)) for axis in axes))

    def provider(number: int) -> Functoid[int]:
        functoid = Functoid.pure(number)
        for _ in range(DEPENDENCIES):
            if number + 1 < size.keys:
                ahead = generator.randrange(min(size.keys - number - 1, REACH))
                functoid = functoid.add_dependency(key(number + 1 + ahead))
        return functoid

    module = ModuleDef()
    for number in range(size.keys):
        if generator.random() < FORKING:
            for choice in generator.choice(axes):
                module.make(int).named(f"k{number}").tagged(choice).using().functoid(
                    provider(number)
                )
        else:
            module.make(int).named(f"k{number}").using().functoid(provider(number))
    return module, activation


def best[R](operation: Callable[[], R]) -> tuple[float, R]:
    """Return the shortest duration of the operation over several runs, and its last result."""
    shortest = float("inf")
    runs = 0
    started = time.perf_counter()
    while True:
        before = time.perf_counter()
        result = operation()
        after = time.perf_counter()
        shortest = min(shortest, after - before)
        runs += 1
        if runs >= MIN_RUNS and after - started >= MIN_SECONDS:
            return shortest, result


def duration(seconds: float) -> str:
    if seconds >= 1:
        return f"{seconds:.2f} s"
    if seconds >= 1e-3:
        return f"{seconds * 1e3:.1f} ms"
    if seconds >= 1e-6:
        return f"{seconds * 1e6:.1f} us"
    return f"{seconds * 1e9:.0f} ns"


class Pair:
    def __init__(self, left: int, right: str) -> None:
        self.left = left
        self.right = right


def measure(size: Size) -> None:
    injector = Injector()
    root = Roots.target(key(0))
    builder, activation = layered_module(size)
    module = builder.freeze()
    planned, plan = best(lambda: injector.plan(PlannerInput([module], root, activation)))
    # A key that is needed only under one choice of an axis and has a binding per choice of that
    # axis leaves bindings unused. That is expected of these modules.
    verified, report = best(
        lambda: injector.verify(PlannerInput([module], root), allow_unused=True)
    )
    assert report.ok, report

    def produce_and_close() -> int:
        locator = injector.produce(plan)
        made = len(locator.keys())
        locator.close()
        return made

    produced, components = best(produce_and_close)
    print(
        f"{size.keys:>6,} keys, {size.axes} axes of {size.choices} choices "
        f"({size.choices**size.axes:,} activations): "
        f"plan {duration(planned)}, verify {duration(verified)} "
        f"({report.examined:,} pairs examined), "
        f"produce and close {duration(produced)} ({components:,} components)"
    )


def measure_a_call() -> None:
    functoid = Functoid.of(Pair)
    arguments = {"left": 1, "right": "one"}
    calls = 100_000

    def through_the_functoid() -> None:
        for _ in range(calls):
            functoid.call(arguments)

    def direct() -> None:
        for _ in range(calls):
            Pair(left=1, right="one")

    through, _ = best(through_the_functoid)
    plain, _ = best(direct)
    print(
        f"one constructor call: {duration(through / calls)} through its functoid, "
        f"{duration(plain / calls)} direct"
    )


def main() -> None:
    print(
        f"Python {platform.python_version()} ({platform.python_implementation()}), {sys.platform}"
    )
    for size in SIZES:
        measure(size)
    measure_a_call()


if __name__ == "__main__":
    main()
