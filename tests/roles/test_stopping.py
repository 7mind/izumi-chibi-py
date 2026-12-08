"""
How a launch with services ends: by cancellation, at every stage of the launch, and from the
inside through the `ShutdownInitiator`.
"""

import asyncio
import threading
import typing
from collections.abc import Iterator

import pytest

from izumi.distage import DIKey, Functoid, Lifecycle, ModuleDef, cli
from izumi.distage.roles import (
    RoleAppError,
    RoleAppFailures,
    RoleAppMain,
    RoleKind,
    RoleService,
    RoleTag,
    RoleTask,
    ShutdownInitiator,
    Stop,
)
from tests.roles.support import (
    ASYNC,
    SYNC,
    Background,
    Flavour,
    Halt,
    Journal,
    SyncService,
    SyncTask,
    cancel_launch,
    depending,
    descriptor,
    fail,
    launch,
    must_launch,
    observed,
    reached,
    s,
    untyped,
)


class Blocked:
    """Something that waits until the test lets it go, and says when it has started to wait."""

    def __init__(self) -> None:
        self.waiting = asyncio.Event()
        self.go = asyncio.Event()

    async def wait(self) -> None:
        self.waiting.set()
        await self.go.wait()


# ---- waiting ----


def test_services_run_until_the_launch_is_cancelled(flavour: Flavour) -> None:
    journal = Journal()

    async def scenario() -> None:
        up = asyncio.Event()
        module = ModuleDef()
        flavour.resource(module, journal, "db")
        flavour.service(module, journal, "a", s("db"))
        flavour.service(
            module, journal, "b", on_start=up.set, on_stop=lambda: journal.add("b has stopped")
        )
        running = Background(RoleAppMain(module), ":a", ":b")
        await reached(up, "the services to start")
        assert await running.still_runs(), "the application ended by itself"
        assert journal.events == ["open db", "start a()", "start b()"]

        running.task.cancel()

        # the cancellation continues, after everything was stopped and released: what stops a
        # service and what releases a resource may wait, and is not interrupted
        assert isinstance(await running.outcome(), asyncio.CancelledError)
        assert running.task.cancelled()
        assert journal.events[3:] == ["stop b", "b has stopped", "stop a", "close db"]
        log = running.log.getvalue()
        assert "INFO izumi.distage.roles: Waiting for termination...\n" in log
        assert "WARNING izumi.distage.roles: Termination requested\n" in log
        assert log.endswith("INFO izumi.distage.roles: Application finished\n")

    observed(scenario)


def test_with_exit_immediately_the_services_are_stopped_as_soon_as_they_have_started(
    flavour: Flavour,
) -> None:
    journal = Journal()
    module = ModuleDef()
    flavour.service(module, journal, "a")
    flavour.service(module, journal, "b")

    result = must_launch(RoleAppMain(module), ":a", ":b")

    assert journal.events == ["start a()", "start b()", "stop b", "stop a"]
    assert "Waiting for termination" not in result.stderr


# ---- the shutdown initiator ----


# Upstream "Roles have access to AppShutdownInitiator": a component ends the application.
@pytest.mark.parametrize("cause", [None, ValueError("the listener died")], ids=["plain", "cause"])
def test_a_component_ends_the_application(flavour: Flavour, cause: Exception | None) -> None:
    journal = Journal()

    def self_stopping(shutdown: ShutdownInitiator) -> RoleService:
        def give_up() -> None:
            shutdown.initiate(cause)
            shutdown.initiate(RuntimeError("only the first call counts"))

        # after the service has started: the launch waits by then
        def later() -> None:
            asyncio.get_running_loop().call_later(0.01, give_up)

        return flavour.new_service(journal, "s", on_start=later)

    module = ModuleDef()
    tag = RoleTag(descriptor("s"), RoleKind.SERVICE)
    module.make(RoleService).named("s").annotated(tag).using().func(self_stopping)
    flavour.resource(module, journal, "unused")
    app = RoleAppMain(module, required_roles=[cli.RoleArgs("s", cli.EntrypointArgs.EMPTY)])

    result = launch(app, wait=True)

    # with a cause the launch fails with it, after the services were stopped
    assert result.error is cause
    assert journal.events == ["start s()", "stop s"]
    assert "INFO izumi.distage.roles: Waiting for termination...\n" in result.stderr
    assert "INFO izumi.distage.roles: Shutdown initiated by the application\n" in result.stderr


