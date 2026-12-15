"""ThinkPad ACPI fan control backend (/proc/acpi/ibm/fan)."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import List, Optional

from .base import BackendCapability, FanBackend, FanInfo


class ThinkPadAcpiBackend(FanBackend):
    """Controls Lenovo/IBM ThinkPad fans via /proc/acpi/ibm/fan."""

    name = "thinkpad_acpi"
    priority = 20

    def __init__(self, fan_proc_path: Path | str = "/proc/acpi/ibm/fan") -> None:
        self.fan_proc_path = Path(fan_proc_path)

    def detect(self) -> bool:
        return self.fan_proc_path.exists()

    def capabilities(self) -> set[BackendCapability]:
        return {
            BackendCapability.MANUAL_PERCENT,
            BackendCapability.AUTO_MODE,
            BackendCapability.RPM_READ,
        }

    def _parse_proc(self) -> tuple[Optional[int], Optional[str]]:
        try:
            content = self.fan_proc_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return None, None

        rpm: Optional[int] = None
        level: Optional[str] = None
        for line in content.splitlines():
            if m := re.match(r"^speed:\s*(\d+)", line, re.IGNORECASE):
                rpm = int(m.group(1))
            elif m := re.match(r"^level:\s*(\S+)", line, re.IGNORECASE):
                level = m.group(1).lower()
        return rpm, level

    def get_fans(self) -> List[FanInfo]:
        if not self.detect():
            return []
        rpm, level = self._parse_proc()
        auto_mode = level == "auto" if level is not None else True
        speed_pct: Optional[float] = None
        if level is not None:
            if level.isdigit():
                speed_pct = round((int(level) / 7.0) * 100.0, 1)
            elif level in ("full-speed", "disengaged"):
                speed_pct = 100.0

        return [
            FanInfo(
                id="thinkpad:fan0",
                name="ThinkPad System Fan",
                rpm=rpm,
                speed_percent=speed_pct,
                auto_mode=auto_mode,
                controllable=os.access(self.fan_proc_path, os.W_OK),
                backend_name=self.name,
                extra={"level": level},
            )
        ]

    def set_speed(self, fan_id: str, percent: float) -> None:
        clamped = max(0.0, min(100.0, float(percent)))
        if clamped >= 98.0:
            cmd = "level full-speed\n"
        else:
            # ThinkPad ACPI accepts discrete levels 0..7
            level = int(round((clamped / 100.0) * 7.0))
            cmd = f"level {level}\n"
        self.fan_proc_path.write_text(cmd, encoding="utf-8")

    def set_auto(self, fan_id: str) -> None:
        self.fan_proc_path.write_text("level auto\n", encoding="utf-8")
