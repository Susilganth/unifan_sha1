"""Fan curve interpolation, presets, and hysteresis controller."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

CurvePoint = Tuple[float, float]  # (temperature_c, speed_percent)


PRESET_CURVES: Dict[str, List[CurvePoint]] = {
    "Silent": [(35, 0), (50, 20), (65, 40), (78, 65), (90, 95)],
    "Balanced": [(35, 15), (48, 30), (62, 50), (75, 75), (88, 100)],
    "Performance": [(30, 30), (45, 50), (60, 70), (72, 90), (82, 100)],
    "Full Speed": [(0, 100), (100, 100)],
}


@dataclass
class FanCurve:
    """Piecewise-linear temperature-to-fan-speed curve."""

    name: str = "Balanced"
    points: List[CurvePoint] = field(default_factory=lambda: list(PRESET_CURVES["Balanced"]))
    hysteresis_c: float = 3.0

    def normalized_points(self) -> List[CurvePoint]:
        """Return points sorted by temperature and clamped to valid ranges."""
        if not self.points:
            return [(30.0, 30.0), (85.0, 100.0)]
        cleaned = [
            (max(0.0, min(115.0, float(t))), max(0.0, min(100.0, float(s))))
            for t, s in self.points
        ]
        cleaned.sort(key=lambda p: p[0])
        return cleaned

    def evaluate(self, temp_c: float) -> float:
        """Interpolate fan speed percentage for a given temperature."""
        pts = self.normalized_points()
        if temp_c <= pts[0][0]:
            return round(pts[0][1], 1)
        if temp_c >= pts[-1][0]:
            return round(pts[-1][1], 1)

        for i in range(len(pts) - 1):
            t0, s0 = pts[i]
            t1, s1 = pts[i + 1]
            if t0 <= temp_c <= t1:
                if t1 == t0:
                    return round(s1, 1)
                ratio = (temp_c - t0) / (t1 - t0)
                return round(s0 + ratio * (s1 - s0), 1)
        return round(pts[-1][1], 1)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "points": [[t, s] for t, s in self.normalized_points()],
            "hysteresis_c": self.hysteresis_c,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "FanCurve":
        pts = [(float(p[0]), float(p[1])) for p in data.get("points", PRESET_CURVES["Balanced"])]
        return cls(
            name=str(data.get("name", "Custom")),
            points=pts,
            hysteresis_c=float(data.get("hysteresis_c", 3.0)),
        )


class CurveController:
    """Applies a FanCurve with hysteresis to prevent rapid fan speed oscillation."""

    def __init__(self, curve: Optional[FanCurve] = None) -> None:
        self.curve = curve or FanCurve()
        self._last_applied_temp: Optional[float] = None
        self._last_applied_speed: Optional[float] = None

    def reset(self) -> None:
        self._last_applied_temp = None
        self._last_applied_speed = None

    def next_speed(self, current_temp_c: float) -> Optional[float]:
        """Return new fan speed if temperature moved beyond hysteresis, else None."""
        target_speed = self.curve.evaluate(current_temp_c)

        if self._last_applied_temp is None or self._last_applied_speed is None:
            self._last_applied_temp = current_temp_c
            self._last_applied_speed = target_speed
            return target_speed

        # Always ramp UP immediately if temperature rises; apply hysteresis on cooldown
        if current_temp_c > self._last_applied_temp:
            if abs(target_speed - self._last_applied_speed) >= 1.0:
                self._last_applied_temp = current_temp_c
                self._last_applied_speed = target_speed
                return target_speed
            return None

        drop = self._last_applied_temp - current_temp_c
        if drop >= self.curve.hysteresis_c:
            self._last_applied_temp = current_temp_c
            self._last_applied_speed = target_speed
            return target_speed

        return None