def test_a_thread_ends_the_application() -> None:
    journal = Journal()
    threads: list[threading.Thread] = []

    def with_worker(shutdown: ShutdownInitiator) -> RoleService:
        def work() -> None:
            journal.add("work")
            shutdown.initiate()

        def start_worker() -> None:
            threads.append(threading.Thread(target=work))
            threads[0].start()

        return SyncService(journal, "s", start_worker, lambda: threads[0].join())

    module = ModuleDef()
    tag = RoleTag(descriptor("s"), RoleKind.SERVICE)
    module.make(RoleService).named("s").annotated(tag).using().func(with_worker)

    must_launch(RoleAppMain(module), ":s", wait=True)

    assert journal.events == ["start s()", "work", "stop s"]
    # after the launch a request changes nothing and fails nothing
    assert not threads[0].is_alive()


def test_the_end_asked_for_by_a_task_still_starts_the_services_and_stops_them_at_once(
    flavour: Flavour,
) -> None:
    journal = Journal()

    def asking(shutdown: ShutdownInitiator) -> RoleTask:
        return flavour.new_task(journal, "t", lambda _: shutdown.initiate())

    module = ModuleDef()
    tag = RoleTag(descriptor("t"), RoleKind.TASK)
    module.make(RoleTask).named("t").annotated(tag).using().func(asking)
    flavour.service(module, journal, "s")

    must_launch(RoleAppMain(module), ":s", ":t", wait=True)

    assert journal.events == ["task t()", "start s()", "stop s"]


def test_a_cause_without_services_is_what_the_launch_fails_with(flavour: Flavour) -> None:
    journal = Journal()
    boom = ValueError("gave up")

    def asking(shutdown: ShutdownInitiator) -> RoleTask:
        return flavour.new_task(journal, "t", lambda _: shutdown.initiate(boom))

    module = ModuleDef()
    tag = RoleTag(descriptor("t"), RoleKind.TASK)
    module.make(RoleTask).named("t").annotated(tag).using().func(asking)
    flavour.task(module, journal, "next")
    flavour.resource(module, journal, "r")
    flavour.task(module, journal, "last", s("r"))

    result = launch(RoleAppMain(module), ":t", ":next", ":last", wait=True)

    # the tasks that follow still run: a request to stop is for what waits
    assert result.error is boom
    assert journal.events == ["open r", "task t()", "task next()", "task last()", "close r"]


def test_a_cause_that_is_no_exception_is_refused_at_the_call() -> None:
    journal = Journal()
    refusals: list[str] = []
    interruptions = [Halt("stop"), KeyboardInterrupt(), SystemExit(3), asyncio.CancelledError()]

    def asking(shutdown: ShutdownInitiator) -> RoleService:
        def ask() -> None:
            for interruption in interruptions:
                with pytest.raises(TypeError) as raised:
                    shutdown.initiate(untyped(interruption))
                refusals.append(str(raised.value))
            # a call that was refused is not the first call
            shutdown.initiate()

        return SyncService(journal, "s", ask, None)

    module = ModuleDef()
    tag = RoleTag(descriptor("s"), RoleKind.SERVICE)
    module.make(RoleService).named("s").annotated(tag).using().func(asking)

    must_launch(RoleAppMain(module), ":s", wait=True)

    assert journal.events == ["start s()", "stop s"]
    assert refusals == [
        f"the cause of a shutdown is an Exception, not {name}: "
        "what interrupts a program is raised, not given as a cause"
        for name in ("Halt", "KeyboardInterrupt", "SystemExit", "CancelledError")
    ]


def test_a_cause_given_while_the_application_is_stopped_still_fails_the_launch(
    flavour: Flavour,
) -> None:
    # by what stops a service
    journal = Journal()
    late = ValueError("could not flush")

    def flushing(shutdown: ShutdownInitiator) -> RoleService:
        return flavour.new_service(journal, "s", on_stop=lambda: shutdown.initiate(late))

    module = ModuleDef()
    tag = RoleTag(descriptor("s"), RoleKind.SERVICE)
    module.make(RoleService).named("s").annotated(tag).using().func(flushing)
    flavour.service(module, journal, "other")

    result = launch(RoleAppMain(module), ":other", ":s")

    assert result.error is late
    assert journal.events == ["start other()", "start s()", "stop s", "stop other"]

    # by what releases a resource
    journal.reset()
    lost = ValueError("could not close")

    def resource(shutdown: ShutdownInitiator) -> Iterator[str]:
        yield "r"
        shutdown.initiate(lost)

    module = ModuleDef()
    module.make(str).named("r").using().from_resource(Lifecycle.from_generator(resource))
    flavour.task(module, journal, "t", s("r"))

    assert launch(RoleAppMain(module), ":t").error is lost
    assert journal.events == ["task t()"]


