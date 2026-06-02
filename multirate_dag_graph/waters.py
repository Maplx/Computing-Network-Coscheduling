"""WATERS'15 BOSCH automotive benchmark generator (Kramer et al.).

Generates realistic multi-rate task sets + cause-effect chains from the
published application characteristics, used to stress-test the DAG analysis at
realistic scale. Tables referenced are from the paper:

  * Table III : runnable/task distribution among periods
  * Table IV  : per-period average execution time (ACET) min/avg/max (us)
  * Table V   : BCET/WCET factors relative to ACET (best/worst, fmin/fmax)
  * Table VI  : number of distinct activation patterns (periods) per chain
  * Table VII : number of runnables per activation pattern

Execution times are converted us -> ms so periods and execution times share
the unit. ``period_pool`` restricts which periods are used, which bounds the
hyper-period (HP = lcm(pool)) and therefore the single-rate DAG size
(node count = sum over tasks of HP / period) -- handy for sweeping size in the
benchmark.

Also provides ``build_single_dag``: one representative single-rate DAG from a
task set (replication + a latest-producer wiring of each data edge), avoiding
the exponential candidate enumeration so we can time analysis on large DAGs.
"""

from __future__ import annotations

import random
from functools import reduce
from math import gcd
from typing import Dict, List, Sequence, Tuple

from multirate_dag.generation import _build_base
from multirate_dag.models import DataEdge, MultiRateTask, PrecedenceEdge, TaskChain, hyperperiod

# Table III: time-synchronous period (ms) -> share (%). Angle-sync dropped;
# remaining shares are renormalized when sampling from a pool.
PERIOD_SHARE: Dict[float, float] = {
    1: 3, 2: 2, 5: 2, 10: 25, 20: 25, 50: 3, 100: 20, 200: 1, 1000: 4,
}

# Table IV: ACET (us) as (min, avg, max) per period.
ACET_US: Dict[float, Tuple[float, float, float]] = {
    1: (0.34, 5.00, 30.11),
    2: (0.32, 4.20, 40.69),
    5: (0.36, 11.04, 83.38),
    10: (0.21, 10.09, 309.87),
    20: (0.25, 8.74, 291.42),
    50: (0.29, 17.56, 92.98),
    100: (0.21, 10.53, 420.43),
    200: (0.22, 2.56, 21.95),
    1000: (0.37, 0.43, 0.46),
}

# Table V: (best_fmin, best_fmax, worst_fmin, worst_fmax) per period.
FACTORS: Dict[float, Tuple[float, float, float, float]] = {
    1: (0.19, 0.92, 1.30, 29.11),
    2: (0.12, 0.89, 1.54, 19.04),
    5: (0.17, 0.94, 1.13, 18.44),
    10: (0.05, 0.99, 1.06, 30.03),
    20: (0.11, 0.98, 1.06, 15.61),
    50: (0.32, 0.95, 1.13, 7.76),
    100: (0.09, 0.99, 1.02, 8.88),
    200: (0.45, 0.98, 1.03, 4.90),
    1000: (0.68, 0.80, 1.84, 4.75),
}

# Table VI: #distinct activation patterns per chain -> share.
CHAIN_PATTERNS_SHARE: Dict[int, float] = {1: 70, 2: 20, 3: 10}
# Table VII: #runnables per activation pattern -> share.
RUNNABLES_PER_PATTERN_SHARE: Dict[int, float] = {2: 30, 3: 40, 4: 20, 5: 10}


def _lcm(a: int, b: int) -> int:
    return abs(a * b) // gcd(a, b) if a and b else 0


def _weighted_choice(rng: random.Random, weights: Dict) -> object:
    keys = list(weights.keys())
    total = sum(weights.values())
    r = rng.uniform(0, total)
    acc = 0.0
    for k in keys:
        acc += weights[k]
        if r <= acc:
            return k
    return keys[-1]


def _sample_exec_ms(rng: random.Random, period: float) -> Tuple[float, float]:
    """Return (bcet_ms, wcet_ms) for one runnable of the given period."""
    amin, _aavg, amax = ACET_US[period]
    acet = rng.uniform(amin, amax)
    bfmin, bfmax, wfmin, wfmax = FACTORS[period]
    bcet = acet * rng.uniform(bfmin, bfmax)
    wcet = acet * rng.uniform(wfmin, wfmax)
    return bcet / 1000.0, wcet / 1000.0  # us -> ms


