"""The fixture that runs a test of provisioning synchronously and in an event loop."""

import asyncio
from collections.abc import Iterator

import pytest

from tests.provision.support import AsyncWorld, SyncWorld, World


@pytest.fixture(params=["sync", "async"])
def world(request: pytest.FixtureRequest) -> Iterator[World]:
    """
    The two ways to execute a plan. In the asynchronous one the test has one event loop, and the
    providers and resources that the world makes suspend for real.
    """
    if request.param == "sync":
        yield SyncWorld()
        return
    with asyncio.Runner() as runner:
        yield AsyncWorld(runner)
