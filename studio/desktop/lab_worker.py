"""One Lab pipeline in its own process, so each can run another version of the code.

    python lab_worker.py <checkout>

stdin: JSON lines from the page, plus ``{"type": "clip", "path": ...}`` from the server.
stdout: messages, each a 4-byte length, a JSON header, and ``header["bytes"]`` of payload.
The panel code's own prints go to stderr.
"""

from __future__ import annotations

import json
import os
import queue
import sys
import threading
from pathlib import Path

STUDIO_ROOT = Path(__file__).resolve().parents[2]


def main() -> int:
    checkout = Path(sys.argv[1]).resolve()
    output = os.fdopen(os.dup(sys.stdout.fileno()), "wb")
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    sys.stdout = sys.stderr
    if os.name == "nt":
        import msvcrt

        msvcrt.setmode(output.fileno(), os.O_BINARY)

    # The Studio's own code comes from here, everything else from the checkout.
    sys.path[:] = [entry for entry in sys.path if Path(entry or ".").resolve() != Path(__file__).resolve().parent]
    sys.path.insert(0, str(STUDIO_ROOT))
    from studio.engine import compat

    compat.install()
    from studio.engine import pipeline

    sys.path.remove(str(STUDIO_ROOT))
    sys.path[:0] = [str(checkout / "my_programs" / "fft_program"), str(checkout)]

    def emit(header: dict, payload: bytes) -> None:
        encoded = json.dumps({**header, "bytes": len(payload)}).encode()
        output.write(len(encoded).to_bytes(4, "little") + encoded + payload)
        output.flush()

    host = pipeline.PipelineHost(emit)
    requests: queue.Queue = queue.Queue()

    def read() -> None:
        for line in sys.stdin.buffer:
            requests.put(json.loads(line))
        requests.put(None)

    threading.Thread(target=read, daemon=True).start()
    busy = False
    while True:
        try:
            request = requests.get(block=not busy)
        except queue.Empty:
            busy = host.work()
            continue
        if request is None:
            return 0
        if request.get("type") == "clip":
            with open(request["path"], "rb") as file:
                host.set_clip(file.read())
        else:
            host.handle(request)
            busy = host.work(0.0)


if __name__ == "__main__":
    raise SystemExit(main())
