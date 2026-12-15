"""Background privileged daemon with Unix socket IPC and safe auto-restore."""

from __future__ import annotations

import json
import logging
import os
import signal
import socket
import threading
import time
from pathlib import Path
from typing import Any, Dict, Optional

from .backends import BackendManager, NbfcBackend
from .config import UniFanConfig
from .curve import CurveController, FanCurve
from .telemetry import collect_telemetry

logger = logging.getLogger("unifan.daemon")

DEFAULT_SOCKET_PATH = Path("/run/unifan/unifan.sock")


class UniFanDaemon:
    """Manages fan speeds in the background and exposes a JSON-over-socket IPC API."""

    def __init__(
        self,
        socket_path: Path = DEFAULT_SOCKET_PATH,
        config_path: Optional[Path] = None,
        manager: Optional[BackendManager] = None,
    ) -> None:
        self.socket_path = Path(socket_path)
        self.config_path = config_path
        self.config = UniFanConfig.load(config_path)
        self.manager = manager or BackendManager()
        self.curve_ctrl = CurveController(self.config.get_curve())
        self._lock = threading.RLock()
        self._running = False
        self._server_sock: Optional[socket.socket] = None

        if self.config.preferred_backend:
            self.manager.select_backend(self.config.preferred_backend)

    def handle_request(self, req: Dict[str, Any]) -> Dict[str, Any]:
        """Process a single JSON IPC command."""
        cmd = req.get("cmd")
        with self._lock:
            try:
                if cmd == "ping":
                    return {"ok": True, "pong": True}

                if cmd == "status":
                    telem = collect_telemetry()
                    fans = [
                        {
                            "id": f.id,
                            "name": f.name,
                            "rpm": f.rpm,
                            "speed_percent": f.speed_percent,
                            "auto_mode": f.auto_mode,
                            "controllable": f.controllable,
                            "backend_name": f.backend_name,
                            "extra": f.extra,
                        }
                        for f in self.manager.get_all_fans()
                    ]
                    return {
                        "ok": True,
                        "mode": self.config.mode,
                        "manual_speed_percent": self.config.manual_speed_percent,
                        "active_backend": (
                            self.manager.active_backend.name if self.manager.active_backend else None
                        ),
                        "diagnostics": self.manager.diagnostics(),
                        "fans": fans,
                        "curve": self.config.curve,
                        "platform_profile": (
                            self.manager.platform_backend.get_current_profile()
                            if self.manager.platform_backend
                            else None
                        ),
                        "platform_choices": (
                            self.manager.platform_backend.get_choices()
                            if self.manager.platform_backend
                            else []
                        ),
                        "telemetry": {
                            "cpu_percent": telem.cpu_percent,
                            "cpu_freq_mhz": telem.cpu_freq_mhz,
                            "ram_percent": telem.ram_percent,
                            "ram_used_gb": telem.ram_used_gb,
                            "ram_total_gb": telem.ram_total_gb,
                            "cpu_temp_c": telem.cpu_temp_c,
                            "gpu_temp_c": telem.gpu_temp_c,
                            "gpu_util_percent": telem.gpu_util_percent,
                            "gpu_name": telem.gpu_name,
                            "max_temp_c": telem.max_temp_c,
                            "sensors": telem.sensors,
                        },
                    }

                if cmd == "set_auto":
                    self.config.mode = "auto"
                    self.manager.restore_auto()
                    self.config.save(self.config_path)
                    return {"ok": True, "mode": "auto"}

                if cmd == "set_manual":
                    pct = max(0.0, min(100.0, float(req["percent"])))
                    self.config.mode = "manual"
                    self.config.manual_speed_percent = pct
                    self.manager.set_speed_all(pct)
                    self.config.save(self.config_path)
                    return {"ok": True, "mode": "manual", "percent": pct}

                if cmd == "set_curve":
                    curve = FanCurve.from_dict(req["curve"])
                    self.config.mode = "curve"
                    self.config.set_curve(curve)
                    self.curve_ctrl = CurveController(curve)
                    self.config.save(self.config_path)
                    self._apply_curve_step()
                    return {"ok": True, "mode": "curve"}

                if cmd == "set_backend":
                    name = str(req["backend"])
                    if not self.manager.select_backend(name):
                        return {"ok": False, "error": f"Backend '{name}' not available"}
                    self.config.preferred_backend = name
                    self.config.save(self.config_path)
                    return {"ok": True, "active_backend": name}

                if cmd == "set_platform_profile":
                    if not self.manager.platform_backend:
                        return {"ok": False, "error": "ACPI platform_profile not supported"}
                    profile = str(req["profile"])
                    self.manager.platform_backend.set_profile(profile)
                    self.config.platform_profile = profile
                    self.config.save(self.config_path)
                    return {"ok": True, "platform_profile": profile}

                if cmd == "set_nbfc_model":
                    nbfc = next(
                        (b for b in self.manager.available_backends if isinstance(b, NbfcBackend)),
                        None,
                    )
                    if not nbfc:
                        return {"ok": False, "error": "NBFC backend not available"}
                    model = str(req["model"])
                    nbfc.set_config(model)
                    self.config.nbfc_model = model
                    self.config.save(self.config_path)
                    return {"ok": True, "nbfc_model": model}

                return {"ok": False, "error": f"Unknown command: {cmd}"}
            except Exception as exc:
                logger.exception("Error handling IPC command %s", cmd)
                return {"ok": False, "error": str(exc)}

    def _apply_curve_step(self) -> None:
        if self.config.mode != "curve":
            return
        telem = collect_telemetry()
        if telem.max_temp_c is None:
            return
        next_spd = self.curve_ctrl.next_speed(telem.max_temp_c)
        if next_spd is not None:
            try:
                self.manager.set_speed_all(next_spd)
            except Exception as exc:
                logger.warning("Failed to apply curve speed %.1f%%: %s", next_spd, exc)

    def _control_loop(self) -> None:
        while self._running:
            with self._lock:
                if self.config.mode == "curve":
                    self._apply_curve_step()
            time.sleep(max(0.5, self.config.poll_interval_sec))

    def _serve_client(self, conn: socket.socket) -> None:
        try:
            data = conn.recv(65536).decode("utf-8", errors="ignore").strip()
            if not data:
                return
            req = json.loads(data)
            resp = self.handle_request(req)
            conn.sendall((json.dumps(resp) + "\n").encode("utf-8"))
        except Exception as exc:
            try:
                conn.sendall((json.dumps({"ok": False, "error": str(exc)}) + "\n").encode("utf-8"))
            except OSError:
                pass
        finally:
            conn.close()

    def start(self) -> None:
        """Start the Unix socket server and curve control loop."""
        if not hasattr(socket, "AF_UNIX"):
            raise RuntimeError("Unix domain sockets are required to run unifan-daemon")

        self.socket_path.parent.mkdir(parents=True, exist_ok=True)
        if self.socket_path.exists():
            self.socket_path.unlink()

        self._running = True
        self._server_sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._server_sock.bind(str(self.socket_path))
        os.chmod(self.socket_path, 0o666)
        self._server_sock.listen(16)
        self._server_sock.settimeout(1.0)

        loop_thread = threading.Thread(target=self._control_loop, daemon=True)
        loop_thread.start()
        logger.info("UniFan daemon listening on %s", self.socket_path)

        try:
            while self._running:
                try:
                    conn, _ = self._server_sock.accept()
                except socket.timeout:
                    continue
                threading.Thread(target=self._serve_client, args=(conn,), daemon=True).start()
        finally:
            self.stop()

    def stop(self) -> None:
        self._running = False
        try:
            self.manager.restore_auto()
        except Exception:
            pass
        if self._server_sock:
            try:
                self._server_sock.close()
            except OSError:
                pass
            self._server_sock = None
        if self.socket_path.exists():
            try:
                self.socket_path.unlink()
            except OSError:
                pass


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(message)s")
    daemon = UniFanDaemon()

    def _shutdown(_signum: int, _frame: Any) -> None:
        daemon.stop()

    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)
    daemon.start()
