"""System telemetry: CPU, GPU, RAM, temperatures, and laptop DMI identity."""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Optional

import psutil


@dataclass
class SystemTelemetry:
    """Snapshot of hardware utilization and thermal sensors."""

    cpu_percent: float = 0.0
    cpu_freq_mhz: Optional[float] = None
    ram_percent: float = 0.0
    ram_used_gb: float = 0.0
    ram_total_gb: float = 0.0
    cpu_temp_c: Optional[float] = None
    gpu_temp_c: Optional[float] = None
    gpu_util_percent: Optional[float] = None
    gpu_name: Optional[str] = None
    max_temp_c: Optional[float] = None
    sensors: Dict[str, float] = field(default_factory=dict)


def get_laptop_identity(dmi_root: Path | str = "/sys/class/dmi/id") -> Dict[str, str]:
    """Read vendor, model, and BIOS version from Linux DMI sysfs."""
    root = Path(dmi_root)
    info: Dict[str, str] = {}
    for key in ("sys_vendor", "product_name", "product_version", "bios_version"):
        try:
            val = (root / key).read_text(encoding="utf-8", errors="ignore").strip()
            if val:
                info[key] = val
        except OSError:
            pass
    return info


def _read_nvidia_smi() -> tuple[Optional[str], Optional[float], Optional[float]]:
    if not shutil.which("nvidia-smi"):
        return None, None, None
    try:
        proc = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,temperature.gpu,utilization.gpu",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=2.0,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return None, None, None
        parts = [p.strip() for p in proc.stdout.strip().splitlines()[0].split(",")]
        name = parts[0] if len(parts) > 0 else None
        temp = float(parts[1]) if len(parts) > 1 and parts[1].replace(".", "", 1).isdigit() else None
        util = float(parts[2]) if len(parts) > 2 and parts[2].replace(".", "", 1).isdigit() else None
        return name, temp, util
    except (OSError, subprocess.SubprocessError, ValueError):
        return None, None, None


def collect_telemetry() -> SystemTelemetry:
    """Gather current CPU, RAM, GPU, and thermal sensor metrics."""
    cpu_pct = psutil.cpu_percent(interval=None)
    freq = psutil.cpu_freq()
    vm = psutil.virtual_memory()

    sensors: Dict[str, float] = {}
    cpu_temp: Optional[float] = None
    gpu_temp: Optional[float] = None

    if hasattr(psutil, "sensors_temperatures"):
        try:
            raw_temps = psutil.sensors_temperatures(fahrenheit=False) or {}
            for chip, entries in raw_temps.items():
                for idx, entry in enumerate(entries):
                    label = entry.label or f"{chip}_{idx}"
                    sensors[f"{chip}:{label}"] = round(entry.current, 1)
                    chip_l = chip.lower()
                    label_l = label.lower()
                    if cpu_temp is None and (
                        "coretemp" in chip_l
                        or "k10temp" in chip_l
                        or "zenpower" in chip_l
                        or "package" in label_l
                        or "tctl" in label_l
                        or "cpu" in label_l
                    ):
                        cpu_temp = round(entry.current, 1)
                    if gpu_temp is None and ("amdgpu" in chip_l or "nouveau" in chip_l or "gpu" in label_l):
                        gpu_temp = round(entry.current, 1)
        except Exception:
            pass

    gpu_name, nv_temp, nv_util = _read_nvidia_smi()
    if nv_temp is not None:
        gpu_temp = nv_temp
        sensors["nvidia:gpu"] = nv_temp

    if cpu_temp is None and sensors:
        cpu_temp = max(sensors.values())

    temps = [v for v in (cpu_temp, gpu_temp) if v is not None]
    max_temp = max(temps) if temps else (max(sensors.values()) if sensors else None)

    return SystemTelemetry(
        cpu_percent=round(cpu_pct, 1),
        cpu_freq_mhz=round(freq.current, 0) if freq else None,
        ram_percent=round(vm.percent, 1),
        ram_used_gb=round(vm.used / (1024**3), 2),
        ram_total_gb=round(vm.total / (1024**3), 2),
        cpu_temp_c=cpu_temp,
        gpu_temp_c=gpu_temp,
        gpu_util_percent=nv_util,
        gpu_name=gpu_name,
        max_temp_c=max_temp,
        sensors=sensors,
    )
