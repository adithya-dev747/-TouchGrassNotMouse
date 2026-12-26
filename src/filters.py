"""Signal smoothing, deadzone, and precision trackpad-style velocity curves."""

from __future__ import annotations

import math
from typing import Optional, Tuple


class OneEuroFilter:
    """Adaptive low-pass filter (Casiez et al., CHI 2012)."""

    def __init__(
        self,
        min_cutoff: float = 1.5,
        beta: float = 0.35,
        d_cutoff: float = 1.0,
    ) -> None:
        self.min_cutoff = float(min_cutoff)
        self.beta = float(beta)
        self.d_cutoff = float(d_cutoff)
        self._x_prev: Optional[float] = None
        self._dx_prev: float = 0.0
        self._t_prev: Optional[float] = None

    @staticmethod
    def _alpha(cutoff: float, dt: float) -> float:
        tau = 1.0 / (2.0 * math.pi * max(cutoff, 1e-6))
        return 1.0 / (1.0 + tau / max(dt, 1e-6))

    def reset(self) -> None:
        self._x_prev = None
        self._dx_prev = 0.0
        self._t_prev = None

    def filter(self, x: float, t: float) -> float:
        if self._x_prev is None or self._t_prev is None:
            self._x_prev = x
            self._dx_prev = 0.0
            self._t_prev = t
            return x

        dt = max(t - self._t_prev, 1e-4)
        self._t_prev = t

        dx = (x - self._x_prev) / dt
        a_d = self._alpha(self.d_cutoff, dt)
        dx_hat = a_d * dx + (1.0 - a_d) * self._dx_prev
        self._dx_prev = dx_hat

        cutoff = self.min_cutoff + self.beta * abs(dx_hat)
        a = self._alpha(cutoff, dt)
        x_hat = a * x + (1.0 - a) * self._x_prev
        self._x_prev = x_hat
        return x_hat


class Point2DFilter:
    """2D One Euro Filter."""

    def __init__(
        self,
        min_cutoff: float = 1.5,
        beta: float = 0.35,
        d_cutoff: float = 1.0,
    ) -> None:
        self.fx = OneEuroFilter(min_cutoff, beta, d_cutoff)
        self.fy = OneEuroFilter(min_cutoff, beta, d_cutoff)
        self._last_out: Optional[Tuple[float, float]] = None

    def reset(self) -> None:
        self.fx.reset()
        self.fy.reset()
        self._last_out = None

    def update(self, x: float, y: float, t: float) -> Tuple[float, float]:
        sx = self.fx.filter(x, t)
        sy = self.fy.filter(y, t)
        self._last_out = (sx, sy)
        return sx, sy


def apply_deadzone_and_accel(
    dx: float,
    dy: float,
    deadzone: float,
    sensitivity: float,
    accel_power: float = 1.3,
    dt: float = 0.033,
) -> Tuple[float, float]:
    """Convert normalized delta into floating-point pixel delta using a true trackpad curve.

    Unlike naive pow(delta, p) which crushes small movements, this keeps a crisp
    linear base gain for effortless micro-aiming and smoothly boosts speed for
    fast wrist flicks across the screen.
    """
    mag = math.hypot(dx, dy)
    if mag <= deadzone:
        return 0.0, 0.0

    # Smoothly subtract deadzone so cursor never jumps when starting to move
    eff = mag - deadzone
    # Speed in normalized screen units per second
    speed = eff / max(dt, 0.008)
    # Trackpad acceleration multiplier: 1.0x at slow aim, smoothly up to 2.6x on fast flicks
    boost = 1.0 + min(1.6, (speed / 0.40) ** max(accel_power, 1.0))

    scale = (eff / mag) * sensitivity * boost
    return dx * scale, dy * scale
