"""`RoleAppMain.main`: the launch of a program, its exit status and its signals, in this process."""

import asyncio
import signal
import sys
import threading
import typing
from collections.abc import Callable, Iterator

import pytest

from izumi.distage import ModuleDef, cli
from izumi.distage.roles import (
    BUNDLED_ROLES,
    RoleAppMain,
    RoleKind,
    RoleService,
    RoleTag,
    RoleTask,
    ShutdownInitiator,
    Stop,
)
from tests.roles.support import (
    SYNC,
    Flavour,
    Journal,
    Surroundings,
    Unprintable,
    descriptor,
    fail,
    s,
)

needs_signals = pytest.mark.skipif(
    sys.platform == "win32", reason="the event loop of this platform has no add_signal_handler"
)

STOP_SIGNALS = [signal.SIGINT, signal.SIGTERM]


@pytest.fixture(autouse=True)
def signals_of_a_program() -> Iterator[None]:
    """
    Give the signals the handlers that a program starts with in the foreground. A test run that
    a shell started in the background inherits SIGINT as ignored, and an interrupt that a test
    sends to itself would then never arrive.
    """
    interrupt = signal.signal(signal.SIGINT, signal.default_int_handler)
    terminate = signal.signal(signal.SIGTERM, signal.SIG_DFL)
    try:
        yield
    finally:
        signal.signal(signal.SIGINT, interrupt)
        signal.signal(signal.SIGTERM, terminate)


def main(app: RoleAppMain, *args: str) -> None:
    """Run the application as a program; it must leave the root logger and the signals alone."""
    before = Surroundings.now()
    try:
        app.main(args)
    finally:
        assert Surroundings.now() == before, "main changed the root logger or a signal handler"


def soon(action: Callable[[], object]) -> None:
    """Have the event loop call `action` once it has had some turns."""
    asyncio.get_running_loop().call_later(0.01, action)


class Lingering(RoleTask):
    """A task that sends its process a signal and then takes long enough for it to be handled."""

    def __init__(self, journal: Journal, number: signal.Signals) -> None:
        self.journal = journal
        self.number = number

    @typing.override
    async def start(self, args: cli.EntrypointArgs) -> None:
        self.journal.add("task lingering")
        signal.raise_signal(self.number)
        await asyncio.sleep(0.05)
        self.journal.add("lingering is done")


class LingeringService(RoleService):
    """A service that sends its process a signal while it starts."""

    def __init__(self, journal: Journal, number: signal.Signals) -> None:
        self.journal = journal
        self.number = number

    @typing.override
    async def start(self, args: cli.EntrypointArgs) -> Stop:
        self.journal.add("start lingering")
        signal.raise_signal(self.number)
        await asyncio.sleep(0.05)
        return lambda: self.journal.add("stop lingering")


# ---- the exit status ----


def test_main_returns_when_the_launch_succeeded(capsys: pytest.CaptureFixture[str]) -> None:
    journal = Journal()
    module = ModuleDef()
    SYNC.task(module, journal, "t")

    main(RoleAppMain(module), ":t", "a")

    assert journal.events == ["task t(a)"]
    captured = capsys.readouterr()
    # the log of a program goes to its standard error
    assert captured.out == "" and "Task finished task=t" in captured.err


def test_main_takes_the_command_line_of_the_process(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "argv", ["shop", "-ll", "error", ":help"])

    RoleAppMain(BUNDLED_ROLES, name="shop").main()

    captured = capsys.readouterr()
    assert captured.out.startswith("shop\n\nGeneral commandline format:")
    assert captured.err == ""


def test_main_prints_the_error_and_exits_with_status_1(
    flavour: Flavour, capsys: pytest.CaptureFixture[str]
) -> None:
    journal = Journal()
    boom = ValueError("boom")
    module = ModuleDef()
    flavour.resource(module, journal, "r")
    flavour.task(module, journal, "bad", s("r"), work=lambda _: fail(boom)())

    with pytest.raises(SystemExit) as raised:
        main(RoleAppMain(module), "-ll", "error", ":bad")

    assert raised.value.code == 1
    assert raised.value.__cause__ is not None and raised.value.__cause__.__cause__ is boom
    assert capsys.readouterr().err == "the task :bad failed: ValueError: boom\n"
    assert journal.events == ["open r", "task bad()", "close r"]


def test_main_exits_with_status_1_for_a_command_line_that_is_refused(
    capsys: pytest.CaptureFixture[str],
) -> None:
    journal = Journal()
    module = ModuleDef()
    SYNC.task(module, journal, "known")

    for args in ([":nope"], [], ["--nope", ":known"], [":known", ":known"]):
        with pytest.raises(SystemExit) as raised:
            main(RoleAppMain(module), *args)
        assert raised.value.code == 1, args
        captured = capsys.readouterr()
        assert captured.out == "" and captured.err != "", args
    assert journal.events == []


