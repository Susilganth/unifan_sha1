"""Linux hwmon sysfs fan control backend (/sys/class/hwmon)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

from .base import BackendCapability, FanBackend, FanInfo


@dataclass
class _HwmonFanNode:
    fan_id: str
    label: str
    hwmon_name: str
    pwm_path: Optional[Path]
    pwm_enable_path: Optional[Path]
    rpm_path: Optional[Path]
    original_enable: Optional[str] = None


def _read_text(path: Path) -> Optional[str]:
    try:
        return path.read_text(encoding="utf-8", errors="ignore").strip()
    except OSError:
        return None


def _read_int(path: Path) -> Optional[int]:
    txt = _read_text(path)
    if txt is None:
        return None
    try:
        return int(txt)
    except ValueError:
        return None


class HwmonBackend(FanBackend):
    """Controls fans via standard Linux /sys/class/hwmon/hwmon*/pwm* interfaces."""

    name = "hwmon"
    priority = 10

    def __init__(self, hwmon_root: Path | str = "/sys/class/hwmon") -> None:
        self.hwmon_root = Path(hwmon_root)
        self._nodes: Dict[str, _HwmonFanNode] = {}

    def _scan(self) -> Dict[str, _HwmonFanNode]:
        nodes: Dict[str, _HwmonFanNode] = {}
        if not self.hwmon_root.exists():
            return nodes

        for hwmon_dir in sorted(self.hwmon_root.iterdir()):
            if not hwmon_dir.is_dir():
                continue
            hwmon_name = _read_text(hwmon_dir / "name") or hwmon_dir.name

            # Collect pwm* and fan*_input indices
            indices: set[str] = set()
            for entry in hwmon_dir.iterdir():
                name = entry.name
                if name.startswith("pwm") and name[3:].isdigit():
                    indices.add(name[3:])
                elif name.startswith("fan") and name.endswith("_input"):
                    idx = name[3:-6]
                    if idx.isdigit():
                        indices.add(idx)

            for idx in sorted(indices, key=int):
                pwm_path = hwmon_dir / f"pwm{idx}"
                pwm_enable_path = hwmon_dir / f"pwm{idx}_enable"
                rpm_path = hwmon_dir / f"fan{idx}_input"
                label_path = hwmon_dir / f"fan{idx}_label"

                has_pwm = pwm_path.exists()
                has_rpm = rpm_path.exists()
                if not has_pwm and not has_rpm:
                    continue

                label = _read_text(label_path) or f"{hwmon_name} Fan {idx}"
                fan_id = f"{hwmon_dir.name}:fan{idx}"
                orig_enable = _read_text(pwm_enable_path) if pwm_enable_path.exists() else None
                nodes[fan_id] = _HwmonFanNode(
                    fan_id=fan_id,
                    label=label,
                    hwmon_name=hwmon_name,
                    pwm_path=pwm_path if has_pwm else None,
                    pwm_enable_path=pwm_enable_path if pwm_enable_path.exists() else None,
                    rpm_path=rpm_path if has_rpm else None,
                    original_enable=orig_enable,
                )
        return nodes

    def detect(self) -> bool:
        self._nodes = self._scan()
        return any(node.pwm_path is not None for node in self._nodes.values())

    def capabilities(self) -> set[BackendCapability]:
        caps = {BackendCapability.RPM_READ}
        if any(node.pwm_path is not None for node in self._nodes.values()):
            caps.add(BackendCapability.MANUAL_PERCENT)
            caps.add(BackendCapability.AUTO_MODE)
        return caps

    def get_fans(self) -> List[FanInfo]:
        if not self._nodes:
            self._nodes = self._scan()
        fans: List[FanInfo] = []
        for fan_id, node in self._nodes.items():
            rpm = _read_int(node.rpm_path) if node.rpm_path else None
            pwm_val = _read_int(node.pwm_path) if node.pwm_path else None
            speed_pct = round((pwm_val / 255.0) * 100.0, 1) if pwm_val is not None else None
            enable_val = _read_text(node.pwm_enable_path) if node.pwm_enable_path else None
            auto_mode = enable_val != "1"
            controllable = bool(
                node.pwm_path is not None and os.access(node.pwm_path, os.W_OK)
            )
            fans.append(
                FanInfo(
                    id=fan_id,
                    name=node.label,
                    rpm=rpm,
                    speed_percent=speed_pct,
                    auto_mode=auto_mode,
                    controllable=controllable,
                    backend_name=self.name,
                    extra={"driver": node.hwmon_name},
                )
            )
        return fans

    def set_speed(self, fan_id: str, percent: float) -> None:
        if fan_id not in self._nodes:
            raise KeyError(f"Unknown hwmon fan: {fan_id}")
        node = self._nodes[fan_id]
        if node.pwm_path is None:
            raise OSError(f"Fan {fan_id} does not expose a PWM sysfs node")

        clamped = max(0.0, min(100.0, float(percent)))
        pwm_value = int(round((clamped / 100.0) * 255.0))

        if node.pwm_enable_path is not None:
            current_enable = _read_text(node.pwm_enable_path)
            if current_enable != "1":
                if node.original_enable is None:
                    node.original_enable = current_enable
                node.pwm_enable_path.write_text("1\n", encoding="utf-8")

        node.pwm_path.write_text(f"{pwm_value}\n", encoding="utf-8")

    def set_auto(self, fan_id: str) -> None:
        if fan_id not in self._nodes:
            raise KeyError(f"Unknown hwmon fan: {fan_id}")
        node = self._nodes[fan_id]
        if node.pwm_enable_path is None:
            return
        restore_mode = node.original_enable if node.original_enable in ("2", "3", "0") else "2"
        node.pwm_enable_path.write_text(f"{restore_mode}\n", encoding="utf-8")
