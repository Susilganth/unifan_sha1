"""NBFC-Linux (NoteBook FanControl) backend with DMI model auto-matching."""

from __future__ import annotations

import difflib
import re
import shutil
import subprocess
from pathlib import Path
from typing import List, Optional

from .base import BackendCapability, FanBackend, FanInfo


class NbfcBackend(FanBackend):
    """Wraps nbfc-linux CLI for laptops requiring Embedded Controller profiles."""

    name = "nbfc"
    priority = 30

    def __init__(self, dmi_root: Path | str = "/sys/class/dmi/id") -> None:
        self.dmi_root = Path(dmi_root)
        self._nbfc_bin: Optional[str] = shutil.which("nbfc")

    def detect(self) -> bool:
        self._nbfc_bin = shutil.which("nbfc")
        return self._nbfc_bin is not None

    def capabilities(self) -> set[BackendCapability]:
        return {
            BackendCapability.MANUAL_PERCENT,
            BackendCapability.AUTO_MODE,
            BackendCapability.MODEL_CONFIG,
        }

    def _run(self, args: List[str], timeout: float = 5.0) -> subprocess.CompletedProcess[str]:
        if not self._nbfc_bin:
            raise FileNotFoundError("nbfc binary not found in PATH")
        return subprocess.run(
            [self._nbfc_bin, *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )

    def list_configs(self) -> List[str]:
        """Return all available NBFC laptop configuration names."""
        if not self.detect():
            return []
        proc = self._run(["config", "-l"])
        if proc.returncode != 0:
            return []
        return [line.strip() for line in proc.stdout.splitlines() if line.strip()]

    def get_dmi_model_string(self) -> str:
        """Read vendor + product name from DMI sysfs for profile matching."""
        parts: List[str] = []
        for field in ("sys_vendor", "product_name"):
            p = self.dmi_root / field
            try:
                val = p.read_text(encoding="utf-8", errors="ignore").strip()
                if val and val.lower() not in ("to be filled by o.e.m.", "default string"):
                    parts.append(val)
            except OSError:
                pass
        return " ".join(parts)

    def find_best_config(self, configs: Optional[List[str]] = None) -> Optional[str]:
        """Find the closest matching NBFC config for the current laptop's DMI."""
        available = configs if configs is not None else self.list_configs()
        target = self.get_dmi_model_string()
        if not available or not target:
            return None
        matches = difflib.get_close_matches(target, available, n=1, cutoff=0.45)
        if matches:
            return matches[0]
        # Fallback: token overlap score
        target_tokens = set(re.findall(r"[a-z0-9]+", target.lower()))
        best_score = 0
        best_cfg: Optional[str] = None
        for cfg in available:
            cfg_tokens = set(re.findall(r"[a-z0-9]+", cfg.lower()))
            score = len(target_tokens & cfg_tokens)
            if score > best_score:
                best_score = score
                best_cfg = cfg
        return best_cfg if best_score >= 2 else None

    def set_config(self, model_name: str) -> None:
        proc = self._run(["config", "-s", model_name])
        if proc.returncode != 0:
            raise OSError(proc.stderr.strip() or f"Failed to set NBFC config: {model_name}")

    def get_fans(self) -> List[FanInfo]:
        if not self.detect():
            return []
        proc = self._run(["status", "-a"])
        if proc.returncode != 0:
            return []

        fans: List[FanInfo] = []
        current_idx: Optional[int] = None
        current_name = "NBFC Fan"
        current_speed: Optional[float] = None
        current_auto = True

        def _flush() -> None:
            if current_idx is not None:
                fans.append(
                    FanInfo(
                        id=f"nbfc:fan{current_idx}",
                        name=current_name,
                        rpm=None,
                        speed_percent=current_speed,
                        auto_mode=current_auto,
                        controllable=True,
                        backend_name=self.name,
                    )
                )

        fan_counter = 0
        for raw_line in proc.stdout.splitlines():
            line = raw_line.strip()
            if line.lower().startswith("fan display name"):
                _flush()
                current_idx = fan_counter
                fan_counter += 1
                current_name = line.split(":", 1)[-1].strip() or f"NBFC Fan {current_idx}"
                current_speed = None
                current_auto = True
            elif line.lower().startswith("auto control enabled"):
                val = line.split(":", 1)[-1].strip().lower()
                current_auto = val in ("true", "1", "yes")
            elif line.lower().startswith("current fan speed"):
                val = line.split(":", 1)[-1].strip().rstrip("%")
                try:
                    current_speed = float(val)
                except ValueError:
                    current_speed = None
        _flush()
        return fans

    def set_speed(self, fan_id: str, percent: float) -> None:
        clamped = max(0.0, min(100.0, float(percent)))
        idx = fan_id.replace("nbfc:fan", "") if fan_id.startswith("nbfc:fan") else "0"
        args = ["set", "-s", f"{clamped:.0f}"]
        if idx.isdigit():
            args.extend(["-f", idx])
        proc = self._run(args)
        if proc.returncode != 0:
            raise OSError(proc.stderr.strip() or "nbfc set failed")

    def set_auto(self, fan_id: str) -> None:
        idx = fan_id.replace("nbfc:fan", "") if fan_id.startswith("nbfc:fan") else "0"
        args = ["set", "-a"]
        if idx.isdigit():
            args.extend(["-f", idx])
        proc = self._run(args)
        if proc.returncode != 0:
            raise OSError(proc.stderr.strip() or "nbfc set -a failed")
