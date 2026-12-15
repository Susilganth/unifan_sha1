"""Unified backend discovery and fan control manager."""

from __future__ import annotations

from typing import Dict, List, Optional

from .base import BackendCapability, FanBackend, FanInfo
from .hwmon import HwmonBackend
from .nbfc import NbfcBackend
from .platform_profile import PlatformProfileBackend
from .thinkpad import ThinkPadAcpiBackend


class BackendManager:
    """Discovers available fan backends and routes operations to the best match."""

    def __init__(self, backends: Optional[List[FanBackend]] = None) -> None:
        if backends is not None:
            self.all_backends = sorted(backends, key=lambda b: b.priority)
        else:
            self.all_backends = sorted(
                [
                    HwmonBackend(),
                    ThinkPadAcpiBackend(),
                    NbfcBackend(),
                    PlatformProfileBackend(),
                ],
                key=lambda b: b.priority,
            )
        self.available_backends: List[FanBackend] = []
        self.active_backend: Optional[FanBackend] = None
        self.platform_backend: Optional[PlatformProfileBackend] = None
        self.refresh()

    def refresh(self) -> None:
        """Re-scan hardware for available backends."""
        self.available_backends = [b for b in self.all_backends if b.detect()]
        self.platform_backend = next(
            (b for b in self.available_backends if isinstance(b, PlatformProfileBackend)),
            None,
        )

        # Pick highest-priority backend capable of direct manual control
        direct = [
            b
            for b in self.available_backends
            if BackendCapability.MANUAL_PERCENT in b.capabilities()
        ]
        if direct:
            self.active_backend = direct[0]
        elif self.available_backends:
            self.active_backend = self.available_backends[0]
        else:
            self.active_backend = None

    def select_backend(self, name: str) -> bool:
        """Manually switch active backend by name."""
        for b in self.available_backends:
            if b.name == name:
                self.active_backend = b
                return True
        return False

    def get_all_fans(self) -> List[FanInfo]:
        """Collect fans from the active backend plus any RPM-only hwmon sensors."""
        fans: List[FanInfo] = []
        seen_ids: set[str] = set()
        if self.active_backend:
            for f in self.active_backend.get_fans():
                fans.append(f)
                seen_ids.add(f.id)

        # Include hwmon RPM readouts even if another backend (e.g. NBFC) is active
        for b in self.available_backends:
            if b is self.active_backend or isinstance(b, PlatformProfileBackend):
                continue
            for f in b.get_fans():
                if f.id not in seen_ids and f.rpm is not None:
                    fans.append(f)
                    seen_ids.add(f.id)
        return fans

    def set_speed_all(self, percent: float) -> None:
        if not self.active_backend:
            raise RuntimeError("No controllable fan backend detected")
        fans = self.active_backend.get_fans()
        controllable = [f for f in fans if f.controllable]
        target_fans = controllable if controllable else fans
        if not target_fans:
            raise RuntimeError(f"Backend '{self.active_backend.name}' reported no fans")
        for fan in target_fans:
            self.active_backend.set_speed(fan.id, percent)

    def set_speed(self, fan_id: str, percent: float) -> None:
        for b in self.available_backends:
            if any(f.id == fan_id for f in b.get_fans()):
                b.set_speed(fan_id, percent)
                return
        raise KeyError(f"Fan '{fan_id}' not found in any active backend")

    def restore_auto(self) -> None:
        for b in self.available_backends:
            b.restore_auto()

    def diagnostics(self) -> List[Dict[str, object]]:
        """Return a summary of all backends for the GUI setup/diagnostics tab."""
        report: List[Dict[str, object]] = []
        for b in self.all_backends:
            detected = b.detect()
            report.append(
                {
                    "name": b.name,
                    "detected": detected,
                    "active": b is self.active_backend,
                    "capabilities": sorted(c.value for c in b.capabilities()) if detected else [],
                    "writable": b.is_writable() if detected else False,
                    "fan_count": len(b.get_fans()) if detected else 0,
                }
            )
        return report
