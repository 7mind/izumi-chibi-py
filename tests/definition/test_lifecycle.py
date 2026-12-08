"""Lifecycles: every constructor, synchronous and asynchronous, acquired and released."""

import asyncio
import contextlib
import dataclasses
from collections.abc import AsyncIterator, Iterator
from typing import Any

import pytest

from izumi.distage import DefinitionError, DIKey, DistageError, Lifecycle, Origin
from izumi.distage.lifecycle import Acquired
from tests.definition.support import here, untyped


class Config:
    def __init__(self, url: str) -> None:
        self.url = url


class Connection:
    def __init__(self, url: str, events: list[str]) -> None:
        self.url = url
        self.events = events
        events.append(f"open {url}")

    def close(self) -> None:
        self.events.append(f"close {self.url}")

    async def aclose(self) -> None:
        self.events.append(f"aclose {self.url}")


CONFIG = Config("db")
CONFIG_KEY: DIKey[object] = DIKey.of(Config)


@pytest.fixture
def loop() -> Iterator[asyncio.Runner]:
    """One event loop for a test: what is acquired in a loop is released in the same one."""
    with asyncio.Runner() as runner:
        yield runner


def acquire(lifecycle: Lifecycle[Any], loop: asyncio.Runner) -> Acquired[Any]:
    """Acquire through the one operation that executes a lifecycle."""
    arguments = {param.name: CONFIG for param in lifecycle.acquire.params}
    acquired: Any = lifecycle.acquire.call(arguments)
    if lifecycle.acquire.is_async:
        acquired = loop.run(acquired)
    assert isinstance(acquired, Acquired)
    assert acquired.release is None or acquired.release_async is None
    return acquired


def release(acquired: Acquired[Any], loop: asyncio.Runner) -> None:
    if acquired.release is not None:
        acquired.release()
    if acquired.release_async is not None:
        release_async = acquired.release_async

        async def wait() -> None:
            await release_async()

        loop.run(wait())


class Recorder:
    """Functions that open and close connections and record what happened."""

    def __init__(self) -> None:
        self.events: list[str] = []

    def open(self, config: Config) -> Connection:
        return Connection(config.url, self.events)

    async def open_async(self, config: Config) -> Connection:
        return Connection(config.url, self.events)

    def close(self, connection: Connection) -> None:
        connection.close()

    async def close_async(self, connection: Connection) -> None:
        await connection.aclose()


# ---- make ----


def test_make_acquires_with_injected_parameters_and_releases_what_it_made(
    loop: asyncio.Runner,
) -> None:
    recorder = Recorder()
    lifecycle = Lifecycle.make(recorder.open, recorder.close)
    assert lifecycle.acquire.dependencies() == (CONFIG_KEY,)
    assert not lifecycle.is_async and not lifecycle.acquire.is_async
    assert recorder.events == []

    acquired = acquire(lifecycle, loop)
    assert isinstance(acquired.value, Connection)
    assert recorder.events == ["open db"]
    assert acquired.release is not None and acquired.release_async is None
    release(acquired, loop)
    assert recorder.events == ["open db", "close db"]


def test_make_with_an_async_acquire_and_a_sync_release(loop: asyncio.Runner) -> None:
    recorder = Recorder()
    lifecycle = Lifecycle.make(recorder.open_async, recorder.close)
    assert lifecycle.is_async and lifecycle.acquire.is_async
    acquired = acquire(lifecycle, loop)
    assert acquired.release is not None and acquired.release_async is None
    release(acquired, loop)
    assert recorder.events == ["open db", "close db"]


def test_make_with_a_sync_acquire_and_an_async_release(loop: asyncio.Runner) -> None:
    recorder = Recorder()
    lifecycle = Lifecycle.make(recorder.open, recorder.close_async)
    assert lifecycle.is_async and not lifecycle.acquire.is_async
    acquired = acquire(lifecycle, loop)
    assert acquired.release is None and acquired.release_async is not None
    release(acquired, loop)
    assert recorder.events == ["open db", "aclose db"]