def generate_taskset(
    target_nodes: int = None,
    period_pool: Sequence[float] = (5, 10, 20),
    *,
    num_tasks: int = None,
    num_chains: int = 4,
    min_chain_periods: int = 1,
    seed: int = 0,
) -> Tuple[List[MultiRateTask], List[DataEdge], List[TaskChain]]:
    """Generate a multi-rate task set from WATERS distributions.

    Two ways to control SIZE (the period pool stays fixed either way -- size
    does NOT come from inflating periods):
      * ``num_tasks=N``      -> generate exactly N tasks (scale the application
                                by adding tasks; preferred for size sweeps).
      * ``target_nodes=M``   -> keep adding tasks until the single-rate DAG has
                                >= M job nodes.
    HP = lcm(period_pool); each task of period p contributes HP/p job nodes.
    """
    rng = random.Random(seed)
    pool = sorted(set(period_pool))
    hp = float(reduce(_lcm, (int(round(p)) for p in pool)))
    pool_share = {p: PERIOD_SHARE[p] for p in pool}

    tasks: List[MultiRateTask] = []
    total_nodes = 0
    idx = 0

    def add_task(period: float) -> None:
        nonlocal total_nodes, idx
        bcet, wcet = _sample_exec_ms(rng, period)
        tasks.append(MultiRateTask(
            name=f"R{idx}", wcet=wcet, bcet=bcet, period=period, deadline=period,
        ))
        total_nodes += int(round(hp / period))
        idx += 1

    # Seed one task per pool period so the realized hyper-period is exactly
    # lcm(pool) (so the period SET is honoured regardless of size).
    for period in pool:
        add_task(period)
    if num_tasks is not None:
        # Scale by NUMBER OF TASKS (fixed period set; size = more tasks).
        while len(tasks) < num_tasks:
            add_task(_weighted_choice(rng, pool_share))
    else:
        # Scale by node target.
        while total_nodes < (target_nodes or 0):
            add_task(_weighted_choice(rng, pool_share))

    # cause-effect chains: each spans k distinct periods (Table VI),
    # one task per period, connected as a linear data-edge path.
    by_period: Dict[float, List[MultiRateTask]] = {}
    for t in tasks:
        by_period.setdefault(t.period, []).append(t)
    available_periods = sorted(by_period.keys())

    chains: List[TaskChain] = []
    data_edges_set = set()
    for c in range(num_chains):
        k = int(_weighted_choice(rng, CHAIN_PATTERNS_SHARE))
        k = min(max(k, min_chain_periods), len(available_periods))
        chosen_periods = rng.sample(available_periods, k)
        chosen_periods.sort()  # deterministic chain order by period
        chain_tasks = [rng.choice(by_period[p]).name for p in chosen_periods]
        # dedup consecutive identical task names (possible if k==1 trivial)
        chain_tasks = [t for i, t in enumerate(chain_tasks)
                       if i == 0 or t != chain_tasks[i - 1]]
        if len(chain_tasks) < 2:
            continue
        for a, b in zip(chain_tasks, chain_tasks[1:]):
            data_edges_set.add((a, b))
        max_age = sum(chosen_periods)  # WATERS: sum of involved periods
        chains.append(TaskChain(
            name="->".join(chain_tasks), tasks=tuple(chain_tasks), max_age=max_age,
        ))

    data_edges = [DataEdge(a, b) for a, b in sorted(data_edges_set)]
    return tasks, data_edges, chains


