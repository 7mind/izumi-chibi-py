"""The log of a launch: the options of its level and its format, and the root logger around it."""

import asyncio
import io
import json
import logging
import re
import typing
from collections.abc import Iterator
from contextlib import contextmanager

import pytest

from izumi.distage import DIKey, ModuleDef, cli
from izumi.distage.roles import (
    BUNDLED_ROLES,
    RoleAppMain,
    RoleDescriptor,
    RoleModuleDef,
    RoleTask,
)
from izumi.distage.roles.logs import TRACE
from tests.roles.support import (
    PATIENCE,
    SYNC,
    Flavour,
    Journal,
    Repo,
    fail,
    launch,
    must_launch,
    refused,
)

TIME = r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}\+00:00"


def messages(log: str) -> list[str]:
    """The lines of a text log without their times."""
    lines = log.split("\n")
    assert lines[-1] == "", "a log ends with a line break"
    stripped: list[str] = []
    for line in lines[:-1]:
        time, _, rest = line.partition(" ")
        assert re.fullmatch(TIME, time), line
        stripped.append(rest)
    return stripped


def shop(journal: Journal, flavour: Flavour = SYNC) -> RoleAppMain:
    module = ModuleDef()
    flavour.task(module, journal, "t")
    flavour.service(module, journal, "s")
    return RoleAppMain(module, name="shop", version="1.2")


@contextmanager
def root_with(handler: logging.Handler, level: int) -> Iterator[logging.Logger]:
    """The root logger with a further handler and another level, for the duration of the block."""
    root = logging.getLogger()
    before = root.level
    root.addHandler(handler)
    root.setLevel(level)
    try:
        yield root
    finally:
        root.removeHandler(handler)
        root.setLevel(before)