def test_make_with_an_async_acquire_and_an_async_release(loop: asyncio.Runner) -> None:
    recorder = Recorder()
    lifecycle = Lifecycle.make(recorder.open_async, recorder.close_async)
    assert lifecycle.is_async and lifecycle.acquire.is_async
    acquired = acquire(lifecycle, loop)
    assert acquired.release is None and acquired.release_async is not None
    release(acquired, loop)
    assert recorder.events == ["open db", "aclose db"]


def test_the_release_function_needs_no_annotations(loop: asyncio.Runner) -> None:
    recorder = Recorder()
    lifecycle = Lifecycle.make(recorder.open, lambda connection: connection.close())
    release(acquire(lifecycle, loop), loop)
    assert recorder.events == ["open db", "close db"]


def test_a_release_function_that_returns_a_coroutine_without_being_async_is_refused(
    loop: asyncio.Runner,
) -> None:
    recorder = Recorder()
    lifecycle = Lifecycle.make(recorder.open, lambda connection: connection.aclose())
    assert not lifecycle.is_async
    acquired = acquire(lifecycle, loop)
    assert acquired.release is not None
    with pytest.raises(DistageError, match="returned an awaitable, but it is not declared with"):
        acquired.release()
    assert recorder.events == ["open db"]


def test_a_lifecycle_can_be_acquired_any_number_of_times(loop: asyncio.Runner) -> None:
    recorder = Recorder()
    lifecycle = Lifecycle.make(recorder.open, recorder.close)
    first, second = acquire(lifecycle, loop), acquire(lifecycle, loop)
    assert first.value is not second.value
    release(second, loop)
    release(first, loop)
    assert recorder.events == ["open db", "open db", "close db", "close db"]


# ---- pure and from_factory ----


def test_pure_is_a_value_with_nothing_to_release(loop: asyncio.Runner) -> None:
    value = Config("x")
    lifecycle = Lifecycle.pure(value)
    assert not lifecycle.is_async and lifecycle.acquire.params == ()
    acquired = acquire(lifecycle, loop)
    assert acquired == Acquired(value, None, None)
    assert acquired.value is value


def test_from_factory_makes_a_component_with_nothing_to_release(loop: asyncio.Runner) -> None:
    recorder = Recorder()
    lifecycle = Lifecycle.from_factory(recorder.open)
    assert lifecycle.acquire.dependencies() == (CONFIG_KEY,)
    assert not lifecycle.is_async
    acquired = acquire(lifecycle, loop)
    assert isinstance(acquired.value, Connection)
    assert acquired.release is None and acquired.release_async is None


def test_from_factory_of_an_async_function_is_async(loop: asyncio.Runner) -> None:
    recorder = Recorder()
    lifecycle = Lifecycle.from_factory(recorder.open_async)
    assert lifecycle.is_async and lifecycle.acquire.is_async
    acquired = acquire(lifecycle, loop)
    assert isinstance(acquired.value, Connection)
    assert acquired.release is None and acquired.release_async is None


# ---- context managers ----


def test_from_context_manager_of_a_decorated_function(loop: asyncio.Runner) -> None:
    events: list[str] = []

    @contextlib.contextmanager
    def connection(config: Config) -> Iterator[Connection]:
        made = Connection(config.url, events)
        try:
            yield made
        finally:
            made.close()

    lifecycle = Lifecycle.from_context_manager(connection)
    assert lifecycle.acquire.dependencies() == (CONFIG_KEY,)
    assert not lifecycle.is_async
    acquired = acquire(lifecycle, loop)
    assert isinstance(acquired.value, Connection)
    assert events == ["open db"]
    release(acquired, loop)
    assert events == ["open db", "close db"]


