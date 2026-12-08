"""The source position of a definition."""

from __future__ import annotations

import inspect
from dataclasses import dataclass
from types import FrameType

_PACKAGE = "izumi.distage"
# How many trailing elements of a path a rendered position keeps: "dir/file.py:12".
_RENDERED_PATH_ELEMENTS = 2


def _in_package(frame: FrameType) -> bool:
    name = frame.f_globals.get("__name__")
    return isinstance(name, str) and (name == _PACKAGE or name.startswith(_PACKAGE + "."))


def _is_frozen(frame: FrameType) -> bool:
    return frame.f_code.co_filename.startswith("<frozen ")


@dataclass(frozen=True, slots=True)
class Origin:
    """The file and the line where something was defined."""

    file: str
    line: int

    def __str__(self) -> str:
        """Render the position with the last two elements of the path, as ``dir/file.py:12``."""
        elements = self.file.replace("\\", "/").split("/")
        return f"{'/'.join(elements[-_RENDERED_PATH_ELEMENTS:])}:{self.line}"

    @staticmethod
    def of_caller() -> Origin:
        """
        Return the position of the nearest caller outside the package ``izumi.distage``.

        The stack is walked from the caller of this function outwards. Frames of modules named
        ``izumi.distage`` or below it are passed over, so that a definition which the package makes
        on behalf of a user points at the user's line; frames of ``<frozen ...>`` files are passed
        over as well. If every frame belongs to the package, the outermost frame of the package is
        returned.
        """
        here = inspect.currentframe()
        assert here is not None, "the interpreter has no stack frames"
        frame = here.f_back
        assert frame is not None, "Origin.of_caller has no caller"
        outermost_of_package: FrameType | None = None
        while frame is not None:
            if not _is_frozen(frame):
                if not _in_package(frame):
                    return Origin(frame.f_code.co_filename, frame.f_lineno)
                outermost_of_package = frame
            frame = frame.f_back
        assert outermost_of_package is not None, "the stack has only frames of frozen modules"
        return Origin(outermost_of_package.f_code.co_filename, outermost_of_package.f_lineno)
