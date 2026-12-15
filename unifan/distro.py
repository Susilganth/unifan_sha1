"""Linux distribution and package manager detection."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional


@dataclass
class DistroInfo:
    id: str
    pretty_name: str
    pkg_manager: Optional[str]
    install_cmd: Optional[List[str]]


PKG_MANAGERS: Dict[str, List[str]] = {
    "apt-get": ["sudo", "apt-get", "install", "-y"],
    "dnf": ["sudo", "dnf", "install", "-y"],
    "pacman": ["sudo", "pacman", "-S", "--noconfirm"],
    "zypper": ["sudo", "zypper", "install", "-y"],
    "apk": ["sudo", "apk", "add"],
}


def detect_distro(os_release_path: Path | str = "/etc/os-release") -> DistroInfo:
    """Detect Linux distro from /etc/os-release and available package manager."""
    distro_id = "linux"
    pretty = "Linux"
    path = Path(os_release_path)
    if path.exists():
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("ID="):
                distro_id = line.split("=", 1)[1].strip().strip('"').lower()
            elif line.startswith("PRETTY_NAME="):
                pretty = line.split("=", 1)[1].strip().strip('"')

    pkg_mgr: Optional[str] = None
    install_cmd: Optional[List[str]] = None
    for mgr, cmd in PKG_MANAGERS.items():
        if shutil.which(mgr):
            pkg_mgr = mgr
            install_cmd = list(cmd)
            break

    return DistroInfo(
        id=distro_id,
        pretty_name=pretty,
        pkg_manager=pkg_mgr,
        install_cmd=install_cmd,
    )
