"""The package as it is installed."""

from importlib.resources import files

import izumi
import izumi.distage


def test_the_package_has_a_version() -> None:
    assert izumi.__version__.count(".") == 2


def test_the_package_is_marked_as_typed() -> None:
    assert files(izumi.distage).joinpath("py.typed").is_file()
