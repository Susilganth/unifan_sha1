"""Fan control hardware backends."""

from .base import BackendCapability, FanBackend, FanInfo
from .hwmon import HwmonBackend
from .manager import BackendManager
from .nbfc import NbfcBackend
from .platform_profile import PlatformProfileBackend
from .thinkpad import ThinkPadAcpiBackend

__all__ = [
    "BackendCapability",
    "BackendManager",
    "FanBackend",
    "FanInfo",
    "HwmonBackend",
    "NbfcBackend",
    "PlatformProfileBackend",
    "ThinkPadAcpiBackend",
]
