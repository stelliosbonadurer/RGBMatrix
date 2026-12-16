"""Source rules for the services: no shell, and no internet socket in the network helper.

The check is static. It parses each file and reports ``path:line`` for every match, so
a failure points at the code to change. It resolves ``import ... as`` aliases. It can't
see a value known only at run time: a name built with ``getattr(os, name)``, a
``shell`` or ``family`` passed through ``**kwargs`` or a variable, or a family given
as a bare integer such as ``socket.socket(2)``. ``from os import *`` is not checked.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Iterable
import unittest

ROOT = Path(__file__).resolve().parents[1]
SHELL_FREE_DIRS = ("matrix_controller", "matrix_network", "tools")
UNIX_ONLY_DIRS = ("matrix_network",)

# Calls that run their argument through /bin/sh without a ``shell=`` keyword.
SHELL_CALLS = frozenset({
    "os.system",
    "os.popen",
    "subprocess.getoutput",
    "subprocess.getstatusoutput",
    "asyncio.create_subprocess_shell",
    "asyncio.subprocess.create_subprocess_shell",
})
INTERNET_NAMES = frozenset({"AF_INET", "AF_INET6", "create_connection", "create_server"})
INTERNET_SUFFIXES = ("TCPServer", "HTTPServer")


def _python_files(dirs: Iterable[str], root: Path = ROOT) -> list[Path]:
    return sorted(
        path
        for name in dirs
        for path in (root / name).rglob("*.py")
        if "__pycache__" not in path.parts
    )


def _dotted(node: ast.AST) -> str | None:
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return ".".join(reversed(parts))
    return None


def _aliases(tree: ast.AST) -> dict[str, str]:
    """Local name -> the module or object it stands for, from absolute imports."""
    aliases = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    aliases[alias.asname] = alias.name
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            for alias in node.names:
                aliases[alias.asname or alias.name] = f"{node.module}.{alias.name}"
    return aliases


def _resolved(node: ast.AST, aliases: dict[str, str]) -> str | None:
    dotted = _dotted(node)
    if dotted is None:
        return None
    head, dot, rest = dotted.partition(".")
    return aliases.get(head, head) + dot + rest


def _parse(path: Path, root: Path, found: list[str]) -> ast.AST | None:
    """The file's tree, or None after recording why it can't be read."""
    try:
        return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (SyntaxError, UnicodeDecodeError) as error:
        line = getattr(error, "lineno", None) or 0
        found.append(f"{path.relative_to(root).as_posix()}:{line} unparseable ({type(error).__name__})")
        return None


def _where(path: Path, node: ast.AST, root: Path) -> str:
    return f"{path.relative_to(root).as_posix()}:{node.lineno}"


def _by_line(found: list[str]) -> list[str]:
    def key(entry: str) -> tuple[str, int]:
        path, rest = entry.split(":", 1)
        return path, int(rest.split(" ", 1)[0])

    return sorted(found, key=key)


def shell_violations(paths: Iterable[Path], root: Path = ROOT) -> list[str]:
    found: list[str] = []
    for path in paths:
        tree = _parse(path, root, found)
        if tree is None:
            continue
        aliases = _aliases(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                for keyword in node.keywords:
                    value = keyword.value
                    if keyword.arg == "shell" and not (
                        isinstance(value, ast.Constant) and value.value is False
                    ):
                        found.append(f"{_where(path, node, root)} shell={ast.unparse(value)}")
            if isinstance(node, ast.Attribute) and _resolved(node, aliases) in SHELL_CALLS:
                written, meant = _dotted(node), _resolved(node, aliases)
                shown = written if written == meant else f"{written} ({meant})"
                found.append(f"{_where(path, node, root)} {shown}")
            if isinstance(node, ast.ImportFrom) and node.module:
                for alias in node.names:
                    if f"{node.module}.{alias.name}" in SHELL_CALLS:
                        found.append(f"{_where(path, node, root)} from {node.module} import {alias.name}")
    return _by_line(found)


def _internet_name(name: str) -> bool:
    return name in INTERNET_NAMES or name.endswith(INTERNET_SUFFIXES)


def internet_socket_violations(paths: Iterable[Path], root: Path = ROOT) -> list[str]:
    found: list[str] = []
    for path in paths:
        tree = _parse(path, root, found)
        if tree is None:
            continue
        aliases = _aliases(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and _internet_name(node.id):
                found.append(f"{_where(path, node, root)} {node.id}")
            elif isinstance(node, ast.Attribute) and _internet_name(node.attr):
                found.append(f"{_where(path, node, root)} {_dotted(node) or node.attr}")
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                for alias in node.names:
                    if _internet_name(alias.name.rsplit(".", 1)[-1]):
                        found.append(f"{_where(path, node, root)} import {alias.name}")
            elif (
                isinstance(node, ast.Call)
                and _resolved(node.func, aliases) == "socket.socket"
                and all(isinstance(arg, ast.Starred) for arg in node.args)
                and not any(keyword.arg == "family" for keyword in node.keywords)
            ):
                found.append(
                    f"{_where(path, node, root)} {_dotted(node.func)}(...) has no visible "
                    "family, and the default is AF_INET"
                )
    return _by_line(found)


class SourceRuleTests(unittest.TestCase):
    def test_services_and_tools_never_run_a_shell(self) -> None:
        self.assertEqual(
            shell_violations(_python_files(SHELL_FREE_DIRS)),
            [],
            "matrix_controller, matrix_network, and tools must not run a shell: the "
            "services handle input from the phone, and the network helper runs as root. "
            "Pass a fixed argument list to subprocess.run with shell=False (see "
            "matrix_network/nmcli.py).",
        )

    def test_network_helper_listens_and_connects_only_on_unix_sockets(self) -> None:
        self.assertEqual(
            internet_socket_violations(_python_files(UNIX_ONLY_DIRS)),
            [],
            "matrix_network runs as root and must not be reachable over the network. "
            "Use AF_UNIX sockets and socketserver.ThreadingUnixStreamServer (see "
            "matrix_network/service.py); the phone reaches it only through the "
            "unprivileged web service.",
        )


if __name__ == "__main__":
    unittest.main()