def test_a_cause_and_a_task_that_fails_are_raised_together(flavour: Flavour) -> None:
    journal = Journal()
    gave_up, boom = ValueError("gave up"), KeyError("boom")

    def asking(shutdown: ShutdownInitiator) -> RoleTask:
        def work(_: cli.EntrypointArgs) -> None:
            shutdown.initiate(gave_up)
            raise boom

        return flavour.new_task(journal, "t", work)

    module = ModuleDef()
    tag = RoleTag(descriptor("t"), RoleKind.TASK)
    module.make(RoleTask).named("t").annotated(tag).using().func(asking)

    failures = launch(RoleAppMain(module), ":t").raised(RoleAppFailures)

    # the cause comes first: it is why the application was to end
    cause, task = failures.exceptions
    assert cause is gave_up
    assert str(task) == "the task :t failed: KeyError: 'boom'"


def test_a_cause_is_raised_together_with_what_else_failed() -> None:
    journal = Journal()
    boom = ValueError("the listener died")

    def asking(shutdown: ShutdownInitiator) -> RoleService:
        return SyncService(
            journal, "s", lambda: shutdown.initiate(boom), fail(RuntimeError("stuck"))
        )

    module = ModuleDef()
    tag = RoleTag(descriptor("s"), RoleKind.SERVICE)
    module.make(RoleService).named("s").annotated(tag).using().func(asking)

    failures = launch(RoleAppMain(module), ":s", wait=True).raised(RoleAppFailures)

    cause, stop = failures.exceptions
    assert cause is boom
    assert isinstance(stop, RoleAppError)
    assert failures.message == (
        "ValueError: the listener died\nthe service :s failed to stop: RuntimeError: stuck"
    )


def test_a_request_after_the_launch_has_ended_changes_nothing() -> None:
    kept: list[ShutdownInitiator] = []

    def keeping(shutdown: ShutdownInitiator) -> RoleTask:
        kept.append(shutdown)
        return SyncTask(Journal(), "t", None)

    module = ModuleDef()
    tag = RoleTag(descriptor("t"), RoleKind.TASK)
    module.make(RoleTask).named("t").annotated(tag).using().func(keeping)
    app = RoleAppMain(module)

    must_launch(app, ":t")
    kept[0].initiate(ValueError("too late"))
    must_launch(app, ":t")

    assert kept[0] is not kept[1]


# ---- cancellation at each stage ----


def test_a_launch_cancelled_before_it_starts_constructs_nothing() -> None:
    journal = Journal()

    async def scenario() -> None:
        module = ModuleDef()
        SYNC.resource(module, journal, "r")
        SYNC.task(module, journal, "t", s("r"))
        running = Background(RoleAppMain(module), ":t")
        running.task.cancel()
        assert isinstance(await running.outcome(), asyncio.CancelledError)

    observed(scenario)
    assert journal.events == []


def test_a_launch_cancelled_while_a_component_is_made_releases_what_was_acquired() -> None:
    journal = Journal()

    async def scenario() -> None:
        blocked = Blocked()

        async def slow() -> int:
            journal.add("making the slow component")
            await blocked.wait()
            return 1

        module = ModuleDef()
        SYNC.resource(module, journal, "r")
        module.make(int).using().functoid(Functoid.of(slow).add_dependency(s("r")))
        SYNC.task(module, journal, "t", DIKey.of(int))
        running = Background(RoleAppMain(module), ":t")
        await reached(blocked.waiting, "the constructor")

        running.task.cancel()

        assert isinstance(await running.outcome(), asyncio.CancelledError)
        assert journal.events == ["open r", "making the slow component", "close r"]

    observed(scenario)


def test_a_launch_cancelled_while_a_task_runs_starts_no_further_role() -> None:
    journal = Journal()

    async def scenario() -> None:
        blocked = Blocked()

        class Slow(RoleTask):
            @typing.override
            async def start(self, args: cli.EntrypointArgs) -> None:
                journal.add("task slow")
                await blocked.wait()

        module = ModuleDef()
        SYNC.resource(module, journal, "r")
        tag = RoleTag(descriptor("slow"), RoleKind.TASK)
        module.make(RoleTask).named("slow").annotated(tag).using().functoid(
            Functoid.pure(Slow()).add_dependency(s("r"))
        )
        SYNC.task(module, journal, "second")
        SYNC.service(module, journal, "svc")
        running = Background(RoleAppMain(module), ":slow", ":second", ":svc")
        await reached(blocked.waiting, "the task")

        running.task.cancel()

        assert isinstance(await running.outcome(), asyncio.CancelledError)
        assert journal.events == ["open r", "task slow", "close r"]
        assert "Task finished" not in running.log.getvalue()
        assert running.log.getvalue().endswith("Application finished\n")

    observed(scenario)


