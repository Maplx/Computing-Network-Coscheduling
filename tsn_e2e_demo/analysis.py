"""Analysis utilities for TSN E2E demo."""

from __future__ import annotations
from math import gcd
from functools import reduce
from dataclasses import dataclass
from typing import Dict, List, Any


def lcm(a: float, b: float) -> float:
    """Calculate LCM of two floating-point numbers."""
    return abs(a * b) / gcd(int(a * 1000), int(b * 1000)) * 1000


def calculate_hyperperiod(task_periods: list[float]) -> float:
    """Calculate hyperperiod as LCM of all task periods."""
    return reduce(lcm, task_periods)


def print_results_table(results: list, test_cycles: list | None = None) -> None:
    """Pretty-print analysis results as ChainMetrics.

    If `results` contains ChainMetrics-like objects (has attributes
    `chain`, `worst_reaction_ms`, `worst_age_ms`, `used_pairs`) they
    will be printed directly. `test_cycles` is optional and ignored in
    the simple demo printing (kept for backward compatibility).
    """
    print("\n" + "="*85)
    print(f"{'Chain':<25} {'Reaction (ms)':<15} {'Data Age (ms)':<15} {'Used Pairs':<12}")
    print("-" * 85)

    for r in results:
        # Support both dataclass ChainMetrics and plain dicts
        if hasattr(r, 'chain'):
            chain_name = r.chain
            reaction = getattr(r, 'worst_reaction_ms', 0.0)
            age = getattr(r, 'worst_age_ms', 0.0)
            used = getattr(r, 'used_pairs', 0)
        elif isinstance(r, dict):
            chain_name = r.get('chain', '')
            reaction = r.get('worst_reaction_ms', 0.0)
            age = r.get('worst_age_ms', 0.0)
            used = r.get('used_pairs', 0)
        else:
            # Fallback: try attribute access
            chain_name = getattr(r, 'name', str(r))
            reaction = getattr(r, 'reaction', 0.0)
            age = getattr(r, 'age', 0.0)
            used = getattr(r, 'used', 0)

        print(f"{chain_name:<25} {reaction:<15.3f} {age:<15.3f} {used:<12}")

    print("="*85)
    print("\nMetrics Legend:")
    print(" - Reaction latency: finish(consumer) - start(previous producer)")
    print(" - Data age: finish(consumer) - start(current producer)")
    print(" - Used pairs: Number of successful producer->consumer matches")


@dataclass
class ChainMetrics:
    """Simple container for per-chain metrics used by print_results_table.

    Fields:
      - chain: chain name
      - worst_reaction_ms: worst-case reaction latency as defined (finish(t3) - start(prev producer))
      - worst_age_ms: worst-case data age (finish(t3) - start(current producer))
      - used_pairs: number of matched producer->consumer triplets
    """
    chain: str
    worst_reaction_ms: float
    worst_age_ms: float
    used_pairs: int


def compute_chain_metrics(
    chains: List[Any],
    chain_triplets: Dict[str, List[Dict[str, Any]]],
    jobs_by_task: Dict[str, List[Any]],
) -> List[ChainMetrics]:
    """Compute per-chain worst-case data age and reaction latency from job-level triplets.

    Args:
        chains: list of ChainSpec-like objects (must have .name and .tasks[0] for original producer)
        chain_triplets: output of analyze_chain_instances() mapping chain name -> list of triplet dicts
        jobs_by_task: mapping task name -> list of Job objects (to look up previous producer start times)

    Returns:
        List of ChainMetrics in the same order as `chains`.

    Notes:
      - Data age for a triplet = t3_finish_ms - t1_start_ms (current producer)
      - Reaction latency for a triplet = t3_finish_ms - t1_start_ms_prev (previous producer)
        where t1_start_ms_prev is taken from jobs_by_task for t1_idx - 1 when available.
      - If a triplet has no previous producer (t1_idx == 0) it is ignored for reaction calculation.
    """
    results: List[ChainMetrics] = []

    for chain in chains:
        triplets = chain_triplets.get(chain.name, [])
        producer_task = chain.tasks[0] if hasattr(chain, "tasks") and chain.tasks else None

        worst_age = 0.0
        worst_reaction = 0.0
        used_pairs = 0

        for trip in triplets:
            # trip dict contains keys produced by analyze_chain_instances
            t3_finish = float(trip.get("t3_finish_ms", 0.0))
            t1_start = float(trip.get("t1_start_ms", 0.0))

            # Data age = finish(t3) - start(current producer t1)
            age = t3_finish - t1_start
            if age > worst_age:
                worst_age = age

            # Reaction = finish(t3) - start(previous producer t1_prev)
            t1_idx = int(trip.get("t1_idx", -1))
            prev_idx = t1_idx - 1
            if producer_task is not None and prev_idx >= 0:
                prod_jobs = jobs_by_task.get(producer_task, [])
                if prev_idx < len(prod_jobs):
                    prev_start = float(prod_jobs[prev_idx].start_ms)
                    reaction = t3_finish - prev_start
                    if reaction > worst_reaction:
                        worst_reaction = reaction

            used_pairs += 1

        results.append(
            ChainMetrics(
                chain=chain.name,
                worst_reaction_ms=worst_reaction,
                worst_age_ms=worst_age,
                used_pairs=used_pairs,
            )
        )

    return results
