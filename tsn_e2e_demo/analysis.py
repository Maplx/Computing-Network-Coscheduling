"""Analysis utilities for TSN E2E demo."""

from __future__ import annotations
from math import gcd
from functools import reduce


def lcm(a: float, b: float) -> float:
    """Calculate LCM of two floating-point numbers."""
    return abs(a * b) / gcd(int(a * 1000), int(b * 1000)) * 1000


def calculate_hyperperiod(task_periods: list[float]) -> float:
    """Calculate hyperperiod as LCM of all task periods."""
    return reduce(lcm, task_periods)