def test_main_prints_every_failure_of_the_launch(capsys: pytest.CaptureFixture[str]) -> None:
    module = ModuleDef()
    SYNC.service(module, Journal(), "a", on_stop=fail(ValueError("stuck")))
    SYNC.service(module, Journal(), "b", on_start=fail(ValueError("boom")))

    with pytest.raises(SystemExit):
        main(RoleAppMain(module), "-ll", "critical", ":a", ":b")

    assert capsys.readouterr().err == (
        "the service :b failed to start: ValueError: boom\n"
        "the service :a failed to stop: ValueError: stuck (2 sub-exceptions)\n"
    )


def test_main_exits_with_status_1_for_a_cause_of_the_shutdown(
    flavour: Flavour, capsys: pytest.CaptureFixture[str]
) -> None:
    journal = Journal()

    def giving_up(shutdown: ShutdownInitiator) -> RoleService:
        return flavour.new_service(journal, "s", on_start=lambda: shutdown.initiate(Unprintable()))

    module = ModuleDef()
    tag = RoleTag(descriptor("s"), RoleKind.SERVICE)
    module.make(RoleService).named("s").annotated(tag).using().func(giving_up)

    with pytest.raises(SystemExit) as raised:
        main(RoleAppMain(module), "-ll", "error", ":s")

    # also for a cause whose text cannot be built
    assert raised.value.code == 1
    assert capsys.readouterr().err == "Unprintable\n"
    assert journal.events == ["start s()", "stop s"]


# ---- signals ----


@needs_signals
@pytest.mark.parametrize("number", STOP_SIGNALS, ids=lambda number: number.name)
def test_a_signal_while_the_services_run_is_the_normal_end(
    flavour: Flavour, number: signal.Signals, capsys: pytest.CaptureFixture[str]
) -> None:
    journal = Journal()
    during: list[object] = []

    def handlers_now() -> None:
        during.append((signal.getsignal(signal.SIGINT), signal.getsignal(signal.SIGTERM)))

    module = ModuleDef()
    flavour.resource(module, journal, "r")
    flavour.service(module, journal, "a", s("r"), on_stop=handlers_now)
    flavour.service(
        module, journal, "b", on_start=lambda: soon(lambda: signal.raise_signal(number))
    )

    main(RoleAppMain(module), ":a", ":b")

    assert journal.events == ["open r", "start a()", "start b()", "stop b", "stop a", "close r"]
    log = capsys.readouterr().err
    assert "INFO izumi.distage.roles: Waiting for termination...\n" in log
    assert f"WARNING izumi.distage.roles: Termination requested signal={number.name}\n" in log
    # from the first signal on, a signal has its default effect
    assert during == [(signal.default_int_handler, signal.SIG_DFL)]


@needs_signals
@pytest.mark.parametrize("number", STOP_SIGNALS, ids=lambda number: number.name)
def test_a_signal_before_the_tasks_are_done_fails_the_launch(
    number: signal.Signals, capsys: pytest.CaptureFixture[str]
) -> None:
    journal = Journal()
    module = ModuleDef()
    SYNC.resource(module, journal, "r")
    tag = RoleTag(descriptor("lingering"), RoleKind.TASK)
    module.make(RoleTask).named("lingering").annotated(tag).using().value(
        Lingering(journal, number)
    )
    SYNC.task(module, journal, "second", s("r"))
    SYNC.service(module, journal, "svc")

    with pytest.raises(SystemExit) as raised:
        main(RoleAppMain(module), "-ll", "error", ":lingering", ":second", ":svc")

    assert raised.value.code == 1
    # the task that ran was not interrupted; the next one did not start
    assert journal.events == ["open r", "task lingering", "lingering is done", "close r"]
    assert capsys.readouterr().err == (
        f"interrupted before the task :second: received {number.name}\n"
    )


@needs_signals
@pytest.mark.parametrize("number", STOP_SIGNALS, ids=lambda number: number.name)
def test_a_signal_while_the_services_start_starts_no_further_service(
    number: signal.Signals, capsys: pytest.CaptureFixture[str]
) -> None:
    journal = Journal()
    module = ModuleDef()
    SYNC.resource(module, journal, "r")
    SYNC.service(module, journal, "first", s("r"))
    tag = RoleTag(descriptor("lingering"), RoleKind.SERVICE)
    module.make(RoleService).named("lingering").annotated(tag).using().value(
        LingeringService(journal, number)
    )
    SYNC.service(module, journal, "last")

    # and that is the normal end
    main(RoleAppMain(module), ":first", ":lingering", ":last")

    assert journal.events == [
        "open r",
        "start first()",
        "start lingering",
        "stop lingering",
        "stop first",
        "close r",
    ]
    assert "Termination requested" in capsys.readouterr().err