def test_a_cancellation_between_two_roles_that_never_wait_is_delivered_before_the_next() -> None:
    # between two tasks
    journal = Journal()
    module = ModuleDef()
    SYNC.resource(module, journal, "r")
    SYNC.task(module, journal, "first", s("r"), work=lambda _: cancel_launch())
    SYNC.task(module, journal, "second")
    SYNC.service(module, journal, "svc")

    async def tasks() -> None:
        running = Background(RoleAppMain(module), ":first", ":second", ":svc")
        assert isinstance(await running.outcome(), asyncio.CancelledError)

    observed(tasks)
    assert journal.events == ["open r", "task first()", "close r"]

    # between the last task and the first service
    journal.reset()

    async def task_and_service() -> None:
        running = Background(RoleAppMain(module), ":first", ":svc")
        assert isinstance(await running.outcome(), asyncio.CancelledError)

    observed(task_and_service)
    assert journal.events == ["open r", "task first()", "close r"]

    # between two services: the one that runs is stopped
    journal = Journal()
    services = ModuleDef()
    SYNC.resource(services, journal, "r")
    SYNC.service(services, journal, "s1", s("r"), on_start=cancel_launch)
    SYNC.service(services, journal, "s2")

    async def two_services() -> None:
        running = Background(RoleAppMain(services), ":s1", ":s2")
        assert isinstance(await running.outcome(), asyncio.CancelledError)

    observed(two_services)
    assert journal.events == ["open r", "start s1()", "stop s1", "close r"]


def test_a_cancellation_that_is_pending_when_the_roles_have_started_arrives_before_the_stops() -> (
    None
):
    journal = Journal()

    class Cancelling(RoleService):
        """Its start asks for the cancellation of the launch; what stops it takes its time."""

        @typing.override
        def start(self, args: cli.EntrypointArgs) -> Stop:
            journal.add("start cancelling")
            cancel_launch()
            return self.stop

        async def stop(self) -> None:
            journal.add("stopping")
            await asyncio.sleep(0)
            journal.add("stopped")

    module = ModuleDef()
    ASYNC.resource(module, journal, "r")
    tag = RoleTag(descriptor("cancelling"), RoleKind.SERVICE)
    module.make(RoleService).named("cancelling").annotated(tag).using().functoid(
        Functoid.pure(Cancelling()).add_dependency(s("r"))
    )

    async def scenario() -> None:
        # with nothing to wait for, only the launcher can let the cancellation arrive
        running = Background(RoleAppMain(module), ":cancelling", exit_immediately=True)
        assert isinstance(await running.outcome(), asyncio.CancelledError)

    observed(scenario)
    # the stop and the release ran to their ends: the cancellation did not land in them
    assert journal.events == ["open r", "start cancelling", "stopping", "stopped", "close r"]


def test_a_cancellation_that_is_pending_after_the_last_task_arrives_before_the_release() -> None:
    journal = Journal()
    module = ModuleDef()
    ASYNC.resource(module, journal, "r")
    SYNC.task(module, journal, "t", s("r"), work=lambda _: cancel_launch())

    async def scenario() -> None:
        running = Background(RoleAppMain(module), ":t")
        assert isinstance(await running.outcome(), asyncio.CancelledError)

    observed(scenario)
    assert journal.events == ["open r", "task t()", "close r"]


def test_a_cancellation_that_is_pending_when_a_start_fails_arrives_before_the_stops() -> None:
    journal = Journal()

    def cancel_and_fail() -> None:
        cancel_launch()
        raise ValueError("boom")

    module = ModuleDef()
    ASYNC.service(module, journal, "first", on_stop=lambda: journal.add("first has stopped"))
    SYNC.service(module, journal, "bad", on_start=cancel_and_fail)

    async def scenario() -> None:
        running = Background(RoleAppMain(module), ":first", ":bad")
        # the cancellation continues; the failure of the start is its note
        assert isinstance(await running.outcome(), asyncio.CancelledError)

    observed(scenario)
    assert journal.events == ["start first()", "start bad()", "stop first", "first has stopped"]


