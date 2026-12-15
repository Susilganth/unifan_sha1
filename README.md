# UniFan — Universal Linux Laptop Fan Control

A generalized, distro-agnostic Linux laptop fan control application with a lightweight **CustomTkinter** GUI, **background systemd daemon**, and a **multi-backend hardware abstraction layer**.

Unlike single-backend tools tied to Debian/Ubuntu or a specific EC tool, UniFan automatically discovers and ranks the best fan control mechanism available on your laptop:

1. **Linux `hwmon` PWM (`/sys/class/hwmon/hwmon*/pwm*`)** — Native kernel support (Dell SMM, ThinkPad hwmon, Asus EC/WMI, MSI EC, etc.).
2. **ThinkPad ACPI (`/proc/acpi/ibm/fan`)** — Direct discrete level (`0..7`, `full-speed`, `auto`) control on IBM/Lenovo ThinkPads.
3. **NBFC-Linux (`nbfc`)** — Embedded Controller register control with automatic DMI (`sys_vendor` + `product_name`) profile matching.
4. **ACPI Platform Profiles (`/sys/firmware/acpi/platform_profile`)** — Universal fallback (`low-power` / `quiet` / `balanced` / `performance`) on modern laptops where firmware locks direct PWM writes.

## Features

- **Multi-backend auto-discovery** with manual override and live diagnostics.
- **Interactive Fan Curve Editor** with piecewise-linear interpolation, presets (`Silent`, `Balanced`, `Performance`, `Full Speed`), and hysteresis to prevent fan hunting.
- **Unprivileged GUI + Privileged Daemon**: `unifan-daemon` runs via `systemd` and exposes a Unix socket (`/run/unifan/unifan.sock`), safely restoring automatic BIOS fan control on shutdown or crash.
- **Real-time Telemetry**: CPU %, CPU/GPU temperatures, RAM usage, and live fan RPM readouts.
- **Distro-agnostic Installer**: Auto-detects `apt-get`, `dnf`, `pacman`, `zypper`, and `apk`.

---

## Step-by-Step Setup Procedure

### Step 1: Clone the Repository
```bash
git clone https://github.com/Susilganth/unifan.git
cd unifan
```
*(Requires Git 2.29+ because this repository uses the `sha256` object format.)*

### Step 2: Run the Automated Installer (Recommended)
Make the installer executable and run it as your normal user (it will prompt for `sudo` when installing system packages and the `systemd` service):
```bash
chmod +x install.sh
./install.sh
```
What `install.sh` does automatically:
1. Detects your package manager (`apt-get`, `dnf`, `pacman`, `zypper`, or `apk`) and installs `python3`, `python3-venv`, `tkinter`, and `lm-sensors`.
2. Creates a dedicated virtual environment at `/opt/unifan/venv` and installs `unifan` (`customtkinter`, `psutil`).
3. Symlinks `unifan` and `unifan-ctl` into `/usr/local/bin/`.
4. Installs and starts the `unifan.service` `systemd` daemon and Polkit policy (`org.unifan.policy`).
5. Installs the desktop application entry (`unifan.desktop`).