def build_single_dag(
    tasks: Sequence[MultiRateTask],
    data_edges: Sequence[DataEdge],
    dag_factory,
    precedence_edges: Sequence[PrecedenceEdge] = (),
):
    """One representative single-rate DAG (replication + latest-producer wiring).

    Avoids the exponential arrangement enumeration of ``generate_dags`` so we
    can build and time analysis on large DAGs. Each call constructs fresh Node
    objects, so the matrix and graph backends get independent (but identical)
    structures. The wiring is the acyclic "latest producer with offset <=
    consumer offset" rule, giving a well-defined chain to analyze.
    """
    hp = hyperperiod(tasks)
    nodes, base_edges, jobs_by_task = _build_base(tasks, hp)
    dag = dag_factory(nodes, hp)
    for s, d in base_edges:
        dag.add_edge(s, d)

    for pc in precedence_edges:
        before = sorted(jobs_by_task[pc.before], key=lambda n: n.instance)
        after = sorted(jobs_by_task[pc.after], key=lambda n: n.instance)
        for b, a in zip(before, after):
            dag.add_edge(b.node_id, a.node_id)

    for edge in data_edges:
        prod = sorted(jobs_by_task[edge.producer], key=lambda n: n.offset)
        cons = sorted(jobs_by_task[edge.consumer], key=lambda n: n.offset)
        for cj in cons:
            sel = None
            for pj in prod:
                if pj.offset <= cj.offset + 1e-9:
                    sel = pj
                else:
                    break
            if sel is None:
                sel = prod[0]
            if sel.node_id != cj.node_id and not dag.has_edge(sel.node_id, cj.node_id):
                dag.add_edge(sel.node_id, cj.node_id)
    return dag


def generate_waters_runnable_chains(
    num_chains: int,
    *,
    period_pool: Sequence[float] = (5, 10, 20),
    seed: int = 0,
) -> Tuple[List[MultiRateTask], List[DataEdge], List[PrecedenceEdge], List[TaskChain]]:
    """WATERS-faithful cause-effect chains built from *runnables*.

    Each chain spans k distinct activation periods (Table VI: 1->70%, 2->20%,
    3->10%) and contains m runnables per period (Table VII: 2->30%, 3->40%,
    4->20%, 5->10%). Each runnable is a periodic node (its own MultiRateTask
    with the period's WCET/BCET from Tables IV/V). Within a period the runnables
    form a same-period **precedence** sub-chain; between periods a **data** edge
    links the last runnable of one period to the first of the next (periods are
    sorted ascending, so there are no cyclic period transitions). The chain's
    latency constraint is the sum of the involved periods.

    Returns (tasks=runnables, data_edges, precedence_edges, chains). Only the
    cross-period data edges generate arrangement candidates; the same-period
    precedence edges are fixed.
    """
    rng = random.Random(seed)
    pool = sorted(set(period_pool))
    tasks: List[MultiRateTask] = []
    data_edges: List[DataEdge] = []
    prec_edges: List[PrecedenceEdge] = []
    chains: List[TaskChain] = []
    rid = 0

    def new_runnable(period: float) -> MultiRateTask:
        nonlocal rid
        bcet, wcet = _sample_exec_ms(rng, period)
        t = MultiRateTask(name=f"R{rid}", wcet=wcet, bcet=bcet,
                          period=period, deadline=period)
        tasks.append(t)
        rid += 1
        return t

    for ci in range(num_chains):
        k = min(int(_weighted_choice(rng, CHAIN_PATTERNS_SHARE)), len(pool))
        periods = sorted(rng.sample(pool, k))      # ascending => no cyclic transitions
        seq: List[str] = []
        prev_last = None
        for period in periods:
            m = int(_weighted_choice(rng, RUNNABLES_PER_PATTERN_SHARE))
            group = [new_runnable(period) for _ in range(m)]
            for a, b in zip(group, group[1:]):     # same-period precedence sub-chain
                prec_edges.append(PrecedenceEdge(a.name, b.name))
            if prev_last is not None:              # cross-period data edge
                data_edges.append(DataEdge(prev_last.name, group[0].name))
            seq.extend(r.name for r in group)
            prev_last = group[-1]
        chains.append(TaskChain(name=f"chain{ci}", tasks=tuple(seq),
                                max_age=float(sum(periods))))
    return tasks, data_edges, prec_edges, chains


