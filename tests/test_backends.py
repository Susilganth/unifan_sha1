"""Unit tests for multi-backend fan control discovery and operations."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from unifan.backends import (
    BackendCapability,
    BackendManager,
    HwmonBackend,
    NbfcBackend,
    PlatformProfileBackend,
    ThinkPadAcpiBackend,
)


def test_hwmon_backend_scan_set_and_restore(tmp_path: Path) -> None:
    hwmon0 = tmp_path / "hwmon0"
    hwmon0.mkdir()
    (hwmon0 / "name").write_text("dell_smm\n", encoding="utf-8")
    (hwmon0 / "pwm1").write_text("128\n", encoding="utf-8")
    (hwmon0 / "pwm1_enable").write_text("2\n", encoding="utf-8")
    (hwmon0 / "fan1_input").write_text("2400\n", encoding="utf-8")
    (hwmon0 / "fan1_label").write_text("CPU Fan\n", encoding="utf-8")

    backend = HwmonBackend(hwmon_root=tmp_path)
    assert backend.detect() is True
    assert BackendCapability.MANUAL_PERCENT in backend.capabilities()

    fans = backend.get_fans()
    assert len(fans) == 1
    assert fans[0].name == "CPU Fan"
    assert fans[0].rpm == 2400
    assert fans[0].auto_mode is True

    backend.set_speed(fans[0].id, 100.0)
    assert (hwmon0 / "pwm1_enable").read_text(encoding="utf-8").strip() == "1"
    assert (hwmon0 / "pwm1").read_text(encoding="utf-8").strip() == "255"

    backend.restore_auto()
    assert (hwmon0 / "pwm1_enable").read_text(encoding="utf-8").strip() == "2"


def test_thinkpad_acpi_backend(tmp_path: Path) -> None:
    proc_fan = tmp_path / "fan"
    proc_fan.write_text("status:\t\tenabled\nspeed:\t\t3200\nlevel:\t\tauto\n", encoding="utf-8")

    backend = ThinkPadAcpiBackend(fan_proc_path=proc_fan)
    assert backend.detect() is True
    fans = backend.get_fans()
    assert len(fans) == 1
    assert fans[0].rpm == 3200
    assert fans[0].auto_mode is True

    backend.set_speed("thinkpad:fan0", 50.0)
    assert proc_fan.read_text(encoding="utf-8").strip() == "level 4"

    backend.set_speed("thinkpad:fan0", 100.0)
    assert proc_fan.read_text(encoding="utf-8").strip() == "level full-speed"

    backend.set_auto("thinkpad:fan0")
    assert proc_fan.read_text(encoding="utf-8").strip() == "level auto"


def test_nbfc_dmi_matching_and_status(tmp_path: Path) -> None:
    dmi = tmp_path / "dmi"
    dmi.mkdir()
    (dmi / "sys_vendor").write_text("Acer\n", encoding="utf-8")
    (dmi / "product_name").write_text("Nitro AN515-57\n", encoding="utf-8")

    with patch("shutil.which", return_value="/usr/bin/nbfc"):
        backend = NbfcBackend(dmi_root=dmi)
        assert backend.detect() is True
        best = backend.find_best_config(
            ["HP Pavilion 15", "Acer Nitro AN515-57", "Lenovo ThinkPad T480"]
        )
        assert best == "Acer Nitro AN515-57"

        sample_status = (
            "Fan Display Name       : CPU Fan\n"
            "Auto Control Enabled   : False\n"
            "Current Fan Speed      : 65.00%\n"
        )
        with patch.object(
            backend,
            "_run",
            return_value=SimpleNamespace(returncode=0, stdout=sample_status, stderr=""),
        ):
            fans = backend.get_fans()
            assert len(fans) == 1
            assert fans[0].name == "CPU Fan"
            assert fans[0].auto_mode is False
            assert fans[0].speed_percent == 65.0


def test_platform_profile_backend_and_manager_ranking(tmp_path: Path) -> None:
    acpi = tmp_path / "acpi"
    acpi.mkdir()
    (acpi / "platform_profile").write_text("balanced\n", encoding="utf-8")
    (acpi / "platform_profile_choices").write_text("low-power balanced performance\n", encoding="utf-8")

    plat = PlatformProfileBackend(acpi_root=acpi)
    assert plat.detect() is True
    assert plat.get_choices() == ["low-power", "balanced", "performance"]

    plat.set_speed("acpi:platform_profile", 90.0)
    assert plat.get_current_profile() == "performance"

    # Manager should prefer hwmon over platform_profile when both exist
    hwmon = tmp_path / "hwmon"
    (hwmon / "hwmon0").mkdir(parents=True)
    (hwmon / "hwmon0" / "name").write_text("asus\n", encoding="utf-8")
    (hwmon / "hwmon0" / "pwm1").write_text("100\n", encoding="utf-8")

    mgr = BackendManager(backends=[plat, HwmonBackend(hwmon_root=hwmon)])
    assert mgr.active_backend is not None
    assert mgr.active_backend.name == "hwmon"
    assert mgr.platform_backend is plat