### Step 3: Manual Setup (Optional / If Not Using `systemd`)
If you prefer installing into a local virtual environment without `install.sh`:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -e .
```
Note: Without `unifan.service` running as root, sysfs/proc fan writes require running `unifan-daemon` or `unifan-ctl` with `sudo`.

### Step 4: Detect Hardware Sensors
Run `sensors-detect` once so Linux loads any available `hwmon` kernel modules for your motherboard/EC:
```bash
sudo sensors-detect --auto
```

### Step 5: Verify Backends & Daemon Status
Check that the background daemon is active and see which fan backend UniFan selected:
```bash
sudo systemctl status unifan.service
unifan-ctl status
```

### Step 6: Launch the GUI or Use the CLI
Launch the graphical interface **as your normal user** (do **not** use `sudo`):
```bash
unifan
```

Or control fans from the terminal:
```bash
unifan-ctl status
unifan-ctl set 70
unifan-ctl auto
unifan-ctl profile performance
```

### Step 7: Optional — Setup NBFC-Linux (If `hwmon` / `thinkpad_acpi` Is Not Available)
If your laptop only exposes `platform_profile` (or no writable PWM nodes), install `nbfc-linux` from your distro/AUR or GitHub releases, start `nbfc_service`, and then open **Backends & Setup -> Auto-Match DMI -> Apply Model** in the UniFan GUI.

---

## Common Errors & Solutions

### 1. `Read-only (needs daemon/root)` or `PermissionError` when changing fan speed
- **Cause:** The GUI or `unifan-ctl` is running in local mode because `unifan.service` is stopped, and normal users cannot write to `/sys/class/hwmon/` or `/proc/acpi/ibm/fan`.
- **Solution:** Start and enable the background daemon:
  ```bash
  sudo systemctl enable --now unifan.service
  ```
  Verify the socket exists:
  ```bash
  ls -l /run/unifan/unifan.sock
  ```

### 2. `No controllable fans detected` (or only `platform_profile` is shown)
- **Cause:** Your laptop's Embedded Controller (EC) does not expose a writable `hwmon` PWM interface in the kernel, or the required kernel module is not loaded.
- **Solution:**
  1. Run `sudo sensors-detect --auto` and reboot or load the suggested module.
  2. **Dell laptops:** Try loading `sudo modprobe dell-smm-hwmon restricted=0 force=1` (use with caution).
  3. **ThinkPad laptops:** See Error #3 below.
  4. **Other laptops (HP, Acer, MSI, Asus, etc.):** Install `nbfc-linux` and enable `nbfc_service`, then select your model in UniFan's **Backends & Setup** tab.
  5. If your firmware completely locks EC/PWM control, use UniFan's **Firmware Profile** dropdown (`low-power` / `balanced` / `performance`) powered by ACPI `platform_profile`.

### 3. ThinkPad: `/proc/acpi/ibm/fan` exists, but manual speed changes are ignored or fail
- **Cause:** The `thinkpad_acpi` kernel module blocks manual fan writes unless `fan_control=1` is enabled.
- **Solution:**
  ```bash
  echo "options thinkpad_acpi fan_control=1" | sudo tee /etc/modprobe.d/thinkpad_acpi.conf
  sudo modprobe -r thinkpad_acpi && sudo modprobe thinkpad_acpi
  sudo systemctl restart unifan.service
  ```

### 4. `ModuleNotFoundError: No module named 'tkinter'` (or `_tkinter`)
- **Cause:** Python was installed without its Tk GUI bindings.
- **Solution:** Install the Tkinter package for your distro:
  - **Debian / Ubuntu / Pop!_OS / Mint:** `sudo apt-get install -y python3-tk`
  - **Fedora / RHEL:** `sudo dnf install -y python3-tkinter`
  - **Arch / Manjaro / EndeavourOS:** `sudo pacman -S --needed tk`
  - **openSUSE:** `sudo zypper install -y python3-tk`
  - **Alpine:** `sudo apk add py3-tkinter`

### 5. `TclError: no display name and no $DISPLAY environment variable`
- **Cause:** You ran `sudo unifan` on Wayland/X11, or ran `unifan` inside a headless SSH session without X11 forwarding.
- **Solution:** Always run `unifan` as your regular desktop user (`unifan`), never with `sudo`. Root privileges are handled safely by `unifan.service`.

### 6. `unifan.service` fails to start
- **Cause:** Missing Python dependencies in `/opt/unifan/venv` or a syntax/environment issue.
- **Solution:** Inspect the daemon logs:
  ```bash
  journalctl -u unifan.service -n 50 --no-pager
  ```
  If `/opt/unifan/venv` is incomplete, re-run `./install.sh` from the repository directory.

### 7. `fatal: the receiving end does not support this repository's hash algorithm` (Git)
- **Cause:** This repository uses Git's `sha256` object format. Older Git clients (< 2.29) or a local `sha1` repo pushing to a `sha256` remote will hit this error.
- **Solution:** Upgrade Git to 2.29+ and clone with `git clone https://github.com/Susilganth/unifan.git`, or initialize new local repos with `git init --object-format=sha256`.

---

## Uninstall

```bash
sudo systemctl disable --now unifan.service
sudo rm -f /etc/systemd/system/unifan.service
sudo rm -f /usr/share/polkit-1/actions/org.unifan.policy
sudo rm -f /usr/share/applications/unifan.desktop
sudo rm -f /usr/local/bin/unifan /usr/local/bin/unifan-ctl
sudo rm -rf /opt/unifan
sudo systemctl daemon-reload
```

---

## Acknowledgments

Inspired by [ROHANSHAJ/LaptopFanControl-with-NBFC-for-linux](https://github.com/ROHANSHAJ/LaptopFanControl-with-NBFC-for-linux), extended into a generalized, distro-agnostic, multi-backend fan control solution for Linux laptops.

