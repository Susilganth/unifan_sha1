"""ACPI Platform Profile backend (/sys/firmware/acpi/platform_profile)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import List, Optional

from .base import BackendCapability, FanBackend, FanInfo


class PlatformProfileBackend(FanBackend):
    """Controls thermal/fan profiles via kernel ACPI platform_profile sysfs."""

    name = "platform_profile"
    priority = 50  # Universal fallback when direct PWM/EC control isn't exposed

    def __init__(self, acpi_root: Path | str = "/sys/firmware/acpi") -> None:
        self.acpi_root = Path(acpi_root)
        self.profile_path = self.acpi_root / "platform_profile"
        self.choices_path = self.acpi_root / "platform_profile_choices"

    def detect(self) -> bool:
        return self.profile_path.exists() and self.choices_path.exists()

    def capabilities(self) -> set[BackendCapability]:
        return {BackendCapability.PLATFORM_PROFILE}

    def get_choices(self) -> List[str]:
        try:
            raw = self.choices_path.read_text(encoding="utf-8", errors="ignore").strip()
            return [c for c in raw.split() if c]
        except OSError:
            return []

    def get_current_profile(self) -> Optional[str]:
        try:
            return self.profile_path.read_text(encoding="utf-8", errors="ignore").strip() or None
        except OSError:
            return None

    def set_profile(self, profile: str) -> None:
        choices = self.get_choices()
        if choices and profile not in choices:
            raise ValueError(f"Unsupported platform profile '{profile}'. Choices: {choices}")
        self.profile_path.write_text(f"{profile}\n", encoding="utf-8")

    def get_fans(self) -> List[FanInfo]:
        if not self.detect():
            return []
        current = self.get_current_profile()
        choices = self.get_choices()
        return [
            FanInfo(
                id="acpi:platform_profile",
                name=f"Firmware Thermal Profile ({current or 'unknown'})",
                rpm=None,
                speed_percent=None,
                auto_mode=True,
                controllable=os.access(self.profile_path, os.W_OK),
                backend_name=self.name,
                extra={"current_profile": current, "choices": choices},
            )
        ]

    def set_speed(self, fan_id: str, percent: float) -> None:
        """Map a percentage to the closest available ACPI platform profile."""
        choices = self.get_choices()
        if not choices:
            raise OSError("No platform_profile_choices available")
        # Ordered from quietest to loudest
        ordered_low = [c for c in ("low-power", "quiet", "cool") if c in choices]
        ordered_mid = [c for c in ("balanced", "balanced-performance") if c in choices]
        ordered_high = [c for c in ("performance",) if c in choices]

        if percent <= 35.0 and ordered_low:
            self.set_profile(ordered_low[0])
        elif percent >= 75.0 and ordered_high:
            self.set_profile(ordered_high[0])
        elif ordered_mid:
            self.set_profile(ordered_mid[0])
        else:
            self.set_profile(choices[0])

    def set_auto(self, fan_id: str) -> None:
        choices = self.get_choices()
        if "balanced" in choices:
            self.set_profile("balanced")
