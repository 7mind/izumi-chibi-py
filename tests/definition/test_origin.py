"""Origin: the position of the user's line, seen through the package."""

import _thread
import sys
import threading
import types
from collections.abc import Iterator

import pytest

from izumi.distage import ModuleDef, Origin
from tests.definition.support import here, this_file

# A module that defines things on behalf of its callers, as the role launcher does.
_WRAPPER_SOURCE = """
from izumi.distage.origin import Origin


def define():
    return _inner()


def _inner():
    return Origin.of_caller()


def record(box, done):
    box.append(define())
    done.set()
"""


def _module(name: str, source: str) -> types.ModuleType:
    module = types.ModuleType(name)
    module.__file__ = f"/virtual/{name.replace('.', '/')}.py"
    exec(compile(source, module.__file__, "exec"), module.__dict__)
    return module


@pytest.fixture
def wrapper() -> Iterator[types.ModuleType]:
    """A real module named below `izumi.distage`."""
    name = "izumi.distage.origin_test_wrapper"
    module = _module(name, _WRAPPER_SOURCE)
    sys.modules[name] = module
    try:
        yield module
    finally:
        del sys.modules[name]


def test_an_origin_renders_the_last_two_elements_of_its_path() -> None:
    assert str(Origin("/home/app/src/modules/app.py", 12)) == "modules/app.py:12"
    assert str(Origin("app.py", 3)) == "app.py:3"
    assert str(Origin("C:\\src\\modules\\app.py", 7)) == "modules/app.py:7"


def test_an_origin_is_a_value() -> None:
    assert Origin("a.py", 1) == Origin("a.py", 1)
    assert Origin("a.py", 1) != Origin("a.py", 2)
    assert len({Origin("a.py", 1), Origin("a.py", 1)}) == 1


def test_of_caller_is_the_line_of_the_call() -> None:
    line = here(1)
    origin = Origin.of_caller()
    assert origin == Origin(__file__, line)
    assert str(origin) == f"{this_file(__file__)}:{line}"


def test_of_caller_looks_through_the_package_to_the_user(wrapper: types.ModuleType) -> None:
    line = here(1)
    origin = wrapper.define()
    assert origin == Origin(__file__, line)


def test_of_caller_stops_at_the_nearest_frame_outside_the_package(
    wrapper: types.ModuleType,
) -> None:
    outside = _module("application.helper", "def call(define):\n    return define()\n")
    origin = outside.call(wrapper.define)
    assert origin == Origin("/virtual/application/helper.py", 2)


def test_of_caller_without_a_user_is_the_outermost_frame_of_the_package(
    wrapper: types.ModuleType,
) -> None:
    box: list[Origin] = []
    done = threading.Event()
    # a thread started this way has no frame below the function it runs
    _thread.start_new_thread(wrapper.record, (box, done))
    assert done.wait(timeout=10)
    # the line of `box.append(define())` in record()
    assert box == [Origin("/virtual/izumi/distage/origin_test_wrapper.py", 14)]


def test_a_definition_records_the_line_where_it_was_started() -> None:
    module = ModuleDef()
    line = here(1)
    module.make(int).using().value(1)
    assert module.freeze().bindings[0].origin == Origin(__file__, line)
