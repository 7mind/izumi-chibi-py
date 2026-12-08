"""The fixture that runs a test of roles with plain roles and with asynchronous ones."""

import pytest

from tests.roles.support import ASYNC, SYNC, Flavour


@pytest.fixture(params=[SYNC, ASYNC], ids=str)
def flavour(request: pytest.FixtureRequest) -> Flavour:
    """The two ways to write roles; in the asynchronous one every method of a role suspends."""
    flavour: Flavour = request.param
    return flavour