def generate_waters_tasks(
    num_chains: int,
    *,
    period_pool: Sequence[float] = (5, 10, 20),
    seed: int = 0,
) -> Tuple[List[MultiRateTask], List[DataEdge], List[TaskChain]]:
    """WATERS chains at the **task level** (pure task/job; no runnables).

    Same WATERS structure as ``generate_waters_runnable_chains`` (Table VI:
    1-3 periods per chain; Table VII: 2-5 runnables per period), but the
    same-period runnables of each period segment are **collapsed into one
    task** whose WCET/BCET is the SUM of those runnables (this is what AUTOSAR
    does: same-period runnables share one task). So the within-period order
    becomes internal to the task -- there are NO precedence edges, only
    cross-period **data** edges; jobs are just instances of these tasks.

    Returns (tasks, data_edges, chains). A 1-period chain collapses to a single
    task (no edge, trivial latency) but still adds load.
    """
    rng = random.Random(seed)
    pool = sorted(set(period_pool))
    tasks: List[MultiRateTask] = []
    data_edges: List[DataEdge] = []
    chains: List[TaskChain] = []
    tid = 0

    def new_task(period: float, m: int) -> MultiRateTask:
        nonlocal tid
        wc = bc = 0.0
        for _ in range(m):                       # m runnables -> summed WCET/BCET
            b, w = _sample_exec_ms(rng, period)
            wc += w
            bc += b
        t = MultiRateTask(name=f"T{tid}", wcet=wc, bcet=bc,
                          period=period, deadline=period)
        tasks.append(t)
        tid += 1
        return t

    for ci in range(num_chains):
        k = min(int(_weighted_choice(rng, CHAIN_PATTERNS_SHARE)), len(pool))
        periods = sorted(rng.sample(pool, k))    # ascending => no cyclic transitions
        seg = [new_task(p, int(_weighted_choice(rng, RUNNABLES_PER_PATTERN_SHARE)))
               for p in periods]
        for a, b in zip(seg, seg[1:]):
            data_edges.append(DataEdge(a.name, b.name))
        chains.append(TaskChain(name=f"chain{ci}", tasks=tuple(t.name for t in seg),
                                max_age=float(sum(periods))))
    return tasks, data_edges, chains


def generate_connected_tasks(
    num_tasks: int,
    num_chains: int,
    *,
    period_pool: Sequence[float] = (10, 20),
    ladder: bool = False,
    base_period: float = 10.0,
    seed: int = 0,
) -> Tuple[List[MultiRateTask], List[DataEdge], List[TaskChain]]:
    """A fully connected task set: EVERY task participates in a data edge.

    Tasks are laid out as a single path T0 -> T1 -> ... with periods alternating
    over ``period_pool`` so every consecutive pair has different periods (a real
    cross-rate data edge). The path gives ``num_tasks - 1`` data edges and
    leaves NO isolated task. Chains are random sub-paths (length 2-4) of the
    path, reusing those edges, so adding chains adds latency constraints without
    exploding the candidate count (which stays ~ (q+1)^(num_tasks-1)).

    With ``ladder=True`` the periods form a geometric ladder
    base, 2*base, 4*base, ... so the hyper-period is base*2^(num_tasks-1) (large)
    and a task of period base*2^i has 2^(num_tasks-1-i) jobs -- the single-rate
    DAG grows to ~2^num_tasks nodes while every consecutive edge stays q=2
    (candidates ~ 3^(num_tasks-1)). Use this to make the DAGs BIG without a
    candidate blow-up. Execution times for ladder periods are sampled at the
    nearest known WATERS period.

    Use it to scale size by simply adding tasks / edges / chains.
    """
    rng = random.Random(seed)
    pool = sorted(set(period_pool))
    known = sorted(ACET_US.keys())

    def exec_for(period):
        ref = min(known, key=lambda p: abs(p - period))   # nearest tabulated period
        return _sample_exec_ms(rng, ref)

    tasks: List[MultiRateTask] = []
    for i in range(num_tasks):
        period = base_period * (2 ** i) if ladder else pool[i % len(pool)]
        bcet, wcet = exec_for(period)
        tasks.append(MultiRateTask(name=f"T{i}", wcet=wcet, bcet=bcet,
                                   period=period, deadline=period))
    data_edges = [DataEdge(tasks[i].name, tasks[i + 1].name)
                  for i in range(num_tasks - 1)]
    chains: List[TaskChain] = []
    for c in range(num_chains):
        L = rng.randint(2, min(4, num_tasks))
        start = rng.randint(0, num_tasks - L)
        seg = tasks[start:start + L]
        chains.append(TaskChain(name=f"chain{c}",
                                tasks=tuple(t.name for t in seg)))  # no constraint
    return tasks, data_edges, chains


__all__ = ["generate_taskset", "generate_waters_runnable_chains",
           "generate_waters_tasks", "generate_connected_tasks",
           "build_single_dag", "PERIOD_SHARE", "ACET_US", "FACTORS"]
