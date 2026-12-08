"""
The log of a launch: the options ``-ll`` and ``-lf``, the two formats, and the handler on the
root logger that exists while a launch runs.

Python's loggers are one tree for the whole process, so this is the one global effect of a
launch: while it runs, the root logger has the handler of the launch in place of its own handlers,
and the level of the launch. When the launch ends, the handlers and the level that the root logger
had before are restored.

Launches that overlap in one process, in several threads or in one event loop, share the root
logger. Every one of them has its handler there, so the log of each is written to the standard
error of all that run at that moment, each at its own level; what the root logger had before the
first of them is restored when the last one ends.
"""

from __future__ import annotations

import enum
import json
import logging
import threading
import typing
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final, TextIO, assert_never

from izumi.distage.cli.quote import quote
from izumi.distage.roles.errors import RoleAppError

# The level below DEBUG that `-ll trace` selects; `logging` has no name for it.
TRACE: Final = 5

_LEVELS: Final = (
    ("trace", TRACE),
    ("debug", logging.DEBUG),
    ("info", logging.INFO),
    ("warn", logging.WARNING),
    ("error", logging.ERROR),
    ("critical", logging.CRITICAL),
)
# Further spellings that `-ll` accepts.
_LEVEL_ALIASES: Final = (("warning", logging.WARNING),)
DEFAULT_LEVEL: Final = logging.INFO
# The names of the levels that `logging` does not name.
_LEVEL_NAMES: Final = ((TRACE, "TRACE"),)


class LogFormat(enum.Enum):
    """The format of the log of a launch."""

    TEXT = "text"
    JSON = "json"


def parse_level(text: str) -> int:
    """
    Return the level that a value of ``-ll`` names, whatever its case. Raises `RoleAppError` for
    an unknown one.
    """
    wanted = text.lower()
    for name, level in (*_LEVELS, *_LEVEL_ALIASES):
        if name == wanted:
            return level
    names = ", ".join(name for name, _ in _LEVELS)
    raise RoleAppError(f"unknown log level {quote(text)} (levels: {names})")


def parse_format(text: str) -> LogFormat:
    """
    Return the format that a value of ``-lf`` names, whatever its case. Raises `RoleAppError`
    for an unknown one.
    """
    wanted = text.lower()
    for candidate in LogFormat:
        if candidate.value == wanted:
            return candidate
    names = ", ".join(candidate.value for candidate in LogFormat)
    raise RoleAppError(f"unknown log format {quote(text)} (formats: {names})")


# The attributes that every log record has; what a record has besides are its extra fields.
_RECORD_ATTRIBUTES: Final = frozenset(
    {*vars(logging.LogRecord("", logging.NOTSET, "", 0, "", None, None)), "message", "asctime"}
)
_FIELD_TIME: Final = "time"
_FIELD_LEVEL: Final = "level"
_FIELD_LOGGER: Final = "logger"
_FIELD_MESSAGE: Final = "message"
_FIELD_EXCEPTION: Final = "exception"


def _time(record: logging.LogRecord) -> str:
    return datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds")


def _level(record: logging.LogRecord) -> str:
    return dict(_LEVEL_NAMES).get(record.levelno, record.levelname)


def _safe_repr(value: object) -> str:
    """The `repr` of a value, or its type where it has none. This cannot fail."""
    try:
        return repr(value)
    except Exception:
        return f"<{type(value).__name__}>"


def _safe_str(value: object) -> str:
    """The `str` of a value, or what `_safe_repr` gives where it has none. This cannot fail."""
    try:
        return str(value)
    except Exception:
        return _safe_repr(value)


def _message(record: logging.LogRecord) -> str:
    """The message of a record; as it was given, with its arguments, if they do not fit."""
    try:
        return record.getMessage()
    except Exception:
        return f"{_safe_repr(record.msg)} % {_safe_repr(record.args)}"


def _extra(record: logging.LogRecord) -> dict[str, object]:
    """The extra fields of a record: what the caller gave with ``extra=``."""
    return {
        _safe_str(name): value
        for name, value in vars(record).items()
        if name not in _RECORD_ATTRIBUTES
    }


def _text_value(value: object) -> str:
    """Render the value of an extra field for the text format: quoted unless it is one word."""
    if isinstance(value, list | tuple):
        items = typing.cast(Sequence[object], value)
        text = "[" + ", ".join(_safe_str(item) for item in items) + "]"
    else:
        text = _safe_str(value)
    plain = text != "" and not any(ch.isspace() or ch in '"=' for ch in text)
    return text if plain else quote(text)


def _json_value(value: object) -> str:
    """
    The JSON text of a value. An object inside it that JSON has no form for is written as its
    `repr`; a value that the encoder refuses all the same, as it does a float that is not finite,
    a key that is no text and a structure that contains itself, is written as the `repr` of the
    whole value. This cannot fail.
    """
    try:
        return json.dumps(value, allow_nan=False, default=_safe_repr)
    except Exception:
        return json.dumps(_safe_repr(value))


