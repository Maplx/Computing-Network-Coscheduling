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


def print_results_table(results: list, test_cycles: list) -> None:
    """Pretty-print analysis results."""
    print("\n" + "="*85)
    print(f"{'GCL Cycle (ms)':<15} {'Chain':<25} {'Reaction (ms)':<15} {'Data Age (ms)':<15} {'Used Pairs':<12}")
    print("-" * 85)
    
    for cycle_idx, cycle_ms in enumerate(test_cycles):
        # Results are ordered by cycle, then by chain
        cycle_results = results[cycle_idx * 2 : (cycle_idx + 1) * 2]
        for r in cycle_results:
            print(f"{cycle_ms:<15.1f} {r.chain:<25} {r.worst_reaction_ms:<15.3f} {r.worst_age_ms:<15.3f} {r.used_pairs:<12}")
    
    print("="*85)
    print("\nMetrics Legend:")
    print(" - Reaction latency: Time from START of previous producer to FINISH of consumer")
    print(" - Data age: Time from START of current producer to FINISH of consumer")
    print(" - Used pairs: Number of successful producer-consumer matches")
