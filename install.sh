#!/usr/bin/env bash
set -euo pipefail

echo "=== UniFan Universal Linux Installer ==="

install_deps() {
  if command -v apt-get >/dev/null 2>&1; then
    echo "[*] Detected apt (Debian/Ubuntu)"
    sudo apt-get update
    sudo apt-get install -y python3 python3-venv python3-tk lm-sensors
  elif command -v dnf >/dev/null 2>&1; then
    echo "[*] Detected dnf (Fedora/RHEL)"
    sudo dnf install -y python3 python3-tkinter lm_sensors
  elif command -v pacman >/dev/null 2>&1; then
    echo "[*] Detected pacman (Arch/Manjaro)"
    sudo pacman -S --noconfirm --needed python tk lm_sensors
  elif command -v zypper >/dev/null 2>&1; then
    echo "[*] Detected zypper (openSUSE)"
    sudo zypper install -y python3 python3-tk sensors
  elif command -v apk >/dev/null 2>&1; then
    echo "[*] Detected apk (Alpine)"
    sudo apk add python3 py3-tkinter lm-sensors
  else
    echo "[!] Unknown package manager. Ensure python3, python3-venv, tkinter, and lm-sensors are installed."
  fi
}

install_deps

echo "[*] Installing UniFan into /opt/unifan/venv ..."
sudo mkdir -p /opt/unifan
sudo python3 -m venv /opt/unifan/venv
sudo /opt/unifan/venv/bin/pip install --upgrade pip
sudo /opt/unifan/venv/bin/pip install .

echo "[*] Creating CLI/GUI symlinks in /usr/local/bin ..."
sudo ln -sf /opt/unifan/venv/bin/unifan /usr/local/bin/unifan
sudo ln -sf /opt/unifan/venv/bin/unifan-ctl /usr/local/bin/unifan-ctl

if command -v systemctl >/dev/null 2>&1; then
  echo "[*] Installing systemd service ..."
  sudo cp packaging/systemd/unifan.service /etc/systemd/system/unifan.service
  sudo systemctl daemon-reload
  sudo systemctl enable --now unifan.service
fi

if [ -d /usr/share/polkit-1/actions ]; then
  echo "[*] Installing Polkit policy ..."
  sudo cp packaging/polkit/org.unifan.policy /usr/share/polkit-1/actions/org.unifan.policy
fi

if [ -d /usr/share/applications ]; then
  sudo cp packaging/unifan.desktop /usr/share/applications/unifan.desktop
fi

echo "=== Installation complete! Run 'unifan' to launch the GUI or 'unifan-ctl status' ==="