class _Formatter(logging.Formatter):
    def _trace(self, record: logging.LogRecord) -> str | None:
        """The traceback and the stack that a record carries, as text."""
        parts: list[str] = []
        if record.exc_info is not None and record.exc_info[0] is not None:
            parts.append(self.formatException(record.exc_info))
        if record.stack_info is not None:
            parts.append(self.formatStack(record.stack_info))
        return "\n".join(parts) if parts else None


class TextFormatter(_Formatter):
    """
    One line per record: the time, the level, the logger, a colon, the message, and the extra
    fields as ``name=value``. A traceback follows on lines of its own. A message whose arguments
    do not fit it and a value that cannot be rendered are written as they can be: formatting a
    record does not fail.
    """

    def format(self, record: logging.LogRecord) -> str:
        """Render the record."""
        line = f"{_time(record)} {_level(record)} {_safe_str(record.name)}: {_message(record)}"
        for name, value in _extra(record).items():
            line += f" {name}={_text_value(value)}"
        trace = self._trace(record)
        return line if trace is None else f"{line}\n{trace}"


class JsonFormatter(_Formatter):
    """
    One JSON object per line: ``time``, ``level``, ``logger`` and ``message``, then the extra
    fields of the record, and ``exception`` with the traceback if the record carries one. An
    extra field with one of these names is left out.

    A line is always valid JSON, in ASCII: what JSON cannot express is written as the `repr` of
    the value, see `_json_value`, and formatting a record does not fail.
    """

    def format(self, record: logging.LogRecord) -> str:
        """Render the record."""
        entry: dict[str, str] = {
            _FIELD_TIME: json.dumps(_time(record)),
            _FIELD_LEVEL: json.dumps(_level(record)),
            _FIELD_LOGGER: json.dumps(_safe_str(record.name)),
            _FIELD_MESSAGE: json.dumps(_message(record)),
        }
        for name, value in _extra(record).items():
            entry.setdefault(name, _json_value(value))
        trace = self._trace(record)
        if trace is not None:
            entry[_FIELD_EXCEPTION] = json.dumps(trace)
        return "{" + ", ".join(f"{json.dumps(name)}: {text}" for name, text in entry.items()) + "}"


def _formatter(format: LogFormat) -> logging.Formatter:
    match format:
        case LogFormat.TEXT:
            return TextFormatter()
        case LogFormat.JSON:
            return JsonFormatter()
        case _:
            assert_never(format)


@dataclass(frozen=True, slots=True)
class _Displaced:
    """What the root logger had before the launches that run now."""

    handlers: tuple[logging.Handler, ...]
    level: int


class LaunchHandler(logging.StreamHandler[TextIO]):
    """The handler of one launch on the root logger: it writes to the stream of the launch."""

    def __init__(self, stream: TextIO, level: int, format: LogFormat) -> None:
        super().__init__(stream)
        self.setLevel(level)
        self.setFormatter(_formatter(format))
        # Set for one of the handlers on the root logger: what to restore when the last one goes.
        self.displaced: _Displaced | None = None


# Serialises the changes of the root logger by launches of several threads. The root logger is
# one for the process, so its guard is too.
_ROOT_GUARD: Final = threading.Lock()


def _launch_handlers(root: logging.Logger) -> list[LaunchHandler]:
    return [handler for handler in root.handlers if isinstance(handler, LaunchHandler)]


def _install(handler: LaunchHandler) -> None:
    with _ROOT_GUARD:
        root = logging.getLogger()
        running = _launch_handlers(root)
        if running:
            root.addHandler(handler)
        else:
            handler.displaced = _Displaced(tuple(root.handlers), root.level)
            root.handlers = [handler]
        root.setLevel(min(each.level for each in (*running, handler)))


def _uninstall(handler: LaunchHandler) -> None:
    with _ROOT_GUARD:
        root = logging.getLogger()
        root.removeHandler(handler)
        displaced, handler.displaced = handler.displaced, None
        running = _launch_handlers(root)
        if running:
            if displaced is not None:
                running[0].displaced = displaced
            root.setLevel(min(each.level for each in running))
        elif displaced is not None:
            root.handlers = list(displaced.handlers)
            root.setLevel(displaced.level)
    handler.close()


@contextmanager
def launch_logging(stream: TextIO, level: int, format: LogFormat) -> Iterator[None]:
    """
    Give the root logger, for the duration of the block, one handler that writes records of the
    level and above to the stream in the format, in place of the handlers it has; restore its
    handlers and its level afterwards, however the block ends.
    """
    handler = LaunchHandler(stream, level, format)
    _install(handler)
    try:
        yield
    finally:
        _uninstall(handler)
