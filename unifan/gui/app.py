"""CustomTkinter desktop GUI for UniFan."""

from __future__ import annotations

import tkinter as tk
from typing import Dict, List, Optional

import customtkinter as ctk

from ..backends import NbfcBackend
from ..client import UniFanClient
from ..curve import PRESET_CURVES, FanCurve
from ..distro import detect_distro
from ..telemetry import get_laptop_identity
from .curve_canvas import FanCurveCanvas


class UniFanApp(ctk.CTk):
    """Main UniFan GUI window."""

    def __init__(self, client: Optional[UniFanClient] = None) -> None:
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.client = client or UniFanClient()
        self.title("UniFan — Universal Linux Fan Control")
        self.geometry("940x640")
        self.minsize(820, 560)

        self._identity = get_laptop_identity()
        self._distro = detect_distro()
        self._current_curve = FanCurve()
        self._manual_slider_dragging = False
        self._fan_rows: List[ctk.CTkLabel] = []

        self._build_layout()
        self._refresh_status()
        self.after(2000, self._poll_loop)

    def _build_layout(self) -> None:
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # Sidebar
        sidebar = ctk.CTkFrame(self, width=210, corner_radius=0)
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_rowconfigure(6, weight=1)

        ctk.CTkLabel(
            sidebar,
            text="UniFan",
            font=ctk.CTkFont(size=22, weight="bold"),
        ).grid(row=0, column=0, padx=20, pady=(20, 2), sticky="w")

        model_name = " ".join(
            v for k, v in self._identity.items() if k in ("sys_vendor", "product_name")
        ) or "Linux Laptop"
        ctk.CTkLabel(
            sidebar,
            text=model_name,
            font=ctk.CTkFont(size=11),
            text_color="#9ca3af",
            wraplength=175,
            justify="left",
        ).grid(row=1, column=0, padx=20, pady=(0, 16), sticky="w")

        self.nav_buttons: Dict[str, ctk.CTkButton] = {}
        for idx, (key, label) in enumerate(
            [
                ("dashboard", "Dashboard"),
                ("curve", "Fan Curve"),
                ("backends", "Backends & Setup"),
            ],
            start=2,
        ):
            btn = ctk.CTkButton(
                sidebar,
                text=label,
                anchor="w",
                fg_color="transparent",
                hover_color="#2d3340",
                command=lambda k=key: self._show_tab(k),
            )
            btn.grid(row=idx, column=0, padx=12, pady=4, sticky="ew")
            self.nav_buttons[key] = btn

        self.daemon_badge = ctk.CTkLabel(
            sidebar,
            text="Daemon: checking...",
            font=ctk.CTkFont(size=11),
            text_color="#9ca3af",
        )
        self.daemon_badge.grid(row=7, column=0, padx=20, pady=(8, 4), sticky="w")

        self.backend_badge = ctk.CTkLabel(
            sidebar,
            text="Backend: detecting...",
            font=ctk.CTkFont(size=11),
            text_color="#9ca3af",
        )
        self.backend_badge.grid(row=8, column=0, padx=20, pady=(0, 16), sticky="w")

        # Content container
        self.content = ctk.CTkFrame(self, fg_color="transparent")
        self.content.grid(row=0, column=1, sticky="nsew", padx=16, pady=16)
        self.content.grid_columnconfigure(0, weight=1)
        self.content.grid_rowconfigure(0, weight=1)

        self.tabs: Dict[str, ctk.CTkFrame] = {
            "dashboard": self._build_dashboard_tab(),
            "curve": self._build_curve_tab(),
            "backends": self._build_backends_tab(),
        }
        self._show_tab("dashboard")

    def _show_tab(self, name: str) -> None:
        for key, frame in self.tabs.items():
            if key == name:
                frame.grid(row=0, column=0, sticky="nsew")
                self.nav_buttons[key].configure(fg_color="#2563eb")
            else:
                frame.grid_forget()
                self.nav_buttons[key].configure(fg_color="transparent")

    def _build_dashboard_tab(self) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(self.content, fg_color="transparent")
        frame.grid_columnconfigure((0, 1, 2, 3), weight=1)

        # Metric cards
        self.card_cpu = self._metric_card(frame, 0, "CPU", "-- %")
        self.card_temp = self._metric_card(frame, 1, "Max Temp", "-- °C")
        self.card_ram = self._metric_card(frame, 2, "RAM", "-- %")
        self.card_gpu = self._metric_card(frame, 3, "GPU", "N/A")

        # Control panel
        ctrl = ctk.CTkFrame(frame)
        ctrl.grid(row=1, column=0, columnspan=4, sticky="ew", pady=(14, 10))
        ctrl.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(ctrl, text="Fan Control Mode", font=ctk.CTkFont(size=15, weight="bold")).grid(
            row=0, column=0, padx=16, pady=(12, 8), sticky="w"
        )

        self.mode_seg = ctk.CTkSegmentedButton(
            ctrl,
            values=["Auto", "Manual", "Curve"],
            command=self._on_mode_change,
        )
        self.mode_seg.set("Auto")
        self.mode_seg.grid(row=0, column=1, padx=16, pady=(12, 8), sticky="e")

        ctk.CTkLabel(ctrl, text="Manual Speed:").grid(row=1, column=0, padx=16, pady=8, sticky="w")
        slider_box = ctk.CTkFrame(ctrl, fg_color="transparent")
        slider_box.grid(row=1, column=1, padx=16, pady=8, sticky="ew")
        slider_box.grid_columnconfigure(0, weight=1)

        self.speed_slider = ctk.CTkSlider(
            slider_box,
            from_=0,
            to=100,
            number_of_steps=100,
            command=self._on_slider_move,
        )
        self.speed_slider.set(50)
        self.speed_slider.grid(row=0, column=0, sticky="ew", padx=(0, 10))
        self.speed_slider.bind("<ButtonRelease-1>", self._on_slider_release)

        self.speed_value_lbl = ctk.CTkLabel(slider_box, text="50%", width=48)
        self.speed_value_lbl.grid(row=0, column=1)

        # Platform profile row
        ctk.CTkLabel(ctrl, text="Firmware Profile:").grid(row=2, column=0, padx=16, pady=(4, 14), sticky="w")
        self.profile_menu = ctk.CTkOptionMenu(
            ctrl,
            values=["Not supported"],
            command=self._on_profile_select,
        )
        self.profile_menu.grid(row=2, column=1, padx=16, pady=(4, 14), sticky="e")

        # Fans list
        self.fans_frame = ctk.CTkFrame(frame)
        self.fans_frame.grid(row=2, column=0, columnspan=4, sticky="nsew", pady=(4, 0))
        frame.grid_rowconfigure(2, weight=1)
        ctk.CTkLabel(
            self.fans_frame,
            text="Detected Fans",
            font=ctk.CTkFont(size=15, weight="bold"),
        ).pack(anchor="w", padx=16, pady=(12, 6))

        self.fans_list_box = ctk.CTkScrollableFrame(self.fans_frame, fg_color="transparent")
        self.fans_list_box.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        self.status_banner = ctk.CTkLabel(
            frame,
            text="",
            text_color="#f59e0b",
            font=ctk.CTkFont(size=12),
        )
        self.status_banner.grid(row=3, column=0, columnspan=4, sticky="w", pady=(8, 0))

        return frame

    def _metric_card(self, parent: ctk.CTkFrame, col: int, title: str, initial: str) -> ctk.CTkLabel:
        card = ctk.CTkFrame(parent)
        card.grid(row=0, column=col, sticky="ew", padx=4)
        ctk.CTkLabel(card, text=title, font=ctk.CTkFont(size=12), text_color="#9ca3af").pack(
            anchor="w", padx=12, pady=(10, 2)
        )
        val_lbl = ctk.CTkLabel(card, text=initial, font=ctk.CTkFont(size=20, weight="bold"))
        val_lbl.pack(anchor="w", padx=12, pady=(0, 10))
        return val_lbl

    def _build_curve_tab(self) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(self.content, fg_color="transparent")
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(1, weight=1)

        top = ctk.CTkFrame(frame)
        top.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        ctk.CTkLabel(top, text="Presets:", font=ctk.CTkFont(size=13, weight="bold")).pack(
            side="left", padx=12, pady=10
        )
        for preset_name in PRESET_CURVES:
            ctk.CTkButton(
                top,
                text=preset_name,
                width=90,
                command=lambda n=preset_name: self._apply_preset(n),
            ).pack(side="left", padx=4, pady=10)

        self.curve_canvas = FanCurveCanvas(
            frame,
            curve=self._current_curve,
            on_change=lambda c: setattr(self, "_current_curve", c),
        )
        self.curve_canvas.grid(row=1, column=0, sticky="nsew")

        bottom = ctk.CTkFrame(frame)
        bottom.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        ctk.CTkLabel(
            bottom,
            text="Click to add point • Drag to move • Right-click to remove",
            text_color="#9ca3af",
            font=ctk.CTkFont(size=11),
        ).pack(side="left", padx=12, pady=10)

        ctk.CTkButton(
            bottom,
            text="Apply & Activate Curve",
            command=self._save_and_activate_curve,
        ).pack(side="right", padx=12, pady=10)

        return frame

    def _build_backends_tab(self) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(self.content, fg_color="transparent")
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(1, weight=1)

        info_box = ctk.CTkFrame(frame)
        info_box.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        ctk.CTkLabel(
            info_box,
            text=f"OS: {self._distro.pretty_name}  •  Package Manager: {self._distro.pkg_manager or 'unknown'}",
            font=ctk.CTkFont(size=13),
        ).pack(anchor="w", padx=14, pady=10)

        self.diag_box = ctk.CTkTextbox(frame, height=220)
        self.diag_box.grid(row=1, column=0, sticky="nsew", pady=(0, 10))

        # NBFC model selector
        nbfc_box = ctk.CTkFrame(frame)
        nbfc_box.grid(row=2, column=0, sticky="ew")
        ctk.CTkLabel(nbfc_box, text="NBFC Model Profile:").pack(side="left", padx=12, pady=10)
        self.nbfc_combo = ctk.CTkComboBox(nbfc_box, values=["(nbfc not installed)"], width=320)
        self.nbfc_combo.pack(side="left", padx=8, pady=10)
        ctk.CTkButton(nbfc_box, text="Auto-Match DMI", command=self._auto_match_nbfc).pack(
            side="left", padx=4, pady=10
        )
        ctk.CTkButton(nbfc_box, text="Apply Model", command=self._apply_nbfc_model).pack(
            side="left", padx=4, pady=10
        )

        self._populate_nbfc_models()
        return frame

    def _populate_nbfc_models(self) -> None:
        nbfc = NbfcBackend()
        if not nbfc.detect():
            return
        configs = nbfc.list_configs()
        if configs:
            self.nbfc_combo.configure(values=configs)
            best = nbfc.find_best_config(configs)
            if best:
                self.nbfc_combo.set(best)

    def _auto_match_nbfc(self) -> None:
        nbfc = NbfcBackend()
        best = nbfc.find_best_config()
        if best:
            self.nbfc_combo.set(best)
            self.status_banner.configure(text=f"Matched NBFC profile: {best}")
        else:
            self.status_banner.configure(text="No close NBFC match found for your DMI model.")

    def _apply_nbfc_model(self) -> None:
        model = self.nbfc_combo.get()
        resp = self.client.request({"cmd": "set_nbfc_model", "model": model})
        if resp.get("ok"):
            self.status_banner.configure(text=f"NBFC profile set to: {model}")
        else:
            self.status_banner.configure(text=f"Error: {resp.get('error')}")

    def _apply_preset(self, name: str) -> None:
        self._current_curve = FanCurve(name=name, points=list(PRESET_CURVES[name]))
        self.curve_canvas.set_curve(self._current_curve)

    def _save_and_activate_curve(self) -> None:
        resp = self.client.request({"cmd": "set_curve", "curve": self._current_curve.to_dict()})
        if resp.get("ok"):
            self.mode_seg.set("Curve")
            self.status_banner.configure(text=f"Activated fan curve: {self._current_curve.name}")
        else:
            self.status_banner.configure(text=f"Error: {resp.get('error')}")

    def _on_mode_change(self, value: str) -> None:
        if value == "Auto":
            resp = self.client.request({"cmd": "set_auto"})
        elif value == "Manual":
            resp = self.client.request({"cmd": "set_manual", "percent": self.speed_slider.get()})
        else:
            resp = self.client.request({"cmd": "set_curve", "curve": self._current_curve.to_dict()})
        if not resp.get("ok"):
            self.status_banner.configure(text=f"Control error: {resp.get('error')}")
        else:
            self.status_banner.configure(text="")

    def _on_slider_move(self, val: float) -> None:
        self._manual_slider_dragging = True
        self.speed_value_lbl.configure(text=f"{int(round(val))}%")

    def _on_slider_release(self, _event: tk.Event) -> None:
        self._manual_slider_dragging = False
        val = round(self.speed_slider.get(), 0)
        self.mode_seg.set("Manual")
        resp = self.client.request({"cmd": "set_manual", "percent": val})
        if not resp.get("ok"):
            self.status_banner.configure(text=f"Control error: {resp.get('error')}")

    def _on_profile_select(self, choice: str) -> None:
        if choice == "Not supported":
            return
        resp = self.client.request({"cmd": "set_platform_profile", "profile": choice})
        if not resp.get("ok"):
            self.status_banner.configure(text=f"Profile error: {resp.get('error')}")

    def _refresh_status(self) -> None:
        daemon_up = self.client.is_daemon_running()
        self.daemon_badge.configure(
            text="Daemon: connected" if daemon_up else "Daemon: local mode",
            text_color="#22c55e" if daemon_up else "#f59e0b",
        )

        resp = self.client.request({"cmd": "status"})
        if not resp.get("ok"):
            self.status_banner.configure(text=f"Status error: {resp.get('error')}")
            return

        telem = resp.get("telemetry", {})
        self.card_cpu.configure(text=f"{telem.get('cpu_percent', 0):.0f}%")
        max_t = telem.get("max_temp_c")
        self.card_temp.configure(text=f"{max_t:.0f} °C" if max_t is not None else "-- °C")
        self.card_ram.configure(text=f"{telem.get('ram_percent', 0):.0f}%")
        gpu_t = telem.get("gpu_temp_c")
        self.card_gpu.configure(text=f"{gpu_t:.0f} °C" if gpu_t is not None else "N/A")

        self.curve_canvas.set_current_temp(max_t)

        active_backend = resp.get("active_backend") or "none"
        self.backend_badge.configure(text=f"Backend: {active_backend}")

        choices = resp.get("platform_choices") or []
        current_prof = resp.get("platform_profile")
        if choices:
            self.profile_menu.configure(values=choices)
            if current_prof in choices:
                self.profile_menu.set(current_prof)

        # Update fans list
        for widget in self.fans_list_box.winfo_children():
            widget.destroy()
        fans = resp.get("fans", [])
        if not fans:
            ctk.CTkLabel(
                self.fans_list_box,
                text="No controllable fans detected. Check 'Backends & Setup' tab.",
                text_color="#9ca3af",
            ).pack(anchor="w", padx=6, pady=6)
        else:
            for f in fans:
                rpm_txt = f"{f['rpm']} RPM" if f.get("rpm") is not None else "-- RPM"
                pct_txt = f"{f['speed_percent']:.0f}%" if f.get("speed_percent") is not None else "--%"
                mode_txt = "Auto" if f.get("auto_mode") else "Manual"
                ctrl_txt = "Writable" if f.get("controllable") else "Read-only (needs daemon/root)"
                line = f"[{f['backend_name']}] {f['name']}  —  {rpm_txt}  |  {pct_txt}  |  {mode_txt}  ({ctrl_txt})"
                ctk.CTkLabel(self.fans_list_box, text=line, anchor="w").pack(
                    fill="x", padx=6, pady=3
                )

        # Update diagnostics text
        diags = resp.get("diagnostics", [])
        lines = []
        for d in diags:
            lines.append(
                f"{'*' if d['active'] else ' '} {d['name']:<18} detected={d['detected']}  "
                f"writable={d['writable']}  fans={d['fan_count']}  caps={','.join(d['capabilities'])}"
            )
        self.diag_box.configure(state="normal")
        self.diag_box.delete("1.0", "end")
        self.diag_box.insert("1.0", "\n".join(lines))
        self.diag_box.configure(state="disabled")

    def _poll_loop(self) -> None:
        self.client.tick_local_curve()
        self._refresh_status()
        self.after(2000, self._poll_loop)


def launch_gui() -> None:
    app = UniFanApp()
    app.mainloop()
