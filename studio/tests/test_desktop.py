"""The desktop app's server, canvas, and stand-ins, on this computer's loopback."""

from __future__ import annotations

import base64
import http.client
import json
import os
import socket
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from studio.desktop.checkouts import Checkouts
from studio.engine.canvas import PictureCanvas

ROOT = Path(__file__).resolve().parents[2]

# Runs the FFT with every Unix-only module and name that the code mentions taken away.
WITHOUT_UNIX = """
import json, os, signal, socket, sys, tempfile
class Refuse:
    def find_spec(self, name, path=None, target=None):
        if name in {"fcntl", "grp", "pwd", "termios", "resource"}: raise ModuleNotFoundError(name)
for name in ("fcntl", "grp", "pwd", "termios", "resource"): sys.modules.pop(name, None)
sys.meta_path.insert(0, Refuse())
for owner, names in (
    (os, "killpg getpgid fchmod fchown chown geteuid getuid setsid O_NOFOLLOW O_NONBLOCK O_DIRECTORY"),
    (signal, "SIGKILL SIGHUP"), (socket, "AF_UNIX"),
):
    for name in names.split():
        if hasattr(owner, name): delattr(owner, name)
import studio.desktop.__main__
from studio.engine.host import create
import numpy as np
with tempfile.TemporaryDirectory() as state:
    host = create(state, 44100, 96, 48)
    body = json.dumps({"visualization_id": "fft", "parameters": {}}).encode()
    assert json.loads(host.http("POST", "/api/v1/run", body, True))["status"] == 200
    noise = np.random.default_rng(1).uniform(-.5, .5, (20, 1024)).astype("f4")
    drawn = 0
    for block in noise:
        host.feed(block); drawn += bool(host.tick())
    width, height, rgba = host.picture()
    assert (width, height, len(rgba)) == (96, 48, 96 * 48 * 4), (width, height, len(rgba))
    assert drawn == 20, drawn
    assert any(rgba[1::4]) or any(rgba[2::4]), "black"
print("ran")
"""


class CanvasTests(unittest.TestCase):
    def test_pixels_images_and_edges(self) -> None:
        canvas = PictureCanvas(20, 10)
        canvas.SetPixel(19, 9, 1, 2, 3)
        canvas.SetPixel(20, 0, 9, 9, 9)  # outside: ignored, as on the panel
        canvas.SetPixel(-1, 0, 9, 9, 9)
        picture = canvas.rgba
        self.assertEqual(picture[9, 19].tolist(), [1, 2, 3, 255])
        self.assertEqual(int(picture[..., :3].sum()), 6)
        canvas.SetImage(Image.new("RGB", (8, 8), (10, 20, 30)), 16, -4)  # hangs over two edges
        picture = canvas.rgba
        self.assertEqual(picture[0, 16].tolist(), [10, 20, 30, 255])
        self.assertEqual(picture[4, 16].tolist(), [0, 0, 0, 255])


class StandInTests(unittest.TestCase):
    def test_the_fft_runs_without_unix_modules(self) -> None:
        done = subprocess.run(
            [sys.executable, "-c", WITHOUT_UNIX], cwd=ROOT, capture_output=True, text=True, timeout=60
        )
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        self.assertIn("ran", done.stdout)


