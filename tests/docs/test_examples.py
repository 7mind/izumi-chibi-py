"""The example programs print what the files beside them say; the README quotes both."""

from __future__ import annotations

import subprocess
import sys

from examples import benchmark
from izumi.distage import Injector, PlannerInput, Roots
from tests.docs.support import ROOT


def output_of(*command: str) -> str:
    """Run a program of the repository the way a reader runs it and return what it printed."""
    finished = subprocess.run(
        [sys.executable, *command], cwd=ROOT, capture_output=True, text=True, check=False
    )
    assert finished.returncode == 0, finished.stderr
    return finished.stdout


def test_the_quickstart_prints_what_its_output_file_says() -> None:
    expected = (ROOT / "examples" / "quickstart.txt").read_text(encoding="utf-8")
    assert output_of("examples/quickstart.py") == expected


def test_the_modules_of_the_benchmark_plan_and_verify() -> None:
    """The benchmark is run by hand; this keeps its generator in step with the library."""
    size = benchmark.Size(keys=100, axes=4, choices=2)
    module, activation = benchmark.layered_module(size)
    root = Roots.target(benchmark.key(0))
    injector = Injector()
    plan = injector.plan(PlannerInput([module], root, activation))
    assert plan.roots == (benchmark.key(0),)
    assert len(activation.choices) == size.axes
    assert injector.verify(PlannerInput([module], root), allow_unused=True).ok