class Collecting(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


# ---- the events of the launcher ----


def test_the_launcher_logs_what_it_does(flavour: Flavour) -> None:
    result = must_launch(shop(Journal(), flavour), ":t", ":s")

    assert messages(result.stderr) == [
        "INFO izumi.distage.roles: Application is about to start application=shop version=1.2",
        'INFO izumi.distage.roles: Roles launching="[t, s]" available="[s, t]"',
        "INFO izumi.distage.roles: Planning finished activation=(empty) steps=2",
        "INFO izumi.distage.roles: Going to run tasks tasks=1",
        "INFO izumi.distage.roles: Task is about to start task=t",
        "INFO izumi.distage.roles: Task finished task=t",
        "INFO izumi.distage.roles: Going to run services services=1",
        "INFO izumi.distage.roles: Role is about to initialize role=s",
        "INFO izumi.distage.roles: Role initialized role=s",
        "INFO izumi.distage.roles: Going to shut down...",
        "INFO izumi.distage.roles: Role stopped role=s",
        "INFO izumi.distage.roles: Application finished",
    ]
    # the log goes to the standard error, and nothing else to the standard output
    assert result.stdout == ""


def test_a_launch_without_services_says_so() -> None:
    result = must_launch(shop(Journal()), ":t")

    assert messages(result.stderr)[-2:] == [
        "INFO izumi.distage.roles: No services to run, exiting...",
        "INFO izumi.distage.roles: Application finished",
    ]
    assert "Going to run services" not in result.stderr


def test_an_application_without_a_name_logs_none() -> None:
    module = ModuleDef()
    SYNC.task(module, Journal(), "t")

    result = must_launch(RoleAppMain(module), ":t")

    assert messages(result.stderr)[0] == "INFO izumi.distage.roles: Application is about to start"


# ---- the options ----


def test_the_level_option_selects_what_is_logged() -> None:
    app = shop(Journal())

    debug = must_launch(app, "-ll", "DEBUG", ":t")
    assert 'DEBUG izumi.distage.roles: Plan plan="plan for RoleTask@t under the' in debug.stderr
    assert "DEBUG" not in must_launch(app, ":t").stderr
    assert "DEBUG" not in must_launch(app, "--log-level-root=info", ":t").stderr
    assert must_launch(app, "--log-level-root=error", ":t", ":s").stderr == ""
    assert must_launch(app, "-ll", "critical", ":t").stderr == ""

    # at the level of warnings the launcher says what it warns of and nothing else
    module = ModuleDef()
    SYNC.task(module, Journal(), "t")
    module.make(int).tagged(Repo.Prod).using().value(1)
    for spelling in ("warn", "warning", "Warn", "WARNING"):
        warned = must_launch(RoleAppMain(module), "-ll", spelling, ":t")
        assert messages(warned.stderr) == [
            "WARNING izumi.distage.roles: Some axes have no choice, neither on the command line "
            "nor by default axes=repo:(prod|dummy)"
        ]


def test_an_unknown_level_or_format_is_refused_before_anything_runs() -> None:
    journal = Journal()
    app = shop(journal)

    refused(
        app,
        ["-ll", "loud", ":t"],
        'unknown log level "loud" (levels: trace, debug, info, warn, error, critical)',
    )
    refused(app, ["-ll", "5", ":t"], 'unknown log level "5"')
    refused(app, ["-lf", "xml", ":t"], 'unknown log format "xml" (formats: text, json)')
    assert journal.events == []


def test_the_format_option_selects_text_or_json_lines() -> None:
    app = shop(Journal())

    text = must_launch(app, "-lf", "TEXT", ":t")
    assert "INFO izumi.distage.roles: Task finished task=t" in messages(text.stderr)

    structured = must_launch(app, "-lf", "json", "-ll", "trace", ":t", ":s")
    entries = [json.loads(line) for line in structured.stderr.splitlines()]
    assert len(entries) == 13
    for entry in entries:
        assert list(entry)[:4] == ["time", "level", "logger", "message"]
        assert re.fullmatch(TIME, entry["time"])
        assert entry["logger"] == "izumi.distage.roles"
    without_time = [{k: v for k, v in entry.items() if k != "time"} for entry in entries]
    assert without_time[0] == {
        "level": "INFO",
        "logger": "izumi.distage.roles",
        "message": "Application is about to start",
        "application": "shop",
        "version": "1.2",
    }
    # structured values stay structured
    assert without_time[1] == {
        "level": "INFO",
        "logger": "izumi.distage.roles",
        "message": "Roles",
        "launching": ["t", "s"],
        "available": ["s", "t"],
    }
    assert without_time[2]["steps"] == 2
    assert without_time[3]["level"] == "DEBUG"
    assert without_time[3]["plan"].startswith("plan for RoleTask@t, RoleService@s under")
    assert "\n" in without_time[3]["plan"]


# ---- the loggers of components ----


class Chatty(RoleTask):
    descriptor = RoleDescriptor("chatty")

    def __init__(self, log: logging.Logger) -> None:
        self.log = log

    @typing.override
    def start(self, args: cli.EntrypointArgs) -> None:
        self.log.log(TRACE, "finest")
        self.log.critical("worst")
        self.log.debug("fine %s", "print")
        self.log.info("with fields", extra={"count": 3, "who": "a b", "tags": ("x", "y")})
        try:
            raise ValueError("boom")
        except ValueError:
            self.log.exception("failed")


def chatty() -> RoleAppMain:
    module = RoleModuleDef()
    module.make_role(Chatty)
    return RoleAppMain(module)


def test_the_loggers_of_components_reach_the_log_of_the_launch() -> None:
    name = f"{Chatty.__module__}.{Chatty.__qualname__}"

    result = must_launch(chatty(), "-ll", "trace", ":chatty")

    own = [line for line in result.stderr.split("\n") if "izumi.distage.roles" not in line]
    assert [re.sub(TIME + " ", "", line) for line in own[:5]] == [
        f"TRACE {name}: finest",
        f"CRITICAL {name}: worst",
        f"DEBUG {name}: fine print",
        f'INFO {name}: with fields count=3 who="a b" tags="[x, y]"',
        f"ERROR {name}: failed",
    ]
    # the traceback follows the record
    assert own[5] == "Traceback (most recent call last):"
    assert own[-2] == "ValueError: boom"

    at_debug = must_launch(chatty(), "-ll", "debug", ":chatty")
    assert "finest" not in at_debug.stderr and "fine print" in at_debug.stderr
    at_default = must_launch(chatty(), ":chatty")
    assert "fine print" not in at_default.stderr and "worst" in at_default.stderr


def test_the_json_lines_of_components_carry_their_fields_and_tracebacks() -> None:
    result = must_launch(chatty(), "-ll", "trace", "-lf", "json", ":chatty")

    lines = result.stderr.splitlines()
    entries = [json.loads(line) for line in lines]
    own = [entry for entry in entries if entry["logger"] != "izumi.distage.roles"]
    assert [(entry["level"], entry["message"]) for entry in own] == [
        ("TRACE", "finest"),
        ("CRITICAL", "worst"),
        ("DEBUG", "fine print"),
        ("INFO", "with fields"),
        ("ERROR", "failed"),
    ]
    assert {k: v for k, v in own[3].items() if k not in ("time", "logger")} == {
        "level": "INFO",
        "message": "with fields",
        "count": 3,
        "who": "a b",
        "tags": ["x", "y"],
    }
    assert own[4]["exception"].startswith("Traceback (most recent call last):\n")
    assert own[4]["exception"].endswith("ValueError: boom")
    # one object per line, whatever a record holds
    assert len(lines) == len(entries)


def test_a_json_line_keeps_its_own_fields_and_renders_what_json_cannot_express() -> None:
    class Odd(RoleTask):
        descriptor = RoleDescriptor("odd")

        def __init__(self, log: logging.Logger) -> None:
            self.log = log

        @typing.override
        def start(self, args: cli.EntrypointArgs) -> None:
            self.log.info("odd", extra={"level": "forged", "time": 0, "value": {1, 2} - {2}})

    module = RoleModuleDef()
    module.make_role(Odd)

    result = must_launch(RoleAppMain(module), "-lf", "json", ":odd")

    (entry,) = [e for e in map(json.loads, result.stderr.splitlines()) if e["message"] == "odd"]
    assert entry["level"] == "INFO" and re.fullmatch(TIME, entry["time"])
    assert entry["value"] == "{1}"


def strict(line: str) -> dict[str, object]:
    """Decode a line as JSON proper: the constants NaN and Infinity are no JSON."""

    def refuse(constant: str) -> object:
        raise AssertionError(f"{constant} is not JSON: {line}")

    entry: dict[str, object] = json.loads(line, parse_constant=refuse)
    return entry


class Speechless:
    """A value that can be rendered in no way."""

    def __repr__(self) -> str:
        raise RuntimeError("no repr")

    def __str__(self) -> str:
        raise RuntimeError("no str")


def awkward_values() -> dict[str, object]:
    circular: list[object] = [1]
    circular.append(circular)
    return {
        "nan": float("nan"),
        "inf": float("inf"),
        "minus": float("-inf"),
        "nested": {"values": [1.5, float("nan")], "fine": True},
        "bytes": b"raw",
        "keys": {(1, 2): "tuple key"},
        "circular": circular,
        "object": object,
        "members": {1, 2} - {2},
        "inside": ["a", Speechless],
        "speechless": Speechless(),
        "fine": {"list": [1, 2.5, None, "x"], "flag": False},
    }


class Awkward(RoleTask):
    descriptor = RoleDescriptor("awkward")

    def __init__(self, log: logging.Logger) -> None:
        self.log = log

    @typing.override
    def start(self, args: cli.EntrypointArgs) -> None:
        self.log.info("awkward", extra=awkward_values())
        self.log.info("badly %d formatted", "message")
        self.log.info("after")


def awkward() -> RoleAppMain:
    module = RoleModuleDef()
    module.make_role(Awkward)
    return RoleAppMain(module)


def test_a_json_line_is_valid_json_whatever_a_record_holds(
    capsys: pytest.CaptureFixture[str],
) -> None:
    result = must_launch(awkward(), "-lf", "json", ":awkward")

    entries = [strict(line) for line in result.stderr.splitlines()]
    by_message = {str(entry["message"]): entry for entry in entries}
    entry = by_message["awkward"]
    # what JSON cannot express, anywhere in a value, is written as the repr of the value
    assert entry["nan"] == "nan" and entry["inf"] == "inf" and entry["minus"] == "-inf"
    assert entry["nested"] == "{'values': [1.5, nan], 'fine': True}"
    assert entry["bytes"] == "b'raw'"
    assert entry["keys"] == "{(1, 2): 'tuple key'}"
    assert entry["circular"] == "[1, [...]]"
    assert entry["object"] == "<class 'object'>"
    assert entry["members"] == "{1}"
    assert entry["inside"] == ["a", repr(Speechless)]
    assert entry["speechless"] == "<Speechless>"
    # and what it can express stays structured
    assert entry["fine"] == {"list": [1, 2.5, None, "x"], "flag": False}
    # a message that cannot be formatted is written as it was given, and the log goes on
    assert "'badly %d formatted' % ('message',)" in by_message
    assert "after" in by_message
    # nothing was left to the error reporting of `logging`
    assert capsys.readouterr().err == ""


def test_a_text_line_is_written_whatever_a_record_holds(
    capsys: pytest.CaptureFixture[str],
) -> None:
    result = must_launch(awkward(), ":awkward")

    lines = {line.split(": ", 1)[1] for line in result.stderr.splitlines()}
    (line,) = [line for line in lines if line.startswith("awkward ")]
    assert " nan=nan inf=inf minus=-inf " in line
    assert " speechless=<Speechless> " in line
    assert f' inside="[a, {Speechless!r}]" ' in line
    assert "'badly %d formatted' % ('message',)" in lines
    assert "after" in lines
    assert capsys.readouterr().err == ""


def test_an_application_that_binds_a_logger_of_its_own_gets_that_one() -> None:
    own = logging.Logger("own")
    collected = Collecting()
    own.addHandler(collected)
    module = RoleModuleDef()
    module.make_role(Chatty)
    module.make(logging.Logger).using().value(own)

    result = must_launch(RoleAppMain(module), "-ll", "trace", ":chatty")

    assert "worst" in [record.getMessage() for record in collected.records]
    # the launcher keeps logging with its own
    assert "worst" not in result.stderr
    assert "Task finished task=chatty" in result.stderr


# ---- the root logger ----


def test_the_root_logger_has_the_handler_of_the_launch_only_while_the_launch_runs() -> None:
    previous = Collecting()
    during: list[tuple[list[logging.Handler], int]] = []

    def look(_: cli.EntrypointArgs) -> None:
        root = logging.getLogger()
        during.append((list(root.handlers), root.level))

    module = ModuleDef()
    SYNC.task(module, Journal(), "look", work=look)
    with root_with(previous, logging.ERROR) as root:
        before = list(root.handlers)

        result = must_launch(RoleAppMain(module), "-ll", "debug", ":look")

        # afterwards the handlers and the level it had are back
        assert root.handlers == before and root.level == logging.ERROR
    ((handlers, level),) = during
    # one handler, in place of those the root logger had, at the level of the launch
    assert len(handlers) == 1 and handlers[0] not in before
    assert level == logging.DEBUG
    assert previous.records == []
    assert "Task finished task=look" in result.stderr


def test_the_root_logger_is_restored_after_a_failed_launch(flavour: Flavour) -> None:
    previous = Collecting()
    journal = Journal()
    module = ModuleDef()
    flavour.task(module, journal, "bad", work=lambda _: fail(ValueError("boom"))())
    flavour.task(module, journal, "needs-nothing-bound", DIKey.of(bool))
    flavour.service(module, journal, "stuck", on_stop=fail(ValueError("stuck")))
    app = RoleAppMain(module)

    with root_with(previous, logging.CRITICAL) as root:
        before = list(root.handlers)
        for args in ([":bad"], [":needs-nothing-bound"], [":stuck"], [":nope"], ["-ll", "x"]):
            assert launch(app, *args).error is not None, args
            assert root.handlers == before and root.level == logging.CRITICAL, args
    assert previous.records == []


def test_the_root_logger_is_restored_after_a_launch_that_changed_it() -> None:
    added = Collecting()

    def meddle(_: cli.EntrypointArgs) -> None:
        root = logging.getLogger()
        root.addHandler(added)
        root.setLevel(logging.NOTSET)

    module = ModuleDef()
    SYNC.task(module, Journal(), "meddle", work=meddle)
    root = logging.getLogger()
    before = (list(root.handlers), root.level)

    must_launch(RoleAppMain(module), ":meddle")

    assert (root.handlers, root.level) == before


def test_launches_that_overlap_restore_the_root_logger_when_the_last_one_ends() -> None:
    previous = Collecting()
    journal = Journal()

    async def scenario() -> None:
        root = logging.getLogger()
        before = list(root.handlers)
        first_up, second_up = asyncio.Event(), asyncio.Event()
        first, second = ModuleDef(), ModuleDef()
        SYNC.service(first, journal, "first", on_start=first_up.set)
        SYNC.service(second, journal, "second", on_start=second_up.set)
        first_log, second_log = io.StringIO(), io.StringIO()
        one = asyncio.ensure_future(
            RoleAppMain(first).run_async(["-ll", "debug", ":first"], stderr=first_log)
        )
        await asyncio.wait_for(first_up.wait(), PATIENCE)
        two = asyncio.ensure_future(
            RoleAppMain(second).run_async(["-ll", "error", ":second"], stderr=second_log)
        )
        await asyncio.wait_for(second_up.wait(), PATIENCE)

        # both have their handler there, each at its own level
        assert len(root.handlers) == 2 and not set(root.handlers) & set(before)
        assert root.level == logging.DEBUG
        logging.getLogger("elsewhere").error("for both")
        logging.getLogger("elsewhere").debug("for the first")

        # the one that started first ends first
        one.cancel()
        await asyncio.wait([one])
        assert len(root.handlers) == 1 and root.level == logging.ERROR
        two.cancel()
        await asyncio.wait([two])
        assert root.handlers == before and root.level == logging.WARNING

        assert "ERROR elsewhere: for both\n" in first_log.getvalue()
        assert "DEBUG elsewhere: for the first\n" in first_log.getvalue()
        assert [line.split(" ", 1)[1] for line in second_log.getvalue().splitlines()] == [
            "ERROR elsewhere: for both"
        ]

    with root_with(previous, logging.WARNING):
        asyncio.run(scenario())
    assert previous.records == []
    assert journal.events == ["start first()", "start second()", "stop first", "stop second"]


def test_nothing_is_named_for_the_levels_of_the_process() -> None:
    must_launch(chatty(), "-ll", "trace", ":chatty")

    # the name of the trace level is the business of the launch, not a change of `logging`
    assert logging.getLevelName(TRACE) == f"Level {TRACE}"


@pytest.mark.parametrize("stream", ["stdout", "stderr"])
def test_the_streams_default_to_the_standard_ones_as_they_are_at_the_call(
    stream: str, capsys: pytest.CaptureFixture[str]
) -> None:
    module = ModuleDef()
    module.include(BUNDLED_ROLES)
    app = RoleAppMain(module)

    app.run([":help"])

    captured = capsys.readouterr()
    if stream == "stdout":
        assert captured.out.startswith("role application launcher\n")
    else:
        assert "Task finished task=help" in captured.err