def test_from_context_manager_of_a_class_enters_and_exits_without_an_exception(
    loop: asyncio.Runner,
) -> None:
    events: list[object] = []

    class Session:
        def __init__(self, config: Config) -> None:
            self.config = config

        def __enter__(self) -> str:
            events.append("enter")
            return f"session of {self.config.url}"

        def __exit__(self, *exception: object) -> bool:
            events.append(exception)
            return True

    lifecycle = Lifecycle.from_context_manager(Session)
    assert lifecycle.acquire.dependencies() == (CONFIG_KEY,)
    acquired = acquire(lifecycle, loop)
    assert acquired.value == "session of db"
    release(acquired, loop)
    assert events == ["enter", (None, None, None)]


def test_from_async_context_manager_of_a_decorated_function(loop: asyncio.Runner) -> None:
    events: list[str] = []

    @contextlib.asynccontextmanager
    async def connection(config: Config) -> AsyncIterator[Connection]:
        made = Connection(config.url, events)
        try:
            yield made
        finally:
            await made.aclose()

    lifecycle = Lifecycle.from_async_context_manager(connection)
    assert lifecycle.acquire.dependencies() == (CONFIG_KEY,)
    assert lifecycle.is_async and lifecycle.acquire.is_async
    acquired = acquire(lifecycle, loop)
    assert isinstance(acquired.value, Connection)
    assert acquired.release is None and acquired.release_async is not None
    release(acquired, loop)
    assert events == ["open db", "aclose db"]


def test_from_async_context_manager_of_a_class(loop: asyncio.Runner) -> None:
    events: list[object] = []

    class Session:
        def __init__(self, config: Config) -> None:
            self.config = config

        async def __aenter__(self) -> str:
            events.append("enter")
            return f"session of {self.config.url}"

        async def __aexit__(self, *exception: object) -> None:
            events.append(exception)

    lifecycle = Lifecycle.from_async_context_manager(Session)
    acquired = acquire(lifecycle, loop)
    assert acquired.value == "session of db"
    release(acquired, loop)
    assert events == ["enter", (None, None, None)]


# ---- generators ----


def test_from_generator_yields_the_component_and_finishes_on_release(loop: asyncio.Runner) -> None:
    events: list[str] = []

    def connection(config: Config) -> Iterator[Connection]:
        made = Connection(config.url, events)
        yield made
        made.close()

    lifecycle = Lifecycle.from_generator(connection)
    assert lifecycle.acquire.dependencies() == (CONFIG_KEY,)
    assert not lifecycle.is_async and not lifecycle.acquire.is_async
    assert events == []
    acquired = acquire(lifecycle, loop)
    assert isinstance(acquired.value, Connection)
    assert events == ["open db"]
    release(acquired, loop)
    assert events == ["open db", "close db"]


def test_from_generator_of_an_async_generator_function_is_async(loop: asyncio.Runner) -> None:
    events: list[str] = []

    async def connection(config: Config) -> AsyncIterator[Connection]:
        made = Connection(config.url, events)
        yield made
        await made.aclose()

    lifecycle = Lifecycle.from_generator(connection)
    assert lifecycle.acquire.dependencies() == (CONFIG_KEY,)
    assert lifecycle.is_async and lifecycle.acquire.is_async
    acquired = acquire(lifecycle, loop)
    assert isinstance(acquired.value, Connection)
    assert acquired.release is None and acquired.release_async is not None
    release(acquired, loop)
    assert events == ["open db", "aclose db"]


def test_a_generator_that_does_not_yield_fails_when_it_is_acquired(loop: asyncio.Runner) -> None:
    def nothing(config: Config) -> Iterator[Connection]:
        if config.url == "never":
            yield Connection(config.url, [])

    async def nothing_async(config: Config) -> AsyncIterator[Connection]:
        if config.url == "never":
            yield Connection(config.url, [])

    for fn in (nothing, nothing_async):
        with pytest.raises(DistageError, match="did not yield: it must yield the component once"):
            acquire(Lifecycle.from_generator(fn), loop)


