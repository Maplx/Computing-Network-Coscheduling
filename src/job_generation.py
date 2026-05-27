"""Periodic-job generation over the hyperperiod."""

from __future__ import annotations

from functools import reduce
from math import gcd
from typing import Dict, Iterable, List

from .models import Job, Task


_SCALE = 1000  # scale ms to integer microseconds for exact LCM


def _lcm_int(a: int, b: int) -> int:
    return abs(a * b) // gcd(a, b) if a and b else 0


def hyperperiod_ms(tasks: Iterable[Task]) -> float:
    """Return LCM of all task periods (in milliseconds).

    Periods are scaled by 1000 to handle one-decimal fractional ms exactly.
    """
    scaled = [int(round(t.period_ms * _SCALE)) for t in tasks]
    if not scaled:
        return 0.0
    hp = reduce(_lcm_int, scaled)
    return hp / _SCALE


def generate_jobs(tasks: Iterable[Task], horizon_ms: float) -> Dict[str, Job]:
    """Generate one Job per (task, instance) within [0, horizon_ms).

    Jobs are released at offset 0 (no per-task phase in Layer 1) plus k*period.
    Absolute deadline = release + relative deadline.
    """
    jobs: Dict[str, Job] = {}
    for task in tasks:
        k = 0
        while True:
            release = k * task.period_ms
            if release >= horizon_ms:
                break
            job_id = f"{task.name}_{k}"
            jobs[job_id] = Job(
                job_id=job_id,
                task=task.name,
                instance_idx=k,
                release_ms=release,
                deadline_ms=release + task.deadline_ms,
                bcet_ms=task.bcet_ms,
                wcet_ms=task.wcet_ms,
                ecu=task.ecu,
                cu=task.cu,
            )
            k += 1
    return jobs


def jobs_by_task(jobs: Dict[str, Job]) -> Dict[str, List[Job]]:
    """Group jobs by their parent task, each list sorted by instance_idx."""
    out: Dict[str, List[Job]] = {}
    for j in jobs.values():
        out.setdefault(j.task, []).append(j)
    for v in out.values():
        v.sort(key=lambda j: j.instance_idx)
    return out