def test_a_launch_cancelled_while_a_service_starts_stops_those_that_run(flavour: Flavour) -> None:
    journal = Journal()

    async def scenario() -> None:
        blocked = Blocked()

        class Slow(RoleService):
            @typing.override
            async def start(self, args: cli.EntrypointArgs) -> Stop:
                journal.add("start slow")
                await blocked.wait()
                return lambda: journal.add("stop slow")

        module = ModuleDef()
        flavour.resource(module, journal, "r")
        flavour.service(module, journal, "s1", s("r"))
        tag = RoleTag(descriptor("slow"), RoleKind.SERVICE)
        module.make(RoleService).named("slow").annotated(tag).using().value(Slow())
        flavour.service(module, journal, "s3")
        running = Background(RoleAppMain(module), ":s1", ":slow", ":s3")
        await reached(blocked.waiting, "the service")

        running.task.cancel()

        assert isinstance(await running.outcome(), asyncio.CancelledError)
        # the service that was starting never ran, so there is nothing of it to stop
        assert journal.events == ["open r", "start s1()", "start slow", "stop s1", "close r"]

    observed(scenario)


def test_a_second_cancellation_is_delivered_to_what_is_awaited_then() -> None:
    journal = Journal()

    async def scenario() -> None:
        up = asyncio.Event()
        blocked = Blocked()

        class Stubborn(RoleService):
            @typing.override
            def start(self, args: cli.EntrypointArgs) -> Stop:
                journal.add("start stubborn")
                up.set()
                return self.stop

            async def stop(self) -> None:
                journal.add("stop stubborn")
                try:
                    await blocked.wait()
                finally:
                    journal.add("the stop of stubborn was cancelled")

        module = ModuleDef()
        SYNC.resource(module, journal, "r")
        SYNC.service(module, journal, "first", s("r"))
        tag = RoleTag(descriptor("stubborn"), RoleKind.SERVICE)
        module.make(RoleService).named("stubborn").annotated(tag).using().value(Stubborn())
        running = Background(RoleAppMain(module), ":first", ":stubborn")
        await reached(up, "the services to start")
        assert await running.still_runs()

        running.task.cancel()
        await reached(blocked.waiting, "the stop that waits")
        running.task.cancel()

        # nothing is shielded; the other services are stopped all the same, and what was
        # acquired is released
        assert isinstance(await running.outcome(), asyncio.CancelledError)
        assert journal.events == [
            "open r",
            "start first()",
            "start stubborn",
            "stop stubborn",
            "the stop of stubborn was cancelled",
            "stop first",
            "close r",
        ]

    observed(scenario)


def test_a_cancellation_during_the_release_is_delivered_to_the_release() -> None:
    journal = Journal()

    async def scenario() -> None:
        blocked = Blocked()

        async def release(value: str) -> None:
            journal.add(f"closing {value}")
            try:
                await blocked.wait()
            finally:
                journal.add(f"the release of {value} was cancelled")

        module = ModuleDef()
        SYNC.resource(module, journal, "first")
        module.make(str).named("slow").using().from_resource(
            depending(Lifecycle.make(lambda: "slow", release), s("first"))
        )
        SYNC.task(module, journal, "t", s("slow"))
        running = Background(RoleAppMain(module), ":t")
        await reached(blocked.waiting, "the release that waits")

        running.task.cancel()

        assert isinstance(await running.outcome(), asyncio.CancelledError)
        assert journal.events == [
            "open first",
            "task t()",
            "closing slow",
            "the release of slow was cancelled",
            "close first",
        ]

    observed(scenario)


def test_an_interrupt_from_a_role_stops_and_releases_and_continues(flavour: Flavour) -> None:
    halt = Halt("interrupted")

    # from a task
    journal = Journal()
    module = ModuleDef()
    flavour.resource(module, journal, "r")
    flavour.task(module, journal, "t", s("r"), work=lambda _: _raise(halt))
    flavour.task(module, journal, "next")
    assert launch(RoleAppMain(module), ":t", ":next").error is halt
    assert journal.events == ["open r", "task t()", "close r"]

    # from the start of a service
    journal = Journal()
    module = ModuleDef()
    flavour.resource(module, journal, "r")
    flavour.service(module, journal, "s1", s("r"))
    flavour.service(module, journal, "s2", on_start=lambda: _raise(halt))
    flavour.service(module, journal, "s3")
    assert launch(RoleAppMain(module), ":s1", ":s2", ":s3").error is halt
    assert journal.events == ["open r", "start s1()", "start s2()", "stop s1", "close r"]

    # from the stop of a service: the others are stopped all the same
    journal = Journal()
    module = ModuleDef()
    flavour.resource(module, journal, "r")
    flavour.service(module, journal, "s1", s("r"))
    flavour.service(module, journal, "s2", on_stop=lambda: _raise(halt))
    assert launch(RoleAppMain(module), ":s1", ":s2").error is halt
    assert journal.events == [
        "open r",
        "start s1()",
        "start s2()",
        "stop s2",
        "stop s1",
        "close r",
    ]


def _raise(error: BaseException) -> None:
    raise error
