"""Client helper that talks to unifan-daemon or falls back to direct BackendManager."""

from __future__ import annotations

import json
import socket
from pathlib import Path
from typing import Any, Dict, Optional

from .backends import BackendManager
from .config import UniFanConfig
from .curve import CurveController, FanCurve
from .daemon import DEFAULT_SOCKET_PATH, UniFanDaemon


class UniFanClient:
    """Unified client for GUI and CLI; uses daemon IPC if available, else local mode."""

    def __init__(self, socket_path: Path = DEFAULT_SOCKET_PATH) -> None:
        self.socket_path = Path(socket_path)
        self._local_daemon: Optional[UniFanDaemon] = None

    def is_daemon_running(self) -> bool:
        if not hasattr(socket, "AF_UNIX") or not self.socket_path.exists():
            return False
        try:
            resp = self._send_ipc({"cmd": "ping"}, timeout=1.0)
            return bool(resp.get("ok"))
        except OSError:
            return False

    def _send_ipc(self, payload: Dict[str, Any], timeout: float = 3.0) -> Dict[str, Any]:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(timeout)
            sock.connect(str(self.socket_path))
            sock.sendall((json.dumps(payload) + "\n").encode("utf-8"))
            chunks: list[bytes] = []
            while True:
                data = sock.recv(65536)
                if not data:
                    break
                chunks.append(data)
                if b"\n" in data:
                    break
            return json.loads(b"".join(chunks).decode("utf-8"))

    def _get_local(self) -> UniFanDaemon:
        if self._local_daemon is None:
            self._local_daemon = UniFanDaemon(
                socket_path=self.socket_path,
                config_path=None,
                manager=BackendManager(),
            )
        return self._local_daemon

    def request(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        if self.is_daemon_running():
            try:
                return self._send_ipc(payload)
            except OSError:
                pass
        return self._get_local().handle_request(payload)

    def tick_local_curve(self) -> None:
        """When running without daemon, advance local curve controller."""
        if not self.is_daemon_running():
            self._get_local()._apply_curve_step()
