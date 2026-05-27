"""Reconstruct job chains from selected job dependencies.

Given a TaskChain T1 -> T2 -> ... -> TN and the JobDependency set, a
job chain is one tuple (j1, j2, ..., jN) such that:
  - jN is a job of TN
  - for every consecutive pair (j_k, j_{k+1}), there is a selected
    JobDependency from j_k to j_{k+1} whose (producer_task,
    consumer_task) matches (T_k, T_{k+1}).

Each sink job j_N produces at most one job chain (the dependency builder
chose at most one producer per (consumer_job, upstream_task)).
"""

from __future__ import annotations

from typing import Dict, Iterable, List, Mapping, Tuple

from .models import Job, JobDependency, TaskChain


def _build_producer_map(
    deps: Iterable[JobDependency],
) -> Dict[Tuple[str, str], str]:
    """(consumer_job_id, producer_task) -> producer_job_id."""
    out: Dict[Tuple[str, str], str] = {}
    for d in deps:
        out[(d.consumer_job_id, d.producer_task)] = d.producer_job_id
    return out


def reconstruct_job_chains(
    task_chain: TaskChain,
    dependencies: Iterable[JobDependency],
    jobs: Mapping[str, Job],
) -> List[List[str]]:
    """Return all complete job chains realizing `task_chain`.

    Each result is a list of job_ids ordered from source to sink. Job
    chains that cannot be completed (some upstream selection missing)
    are silently skipped.
    """
    if len(task_chain.tasks) < 2:
        return [[j.job_id] for j in jobs.values() if j.task in task_chain.tasks]

    selected = _build_producer_map(dependencies)
    sink_task = task_chain.tasks[-1]
    sink_jobs = sorted(
        (j for j in jobs.values() if j.task == sink_task),
        key=lambda j: j.instance_idx,
    )

    chains: List[List[str]] = []
    for sj in sink_jobs:
        seq: List[str] = [sj.job_id]
        cur_id = sj.job_id
        ok = True
        for i in range(len(task_chain.tasks) - 1, 0, -1):
            upstream = task_chain.tasks[i - 1]
            pj = selected.get((cur_id, upstream))
            if pj is None:
                ok = False
                break
            seq.append(pj)
            cur_id = pj
        if ok:
            chains.append(list(reversed(seq)))
    return chains


def build_job_chain_set(
    task_chains: Iterable[TaskChain],
    dependencies: Iterable[JobDependency],
    jobs: Mapping[str, Job],
) -> Dict[str, List[List[str]]]:
    """All job chains, indexed by task-chain name."""
    deps_list = list(dependencies)
    return {
        tc.name: reconstruct_job_chains(tc, deps_list, jobs)
        for tc in task_chains
    }
