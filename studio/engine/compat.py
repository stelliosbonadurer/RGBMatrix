"""Stand-ins for the Unix modules and calls the controller names, so that it imports on
Windows and in a browser.

``install`` does nothing on macOS and Linux. The process calls are only names there: the
Studio gives the supervisor its own way to stop a program.
"""

from __future__ import annotations

import importlib
import os
import signal
import sys
from types import ModuleType
from typing import Any


UNIX_MODULES = ("fcntl", "grp", "pwd")


def _missing(*_args: Any, **_kwargs: Any) -> Any:
    raise OSError("not available on this system")


class _Missing(ModuleType):
    """A Unix-only module: imports, and refuses only when something in it is called."""

    def __getattr__(self, name: str) -> Any:
        if name.startswith("__"):
            raise AttributeError(name)
        return _missing


def install() -> None:
    for name in UNIX_MODULES:
        try:
            importlib.import_module(name)
        except ImportError:
            sys.modules[name] = _Missing(name)
    for name in ("killpg", "getpgid"):
        if not hasattr(os, name):
            setattr(os, name, _missing)
    if not hasattr(os, "fchmod"):
        os.fchmod = lambda _descriptor, _mode: None  # type: ignore[attr-defined]
    for name in ("O_NOFOLLOW", "O_NONBLOCK", "O_DIRECTORY"):
        if not hasattr(os, name):
            setattr(os, name, 0)
    if not hasattr(signal, "SIGKILL"):
        signal.SIGKILL = signal.SIGTERM  # type: ignore[attr-defined]