class CheckoutTests(unittest.TestCase):
    def test_only_listed_versions_are_opened(self) -> None:
        with tempfile.TemporaryDirectory() as cache:
            checkouts = Checkouts(ROOT, Path(cache))
            self.assertEqual(checkouts.list()[0]["id"], "here")
            self.assertEqual(checkouts.folder("here"), ROOT)
            for version in ("worktree:/", "../..", "0" * 40, "--help"):
                with self.subTest(version=version), self.assertRaises(ValueError):
                    checkouts.folder(version)

    def test_a_folder_without_git_offers_itself(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual([each["id"] for each in Checkouts(Path(folder), Path(folder)).list()], ["here"])


class AppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.app = subprocess.Popen(
            [sys.executable, "-m", "studio.desktop", "--no-window", "--port", "0", "--state-dir", folder.name],
            cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
            env={**os.environ, "PYTHONUNBUFFERED": "1"},
        )
        cls.addClassCleanup(cls.stop_app)
        cls.port = int(cls.app.stdout.readline().split("127.0.0.1:")[1].split("/")[0])

    @classmethod
    def stop_app(cls) -> None:
        cls.app.terminate()
        cls.app.communicate(timeout=15)
        assert cls.app.returncode == 0, cls.app.returncode

    def request(self, method: str, path: str, body: bytes | None = None, **headers: str) -> tuple[int, bytes, dict]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        self.addCleanup(connection.close)
        connection.request(method, path, body, {name.replace("_", "-"): value for name, value in headers.items()})
        reply = connection.getresponse()
        return reply.status, reply.read(), dict(reply.getheaders())

    def connect(self, path: str, origin: str | None) -> tuple[socket.socket, bytes]:
        line = socket.create_connection(("127.0.0.1", self.port), timeout=10)
        self.addCleanup(line.close)
        extra = f"Origin: {origin}\r\n" if origin else ""
        line.sendall((
            f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
            f"{extra}Sec-WebSocket-Version: 13\r\nSec-WebSocket-Key: {base64.b64encode(bytes(16)).decode()}\r\n\r\n"
        ).encode())
        head = b""
        while b"\r\n\r\n" not in head:
            head += line.recv(1)
        return line, head

    @staticmethod
    def message(line: socket.socket) -> tuple[int, bytes]:
        def exactly(count: int) -> bytes:
            data = b""
            while len(data) < count:
                part = line.recv(count - len(data))
                if not part:
                    raise ConnectionError
                data += part
            return data

        first, size = exactly(2)
        if size == 126:
            size = struct.unpack(">H", exactly(2))[0]
        elif size == 127:
            size = struct.unpack(">Q", exactly(8))[0]
        return first & 15, exactly(size)

    def test_pages_and_the_phone_inside_them(self) -> None:
        status, page, headers = self.request("GET", "/studio/")
        self.assertEqual((status, headers["Content-Type"].split(";")[0]), (200, "text/html"))
        for name in ("studio.js", "backend.js", "lab.js", "screen.js", "synth.js", "capture.worklet.js"):
            self.assertEqual(self.request("GET", f"/studio/{name}")[0], 200, name)
        self.assertIn("frame-ancestors 'self'", self.request("GET", "/programs/fft")[2]["Content-Security-Policy"])
        self.assertEqual(self.request("GET", "/studio/../desktop/server.py")[0], 404)

    def test_other_sites_are_refused(self) -> None:
        for path in ("/studio/screen", "/studio/lab"):
            for origin in ("http://example.com", None):
                with self.subTest(path=path, origin=origin):
                    self.assertIn(b" 403 ", self.connect(path, origin)[1].split(b"\r\n")[0])
        size = json.dumps({"columns": 32, "rows": 32}).encode()
        self.assertEqual(self.request("POST", "/studio/size", size, Origin="http://example.com")[0], 403)
        self.assertNotEqual(self.request("GET", "/studio/", Host="example.com")[0], 200)

    def test_sizes_and_pictures(self) -> None:
        origin = f"http://127.0.0.1:{self.port}"
        for columns, rows in ((15, 64), (64, 513), ("wide", 64), (None, 64)):
            body = json.dumps({"columns": columns, "rows": rows}).encode()
            with self.subTest(columns=columns, rows=rows):
                self.assertEqual(self.request("POST", "/studio/size", body, Origin=origin)[0], 400)
        line, head = self.connect("/studio/screen", origin)
        self.assertIn(b" 101 ", head)
        run = json.dumps({"visualization_id": "fft", "parameters": {}}).encode()
        size = json.dumps({"columns": 48, "rows": 24}).encode()
        self.assertEqual(self.request("POST", "/studio/size", size, Origin=origin)[0], 200)
        reply = self.request("POST", "/api/v1/run", run, Origin=origin, Content_Type="application/json")
        self.assertEqual(reply[0], 200, reply[1])
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            kind, data = self.message(line)
            if kind == 2 and len(data) >= 48 * 24 * 4:
                self.assertLess(len(data), 48 * 24 * 4 + 64)
                return
        self.fail("no picture came")


if __name__ == "__main__":
    unittest.main()
