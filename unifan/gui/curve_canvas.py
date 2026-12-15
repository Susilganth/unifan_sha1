"""Interactive Tkinter Canvas fan curve editor."""

from __future__ import annotations

import tkinter as tk
from typing import Callable, List, Optional

from ..curve import CurvePoint, FanCurve


class FanCurveCanvas(tk.Canvas):
    """Interactive 2D temperature-vs-fan-speed curve editor."""

    TEMP_MIN = 20.0
    TEMP_MAX = 100.0
    PAD_L = 46
    PAD_R = 20
    PAD_T = 18
    PAD_B = 34

    def __init__(
        self,
        master: tk.Misc,
        curve: FanCurve,
        on_change: Optional[Callable[[FanCurve], None]] = None,
        **kwargs,
    ) -> None:
        super().__init__(
            master,
            bg="#1a1d24",
            highlightthickness=0,
            height=260,
            **kwargs,
        )
        self.curve = curve
        self.on_change = on_change
        self.current_temp: Optional[float] = None
        self._drag_idx: Optional[int] = None

        self.bind("<Configure>", lambda _e: self.redraw())
        self.bind("<Button-1>", self._on_left_down)
        self.bind("<B1-Motion>", self._on_left_drag)
        self.bind("<ButtonRelease-1>", self._on_left_up)
        self.bind("<Button-3>", self._on_right_click)

    def set_curve(self, curve: FanCurve) -> None:
        self.curve = curve
        self.redraw()

    def set_current_temp(self, temp_c: Optional[float]) -> None:
        self.current_temp = temp_c
        self.redraw()

    def _plot_bounds(self) -> tuple[float, float, float, float]:
        w = max(self.winfo_width(), 320)
        h = max(self.winfo_height(), 200)
        return self.PAD_L, self.PAD_T, w - self.PAD_R, h - self.PAD_B

    def _to_xy(self, temp_c: float, speed_pct: float) -> tuple[float, float]:
        x0, y0, x1, y1 = self._plot_bounds()
        tx = (temp_c - self.TEMP_MIN) / (self.TEMP_MAX - self.TEMP_MIN)
        sy = speed_pct / 100.0
        return x0 + tx * (x1 - x0), y1 - sy * (y1 - y0)

    def _from_xy(self, x: float, y: float) -> CurvePoint:
        x0, y0, x1, y1 = self._plot_bounds()
        tx = (x - x0) / max(1.0, (x1 - x0))
        sy = (y1 - y) / max(1.0, (y1 - y0))
        temp = round(max(self.TEMP_MIN, min(self.TEMP_MAX, self.TEMP_MIN + tx * (self.TEMP_MAX - self.TEMP_MIN))), 0)
        speed = round(max(0.0, min(100.0, sy * 100.0)), 0)
        return (temp, speed)

    def redraw(self) -> None:
        self.delete("all")
        x0, y0, x1, y1 = self._plot_bounds()

        # Grid lines
        for spd in (0, 25, 50, 75, 100):
            _, py = self._to_xy(self.TEMP_MIN, spd)
            self.create_line(x0, py, x1, py, fill="#2b303b", dash=(2, 3))
            self.create_text(x0 - 8, py, text=f"{spd}%", fill="#8c96a8", anchor="e", font=("Segoe UI", 8))

        for temp in range(20, 101, 10):
            px, _ = self._to_xy(temp, 0)
            self.create_line(px, y0, px, y1, fill="#2b303b", dash=(2, 3))
            self.create_text(px, y1 + 14, text=f"{temp}°C", fill="#8c96a8", anchor="n", font=("Segoe UI", 8))

        # Axes
        self.create_rectangle(x0, y0, x1, y1, outline="#3d4452")

        # Live temperature vertical marker
        if self.current_temp is not None:
            tx = max(self.TEMP_MIN, min(self.TEMP_MAX, self.current_temp))
            cx, _ = self._to_xy(tx, 0)
            self.create_line(cx, y0, cx, y1, fill="#f59e0b", width=2, dash=(4, 2))
            self.create_text(cx + 4, y0 + 10, text=f"{self.current_temp:.0f}°C", fill="#f59e0b", anchor="w", font=("Segoe UI", 8, "bold"))

        pts = self.curve.normalized_points()
        if not pts:
            return

        # Curve polyline (extended flat to bounds)
        coords: List[float] = []
        fx, fy = self._to_xy(self.TEMP_MIN, pts[0][1])
        coords.extend([fx, fy])
        for t, s in pts:
            px, py = self._to_xy(t, s)
            coords.extend([px, py])
        lx, ly = self._to_xy(self.TEMP_MAX, pts[-1][1])
        coords.extend([lx, ly])
        self.create_line(*coords, fill="#3b82f6", width=2.5, smooth=False)

        # Control points
        for t, s in pts:
            px, py = self._to_xy(t, s)
            self.create_oval(px - 6, py - 6, px + 6, py + 6, fill="#60a5fa", outline="#ffffff", width=1.5)

    def _hit_test(self, x: float, y: float) -> Optional[int]:
        pts = self.curve.normalized_points()
        for idx, (t, s) in enumerate(pts):
            px, py = self._to_xy(t, s)
            if (x - px) ** 2 + (y - py) ** 2 <= 12**2:
                return idx
        return None

    def _on_left_down(self, event: tk.Event) -> None:
        idx = self._hit_test(event.x, event.y)
        if idx is not None:
            self._drag_idx = idx
            return
        # Add new point
        new_pt = self._from_xy(event.x, event.y)
        pts = self.curve.normalized_points()
        pts.append(new_pt)
        pts.sort(key=lambda p: p[0])
        self.curve.points = pts
        self._drag_idx = pts.index(new_pt)
        self.redraw()
        if self.on_change:
            self.on_change(self.curve)

    def _on_left_drag(self, event: tk.Event) -> None:
        if self._drag_idx is None:
            return
        pts = self.curve.normalized_points()
        if 0 <= self._drag_idx < len(pts):
            pts[self._drag_idx] = self._from_xy(event.x, event.y)
            self.curve.points = pts
            self.redraw()

    def _on_left_up(self, _event: tk.Event) -> None:
        if self._drag_idx is not None:
            self._drag_idx = None
            self.curve.points = self.curve.normalized_points()
            self.redraw()
            if self.on_change:
                self.on_change(self.curve)

    def _on_right_click(self, event: tk.Event) -> None:
        pts = self.curve.normalized_points()
        if len(pts) <= 2:
            return
        idx = self._hit_test(event.x, event.y)
        if idx is not None:
            pts.pop(idx)
            self.curve.points = pts
            self.redraw()
            if self.on_change:
                self.on_change(self.curve)
