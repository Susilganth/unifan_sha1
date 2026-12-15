"""Persistent configuration management for UniFan."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

from .curve import FanCurve


def default_config_path() -> Path:
    """Choose /etc/unifan/config.json for root daemon, else XDG user config."""
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        return Path("/etc/unifan/config.json")
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "unifan" / "config.json"


@dataclass
class UniFanConfig:
    """Serializable configuration shared between GUI and daemon."""

    mode: str = "auto"  # "auto" | "manual" | "curve"
    manual_speed_percent: float = 50.0
    preferred_backend: Optional[str] = None
    nbfc_model: Optional[str] = None
    platform_profile: Optional[str] = None
    poll_interval_sec: float = 2.0
    curve: dict = field(default_factory=lambda: FanCurve().to_dict())

    def get_curve(self) -> FanCurve:
        return FanCurve.from_dict(self.curve)

    def set_curve(self, curve: FanCurve) -> None:
        self.curve = curve.to_dict()

    def save(self, path: Optional[Path] = None) -> Path:
        target = path or default_config_path()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        return target

    @classmethod
    def load(cls, path: Optional[Path] = None) -> "UniFanConfig":
        target = path or default_config_path()
        if not target.exists():
            return cls()
        try:
            data = json.loads(target.read_text(encoding="utf-8"))
            return cls(
                mode=str(data.get("mode", "auto")),
                manual_speed_percent=float(data.get("manual_speed_percent", 50.0)),
                preferred_backend=data.get("preferred_backend"),
                nbfc_model=data.get("nbfc_model"),
                platform_profile=data.get("platform_profile"),
                poll_interval_sec=float(data.get("poll_interval_sec", 2.0)),
                curve=data.get("curve") or FanCurve().to_dict(),
            )
        except (OSError, ValueError, TypeError):
            return cls()
