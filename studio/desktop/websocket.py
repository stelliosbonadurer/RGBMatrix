"""The server side of a WebSocket (RFC 6455) on an ``http.server`` request."""

from __future__ import annotations

import base64
import hashlib
import struct
import threading
from typing import Any

import numpy as np

_GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
MAX_MESSAGE = 1 << 20
_TEXT, _BINARY, _CLOSE, _PING, _PONG = 1, 2, 8, 9, 10


class WebSocket:
    """One accepted connection. One thread reads; any thread may send."""

    def __init__(self, handler: Any) -> None:
        key = handler.headers.get("Sec-WebSocket-Key", "").encode()
        accept = base64.b64encode(hashlib.sha1(key + _GUID).digest()).decode()
        handler.wfile.write(
            b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
            b"Connection: Upgrade\r\nSec-WebSocket-Accept: " + accept.encode() + b"\r\n\r\n"
        )
        handler.close_connection = True
        self._read_file = handler.rfile
        self._socket = handler.connection
        self._send_lock = threading.Lock()
        self._closed = False

    def _exactly(self, count: int) -> bytes:
        data = self._read_file.read(count)
        if len(data) != count:
            raise ConnectionError("the page closed the connection")
        return data

    def receive(self) -> str | bytes | None:
        """The next message; None once the page has closed."""

        parts: list[bytes] = []
        kind = 0
        while True:
            try:
                first, second = self._exactly(2)
                length = second & 127
                if length == 126:
                    length = struct.unpack(">H", self._exactly(2))[0]
                elif length == 127:
                    length = struct.unpack(">Q", self._exactly(8))[0]
                if length + sum(map(len, parts)) > MAX_MESSAGE or not second & 128:
                    return None
                mask = np.frombuffer(self._exactly(4), dtype=np.uint8)
                data = np.frombuffer(self._exactly(length), dtype=np.uint8)
            except (OSError, ConnectionError, ValueError):
                return None
            payload = (data ^ np.resize(mask, length)).tobytes()
            opcode = first & 15
            if opcode == _CLOSE:
                self.close()
                return None
            if opcode == _PING:
                self._send(_PONG, payload)
                continue
            if opcode == _PONG:
                continue
            kind = opcode or kind
            parts.append(payload)
            if first & 128:
                whole = b"".join(parts)
                return whole.decode() if kind == _TEXT else whole

    def send_text(self, text: str) -> None:
        self._send(_TEXT, text.encode())

    def send_bytes(self, data: bytes) -> None:
        self._send(_BINARY, data)

    def _send(self, opcode: int, data: bytes) -> None:
        size = len(data)
        if size < 126:
            head = struct.pack(">BB", 128 | opcode, size)
        elif size < 1 << 16:
            head = struct.pack(">BBH", 128 | opcode, 126, size)
        else:
            head = struct.pack(">BBQ", 128 | opcode, 127, size)
        with self._send_lock:
            if self._closed:
                raise ConnectionError("the connection is closed")
            self._closed = opcode == _CLOSE  # nothing may follow it
            self._socket.sendall(head + data)

    def close(self) -> None:
        try:
            self._send(_CLOSE, b"")
        except OSError:
            pass
