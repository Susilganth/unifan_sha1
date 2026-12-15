"""Base interfaces and data structures for fan control backends."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional


class BackendCapability(str, Enum):
    """Capabilities supported by a fan backend."""

    MANUAL_PERCENT = "manual_percent"
    AUTO_MODE = "auto_mode"
    RPM_READ = "rpm_read"
    PLATFORM_PROFILE = "platform_profile"
    MODEL_CONFIG = "model_config"


@dataclass
class FanInfo:
    """Represents a single controllable or observable fan."""

    id: str
    name: str
    rpm: Optional[int] = None
    speed_percent: Optional[float] = None
    auto_mode: bool = True
    controllable: bool = False
    backend_name: str = ""
    extra: dict = field(default_factory=dict)


class FanBackend(ABC):
    """Abstract base class for Linux fan control backends."""

    name: str = "base"
    priority: int = 100  # Lower number = higher preference

    @abstractmethod
    def detect(self) -> bool:
        """Return True if this backend is available on the current hardware."""

    @abstractmethod
    def capabilities(self) -> set[BackendCapability]:
        """Return the set of capabilities supported by this backend."""

    @abstractmethod
    def get_fans(self) -> List[FanInfo]:
        """Return current state of all fans managed by this backend."""

    @abstractmethod
    def set_speed(self, fan_id: str, percent: float) -> None:
        """Set manual fan speed percentage (0..100)."""

    @abstractmethod
    def set_auto(self, fan_id: str) -> None:
        """Restore automatic/firmware fan control for a specific fan."""

    def restore_auto(self) -> None:
        """Restore automatic control for all fans managed by this backend."""
        for fan in self.get_fans():
            if fan.controllable:
                try:
                    self.set_auto(fan.id)
                except OSError:
                    pass

    def is_writable(self) -> bool:
        """Return True if the current process has permission to control fans."""
        return any(f.controllable for f in self.get_fans())
