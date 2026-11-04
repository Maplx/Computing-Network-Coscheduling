"""Our method: Generate (minimal DA-guaranteed JLD sets, with the Check) -> CP-SAT schedule -> referee.
The generator is run LAZILY: every completed set is scheduled as soon as the search finds it, and the method stops
at the first set whose schedule passes the referee (a complete enumeration of all minimal sets is exponential and
unnecessary for finding one solution).  The pipeline is `testbed_pipeline.py` with the testbed-specific constants
(DDS cost, receive guard, ms grid) set to zero."""
from __future__ import annotations
import time

import common  # noqa: F401  (sys.path)
import testbed_pipeline as tp
from tsn_merge import Checker
from verifier import verify_schedule

tp.DDS_TX = 0
tp.DDS_RX = 0
tp.GUARD = 0
COMPACT = False      # feasibility only: a DA-guaranteed set meets the bounds under EVERY feasible schedule, so the
                     # solver stops at the first feasible schedule (no objective, honest time measurement)


class _Stop(Exception):
    pass


class _CallbackList(list):
    def __init__(self, cb):
        super().__init__()
        self.cb = cb

    def append(self, psi):
        if self.cb(psi):
            raise _Stop()


class TableChecker(Checker):
    """pruning by the timing table alone (precedence propagation after every added JLD, no Rule 1 / Rule 2)."""

    def run(self):
        return self.ok


def run_ours(si, budget=60.0, cp_time=20.0, fifo=True, check="full", order="old"):
    """check: "full" = the paper's Check (Rules 1 and 2 to a fixpoint after every added JLD),
    "table" = table propagation only, "none" = no pruning (every completed set goes to the CP-SAT scheduler)."""
    if check is True:
        check = "full"
    elif check is False:
        check = "none"
    inst, chains = si.inst, si.chains
    t0 = time.perf_counter()
    name = {"full": "ours", "table": "ours_table", "none": "ours_nocheck"}[check]
    out = {"method": name, "ok": False, "sets": 0, "tried": 0, "reason": "", "time": 0.0}
    try:
        gen = tp.Generator(inst, chains, check=(check != "none"), verbose=False, order=order)
    except AssertionError:
        # the timing table without any JLD is already inconsistent: some frame cannot be delivered inside its
        # producer's period window -> the instance has no valid schedule for any method
        out["reason"] = "instance infeasible: table without JLDs inconsistent"
        out["infeasible"] = True
        out["time"] = time.perf_counter() - t0
        return out
    seq = gen.items()
    req = {}
    for ch in chains:
        name, tasks, edges, L = ch
        for l in range(inst.n(tasks[-1])):
            th = tp.theta(inst, ch, l)
            req[(name, len(tasks) - 1, l)] = th
            if th > gen.reach(ch, len(tasks) - 1, l):
                out["reason"] = f"no DA-guaranteed JLD set: {name} sink {l} needs source index {th} > reach"
                out["time"] = time.perf_counter() - t0
                out["infeasible"] = True
                return out
    seen = set()

    def cb(psi):
        if time.perf_counter() - t0 > budget:
            out["reason"] = "budget exhausted"
            raise _Stop()
        psi = dict(psi)
        if not gen.minimal(psi):
            psi = gen.lower(psi)
        key = tuple(sorted(psi.items()))
        if key in seen:
            return False
        seen.add(key)
        out["sets"] += 1
        jl = tp.jld_list(psi)
        left = budget - (time.perf_counter() - t0)
        t_cp = time.perf_counter()
        sched, status = tp.schedule(inst, jl, send_at_finish=True, ms_grid=False, time_limit=max(1.0, min(cp_time, left)),
                                    compact=COMPACT)
        out["cp_time"] = out.get("cp_time", 0.0) + time.perf_counter() - t_cp
        out["tried"] += 1
        if sched is None:
            out["reason"] = f"set {out['sets'] - 1}: CP-SAT {status}"
            return False
        res = verify_schedule(inst, chains, sched, fifo=fifo, jlds=jl)
        if res.ok:
            out.update(ok=True, reason="", set_index=out["sets"] - 1, n_jlds=len(jl), worst_ratio=res.worst_ratio,
                       max_da=dict(res.max_da), sched=sched, jlds=jl)
            return True
        out["reason"] = f"set {out['sets'] - 1}: schedule fails the referee: {res.reasons[0]}"
        return False

    gen.out = _CallbackList(cb)
    checker = Checker(inst, fifo=True) if check == "full" else TableChecker(inst, fifo=True) if check == "table" else None
    orig_search = gen._search

    def guarded_search(*a, **kw):          # the budget also bounds the generation itself
        if time.perf_counter() - t0 > budget:
            out["reason"] = out["reason"] or "budget exhausted during generation"
            raise _Stop()
        return orig_search(*a, **kw)
    gen._search = guarded_search
    try:
        gen._search(0, seq, {}, req, checker)
        if not out["ok"] and out["sets"] == 0 and not out["reason"]:
            out["reason"] = "no set survives the check"
    except _Stop:
        pass
    out["gen_nodes"] = gen.stats.nodes
    out["gen_checks"] = gen.stats.checks          # JLD additions submitted to the Check (partial sets)
    out["gen_rejected"] = gen.stats.rejected      # ... of which rejected (each rejection prunes a subtree)
    out["gen_raised"] = gen.stats.raised
    out["gen_completed"] = gen.stats.completed    # complete sets handed to the scheduler
    out.setdefault("cp_time", 0.0)                # time spent in CP-SAT; the rest of `time` is Generate + Check
    out["time"] = time.perf_counter() - t0
    return out
