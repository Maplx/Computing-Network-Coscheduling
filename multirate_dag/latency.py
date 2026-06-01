"""End-to-end latency: data age and reaction time (paper Sec. VI-A).

A node j *reacts* to node i if j is guaranteed to execute after i, i.e. either
j is a descendant of i in the DAG, or EST_j >= LFT_i (timing separation). The
latter is what carries reactions across hyper-period boundaries, since the
static schedule repeats with period HP.

``find_reactions`` reproduces Algorithm 1: for every job of the chain's first
task it walks the chain finding, per downstream task, the first job that reacts
to the running "first-reaction" job; the job just before it is the
"last-reaction" job. Then (eqs. 35-36):

    reaction_time = max over first-reactions   (LFT_firstReaction - EST_start)
    data_age      = max over last-reactions    (LFT_lastReaction  - EST_start)

Because the schedule is periodic in HP, only the first task's jobs in the first
hyper-period (plus one extra, to close the last reaction) need to be seeded.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from .dag import SingleRateDAG
from .models import TaskChain

# how many hyper-periods of job copies to materialize when chasing reactions
_MAX_COPIES = 8
_EPS = 1e-9

# A concrete job instance across hyper-periods: (task, local_instance, hp_copy)
ExtJob = Tuple[str, int, int]


class _Timeline:
    """Absolute EST/LFT of jobs, replicated across hyper-period copies."""

    def __init__(self, dag: SingleRateDAG):
        self.dag = dag
        self.hp = dag.hp
        self.base_est: Dict[Tuple[str, int], float] = {}
        self.base_lft: Dict[Tuple[str, int], float] = {}
        self.per_hp: Dict[str, int] = {}  # task -> #jobs per hyper-period
        for n in dag.job_nodes():
            self.base_est[(n.task, n.instance)] = n.est
            self.base_lft[(n.task, n.instance)] = n.lft
            self.per_hp[n.task] = max(self.per_hp.get(n.task, 0), n.instance + 1)

    def global_job(self, task: str, g: int) -> ExtJob:
        """g-th instance of ``task`` over all hyper-periods -> (task, k, copy)."""
        cnt = self.per_hp[task]
        return (task, g % cnt, g // cnt)

    def est(self, j: ExtJob) -> float:
        task, k, m = j
        return self.base_est[(task, k)] + m * self.hp

    def lft(self, j: ExtJob) -> float:
        task, k, m = j
        return self.base_lft[(task, k)] + m * self.hp

    def node_id(self, j: ExtJob) -> str:
        return f"{j[0]},{j[1]}"

    def reacts(self, i: ExtJob, j: ExtJob) -> bool:
        """Does j react to i?  (descendant within same copy) or (EST_j >= LFT_i)."""
        if i[2] == j[2] and self.dag.reaches(self.node_id(i), self.node_id(j)):
            return True
        return self.est(j) >= self.lft(i) - _EPS


def find_reactions(
    dag: SingleRateDAG, chain: TaskChain
) -> Tuple[Dict[ExtJob, ExtJob], Dict[ExtJob, ExtJob]]:
    """Algorithm 1: returns (first_reactions, last_reactions).

    Keys are jobs of the chain's first task; values are the reacting jobs of
    the chain's last task.
    """
    tl = _Timeline(dag)
    start = chain.tasks[0]
    rest = chain.tasks[1:]
    cnt_start = tl.per_hp[start]

    first_reactions: Dict[ExtJob, ExtJob] = {}
    last_reactions: Dict[ExtJob, ExtJob] = {}
    prev_start: Optional[ExtJob] = None
    prev_first: Optional[ExtJob] = None

    for a in range(cnt_start + 1):  # one HP of start jobs + 1 extra
        start_job = tl.global_job(start, a)
        fr_job = start_job
        lr_job: Optional[ExtJob] = None

        for task in rest:
            b = 0
            while not tl.reacts(fr_job, tl.global_job(task, b)):
                b += 1
                if b > _MAX_COPIES * tl.per_hp[task]:
                    raise RuntimeError(
                        f"no reaction found for chain {chain.name} "
                        f"(task {task}); DAG may be unschedulable"
                    )
            fr_job = tl.global_job(task, b)
            if b > 0:
                lr_job = tl.global_job(task, b - 1)

        if a <= cnt_start:
            first_reactions[start_job] = fr_job
        if lr_job is not None and prev_start is not None and prev_first != fr_job:
            last_reactions[prev_start] = lr_job

        prev_start, prev_first = start_job, fr_job

    return first_reactions, last_reactions


def reaction_time(dag: SingleRateDAG, chain: TaskChain) -> float:
    """RT = max (LFT_firstReaction - EST_start)  (eq. 35)."""
    tl = _Timeline(dag)
    first, _ = find_reactions(dag, chain)
    return max(
        (tl.lft(fr) - tl.est(s) for s, fr in first.items()), default=0.0
    )


def data_age(dag: SingleRateDAG, chain: TaskChain) -> float:
    """DA = max (LFT_lastReaction - EST_start)  (eq. 36)."""
    tl = _Timeline(dag)
    _, last = find_reactions(dag, chain)
    return max(
        (tl.lft(lr) - tl.est(s) for s, lr in last.items()), default=0.0
    )


def chain_latencies(
    dag: SingleRateDAG, chains: List[TaskChain]
) -> Dict[str, Tuple[float, float]]:
    """Return {chain_name: (data_age, reaction_time)} for all chains."""
    return {c.name: (data_age(dag, c), reaction_time(dag, c)) for c in chains}


__all__ = [
    "ExtJob", "find_reactions", "reaction_time", "data_age", "chain_latencies",
]