def test_a_generator_that_yields_twice_fails_when_it_is_released_and_is_closed(
    loop: asyncio.Runner,
) -> None:
    events: list[str] = []

    def twice(config: Config) -> Iterator[str]:
        try:
            yield config.url
            yield "again"
        finally:
            events.append("closed")

    async def twice_async(config: Config) -> AsyncIterator[str]:
        try:
            yield config.url
            yield "again"
        finally:
            events.append("closed async")

    for fn in (twice, twice_async):
        acquired = acquire(Lifecycle.from_generator(fn), loop)
        assert acquired.value == "db"
        with pytest.raises(DistageError, match="yielded twice: it must finish after"):
            release(acquired, loop)
    assert events == ["closed", "closed async"]


def test_from_generator_refuses_what_is_not_a_generator_function() -> None:
    with pytest.raises(DefinitionError, match="is not a generator function") as raised:
        line = here(1)
        Lifecycle.from_generator(untyped(Recorder().open))
    assert raised.value.origin == Origin(__file__, line)
    assert "Recorder.open is not a generator function" in str(raised.value)


# ---- what all constructors share ----


def test_the_parameters_of_a_lifecycle_follow_the_rules_of_functoids() -> None:
    def generate(config: Config | None, retries: int = 3, *, missing):
        yield (config, retries, missing)

    with pytest.raises(
        DefinitionError, match="generate: the parameter 'missing' has no annotation"
    ):
        Lifecycle.from_generator(generate)
    with pytest.raises(DefinitionError, match="<lambda>: the parameter 'x' has no annotation"):
        Lifecycle.make(lambda x: x, print)
    with pytest.raises(DefinitionError, match="is a generator function: it is a resource"):
        Lifecycle.from_factory(generate)


def test_a_lifecycle_is_immutable(loop: asyncio.Runner) -> None:
    lifecycle = Lifecycle.pure(1)
    with pytest.raises(dataclasses.FrozenInstanceError):
        untyped(lifecycle).is_async = True
    with pytest.raises(dataclasses.FrozenInstanceError):
        untyped(lifecycle).acquire = None
    with pytest.raises(AttributeError):
        untyped(acquire(lifecycle, loop)).value = 2


# ---- corrections after the review ----


class Pending:
    """An awaitable that is not a coroutine."""

    def __await__(self) -> Iterator[None]:
        yield None


def test_a_release_function_that_returns_any_awaitable_without_being_async_is_refused(
    loop: asyncio.Runner,
) -> None:
    recorder = Recorder()
    lifecycle = Lifecycle.make(
        recorder.open, lambda connection: untyped((connection, Pending())[1])
    )
    acquired = acquire(lifecycle, loop)
    assert acquired.release is not None
    with pytest.raises(DistageError, match="returned an awaitable, but it is not declared with"):
        acquired.release()


def test_the_release_function_must_accept_exactly_one_positional_argument() -> None:
    recorder = Recorder()

    def none() -> None:
        raise NotImplementedError

    def two(connection: Connection, other: int) -> None:
        raise NotImplementedError

    def by_name_only(*, connection: Connection) -> None:
        raise NotImplementedError

    async def none_async() -> None:
        raise NotImplementedError

    for release in (none, two, by_name_only, none_async):
        with pytest.raises(DefinitionError) as raised:
            line = here(1)
            Lifecycle.make(recorder.open, untyped(release))
        assert raised.value.origin == Origin(__file__, line)
        assert (
            f"the release function {release.__module__}.{release.__qualname__} must accept "
            in (raised.value.problems[0])
        )
        assert "exactly one positional argument" in raised.value.problems[0]


def test_a_release_function_with_further_optional_parameters_is_accepted() -> None:
    recorder = Recorder()

    def with_default(connection: Connection, force: bool = False) -> None:
        raise NotImplementedError

    def variadic(*connections: Connection) -> None:
        raise NotImplementedError

    for release in (with_default, variadic, print, recorder.close, recorder.close_async):
        Lifecycle.make(recorder.open, release)
