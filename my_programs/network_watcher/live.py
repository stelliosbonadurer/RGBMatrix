"""Phone access to a managed run (D-007): the snapshot, Test alert,
and marking a device as an iPhone when it can't be recognized (D-008).

The listener thread calls :meth:`LiveControl.apply` directly; everything it
reads goes through ``view`` (which takes the watcher's lock), so no frame
boundary bridge is needed. ``stats`` is refused, so the frame-rate sampler stops
asking this run.
"""

from __future__ import annotations

import threading
from typing import Any, Callable

from matrix_controller.runtime_transport import RuntimeControlError

PROTOCOL_VERSION = 1
VISUALIZATION_ID = "network_watcher"
ACTIONS = ("test_alert", "mark_iphone")
LISTENER_RETRY_SECONDS = 0.25


class LiveControl:
    def __init__(self, view: Callable[[], dict], test_alert: Callable[[], None],
                 mark_iphone: Callable[[str, bool], bool], *, run_id: str) -> None:
        self._view = view
        self._test_alert = test_alert
        self._mark_iphone = mark_iphone
        self.run_id = str(run_id)
        self.revision = 0

    def snapshot(self) -> dict[str, Any]:
        return {
            "protocol_version": PROTOCOL_VERSION,
            "run_id": self.run_id,
            "visualization_id": VISUALIZATION_ID,
            "revision": self.revision,
            "connected": True,
            "state": self._view(),
        }

    def apply(self, operation: str, payload: Any) -> dict[str, Any]:
        if operation == "snapshot":
            return self.snapshot()
        if operation != "command":
            raise RuntimeControlError("invalid_operation", "runtime operation is unsupported")
        command = payload.get("command") if isinstance(payload, dict) else None
        if not isinstance(command, dict) or command.get("operation") != "action":
            raise RuntimeControlError("invalid_command", "runtime command must be an action")
        action = command.get("action")
        if action not in ACTIONS:
            raise RuntimeControlError(
                "invalid_path",
                "action is not supported",
                path=action if isinstance(action, str) else None,
            )
        if action == "test_alert":
            self._test_alert()
        else:
            args = command.get("args")
            mac, iphone = (args.get("mac"), args.get("iphone")) if isinstance(args, dict) else (None, None)
            if not isinstance(mac, str) or type(iphone) is not bool:
                raise RuntimeControlError("invalid_value", "mac must be text and iphone a boolean", path=action)
            if not self._mark_iphone(mac, iphone):
                raise RuntimeControlError("invalid_value", "that device is not known", path="mac")
        self.revision += 1
        return self.snapshot()


def start_listener(
    serve: Callable[..., None],
    handler: Callable[[str, Any], Any],
    stop_event: threading.Event,
    log: Callable[[str], None] = print,
) -> threading.Thread:
    """Serve the control connection on a daemon thread, reconnecting until stopped."""

    def run() -> None:
        while not stop_event.is_set():
            try:
                serve(handler, stop_event=stop_event)
            except Exception as exc:  # the phone channel must not stop the panel
                if not stop_event.is_set():
                    log(f"Runtime control disconnected: {exc}")
            stop_event.wait(LISTENER_RETRY_SECONDS)

    thread = threading.Thread(target=run, name="nw-runtime-control", daemon=True)
    thread.start()
    return thread
