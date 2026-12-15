"""Unit tests for fan curves, hysteresis, config, distro detection, and daemon IPC."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from unifan.backends import BackendManager, PlatformProfileBackend
from unifan.config import UniFanConfig
from unifan.curve import CurveController, FanCurve
from unifan.daemon import UniFanDaemon
from unifan.distro import detect_distro


def test_fan_curve_interpolation_and_hysteresis() -> None:
    curve = FanCurve(name="Test", points=[(40, 20), (60, 60), (80, 100)], hysteresis_c=4.0)
    assert curve.evaluate(30) == 20.0
    assert curve.evaluate(50) == 40.0
    assert curve.evaluate(95) == 100.0

    ctrl = CurveController(curve)
    assert ctrl.next_speed(50.0) == 40.0
    # Small 2C drop within hysteresis (4C) -> no change
    assert ctrl.next_speed(48.0) is None
    # 5C drop exceeds hysteresis -> updates
    assert ctrl.next_speed(45.0) == 30.0
    # Rising temp -> updates immediately
    assert ctrl.next_speed(60.0) == 60.0


def test_config_roundtrip(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    cfg = UniFanConfig(mode="manual", manual_speed_percent=72.5, nbfc_model="Acer Nitro")
    cfg.save(cfg_path)

    loaded = UniFanConfig.load(cfg_path)
    assert loaded.mode == "manual"
    assert loaded.manual_speed_percent == 72.5
    assert loaded.nbfc_model == "Acer Nitro"


def test_daemon_ipc_commands(tmp_path: Path) -> None:
    acpi = tmp_path / "acpi"
    acpi.mkdir()
    (acpi / "platform_profile").write_text("balanced\n", encoding="utf-8")
    (acpi / "platform_profile_choices").write_text("quiet balanced performance\n", encoding="utf-8")

    mgr = BackendManager(backends=[PlatformProfileBackend(acpi_root=acpi)])
    daemon = UniFanDaemon(
        socket_path=tmp_path / "unifan.sock",
        config_path=tmp_path / "cfg.json",
        manager=mgr,
    )

    assert daemon.handle_request({"cmd": "ping"}) == {"ok": True, "pong": True}

    status = daemon.handle_request({"cmd": "status"})
    assert status["ok"] is True
    assert status["active_backend"] == "platform_profile"
    assert "telemetry" in status

    prof = daemon.handle_request({"cmd": "set_platform_profile", "profile": "performance"})
    assert prof == {"ok": True, "platform_profile": "performance"}
    assert (acpi / "platform_profile").read_text(encoding="utf-8").strip() == "performance"

    manual = daemon.handle_request({"cmd": "set_manual", "percent": 20.0})
    assert manual == {"ok": True, "mode": "manual", "percent": 20.0}
    assert (acpi / "platform_profile").read_text(encoding="utf-8").strip() == "quiet"

    auto = daemon.handle_request({"cmd": "set_auto"})
    assert auto == {"ok": True, "mode": "auto"}


def test_detect_distro(tmp_path: Path) -> None:
    os_rel = tmp_path / "os-release"
    os_rel.write_text('ID=fedora\nPRETTY_NAME="Fedora Linux 41"\n', encoding="utf-8")
    with patch("shutil.which", side_effect=lambda cmd: "/usr/bin/dnf" if cmd == "dnf" else None):
        info = detect_distro(os_rel)
        assert info.id == "fedora"
        assert info.pretty_name == "Fedora Linux 41"
        assert info.pkg_manager == "dnf"