@needs_signals
def test_the_handlers_that_the_signals_had_are_back_after_main() -> None:
    journal = Journal()
    received: list[int] = []

    def own(number: int, frame: object) -> None:
        del frame
        received.append(number)

    module = ModuleDef()
    SYNC.service(
        module, journal, "s", on_start=lambda: soon(lambda: signal.raise_signal(signal.SIGTERM))
    )
    SYNC.task(module, journal, "t")
    app = RoleAppMain(module)
    previous = signal.signal(signal.SIGTERM, own)
    try:
        # after a launch that a signal ended, and after one that ended by itself
        main(app, "-ll", "error", ":s")
        main(app, "-ll", "error", ":t")
        with pytest.raises(SystemExit):
            main(app, "-ll", "critical", ":nope")
        assert signal.getsignal(signal.SIGTERM) is own
        signal.raise_signal(signal.SIGTERM)
    finally:
        signal.signal(signal.SIGTERM, previous)

    # the signal of the launch went to the launch, the one after it to the handler
    assert received == [signal.SIGTERM]
    assert journal.events == ["start s()", "stop s", "task t()"]


def test_run_async_leaves_the_signals_alone() -> None:
    journal = Journal()
    during: list[object] = []
    module = ModuleDef()
    SYNC.task(module, journal, "t", work=lambda _: during.append(signal.getsignal(signal.SIGTERM)))
    before = signal.getsignal(signal.SIGTERM)

    RoleAppMain(module).run(["-ll", "error", ":t"])

    assert during == [before]


# ---- an event loop without signal handling ----


def refuse_signal_handlers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the event loops of this process refuse signal handlers, as those of Windows do."""

    def add_signal_handler(*args: object) -> None:
        del args
        raise NotImplementedError

    monkeypatch.setattr(asyncio.SelectorEventLoop, "add_signal_handler", add_signal_handler)


@needs_signals
def test_without_signal_handling_an_interrupt_while_the_services_run_is_the_normal_end(
    flavour: Flavour, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    refuse_signal_handlers(monkeypatch)
    journal = Journal()
    pending: list[int] = []

    def cancellations() -> None:
        task = asyncio.current_task()
        assert task is not None
        pending.append(task.cancelling())

    module = ModuleDef()
    flavour.resource(module, journal, "r")
    flavour.service(module, journal, "a", s("r"), on_stop=cancellations)
    flavour.service(
        module, journal, "b", on_start=lambda: soon(lambda: signal.raise_signal(signal.SIGINT))
    )

    # the interrupt cancels the launch, which takes that for the request to stop
    main(RoleAppMain(module), ":a", ":b")

    assert journal.events == ["open r", "start a()", "start b()", "stop b", "stop a", "close r"]
    # the cancellation is taken: what stops the services is not in a cancelled task
    assert pending == [0]
    assert "WARNING izumi.distage.roles: Termination requested\n" in capsys.readouterr().err


@needs_signals
def test_without_signal_handling_an_interrupt_before_the_wait_ends_the_program(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    refuse_signal_handlers(monkeypatch)
    journal = Journal()
    module = ModuleDef()
    SYNC.resource(module, journal, "r")
    tag = RoleTag(descriptor("lingering"), RoleKind.TASK)
    module.make(RoleTask).named("lingering").annotated(tag).using().value(
        Lingering(journal, signal.SIGINT)
    )
    SYNC.task(module, journal, "second", s("r"))

    with pytest.raises(KeyboardInterrupt):
        main(RoleAppMain(module), "-ll", "error", ":lingering", ":second")

    # what was acquired is released first
    assert journal.events == ["open r", "task lingering", "close r"]


@needs_signals
def test_without_signal_handling_main_changes_no_handler_of_a_signal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    refuse_signal_handlers(monkeypatch)
    journal = Journal()
    module = ModuleDef()
    SYNC.task(module, journal, "t")
    failures: list[BaseException] = []

    def program() -> None:
        try:
            RoleAppMain(module).main(["-ll", "error", ":t"])
        except BaseException as failure:
            failures.append(failure)

    # a thread that is not the main one may not set the handler of a signal at all
    thread = threading.Thread(target=program)
    thread.start()
    thread.join()

    assert failures == []
    assert journal.events == ["task t()"]
