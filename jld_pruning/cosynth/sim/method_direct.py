"""Direct co-synthesis WITHOUT JLDs (sim v2 reference): one CP-SAT model schedules every job and every frame (FIFO
modelled, same model as our method's scheduler), reads are consistent per edge (every job of an equal-period edge
reads the same cycle or the previous one), the objective minimises the data-age spans of the chains (the
--nojld --prefer-chains path that produced the testbed schedules), and for chains whose tasks all have the
hyperperiod as period the bound L is a hard constraint.  The schedule is then judged by the referee like every other
method.  It answers "how good can one timetable be", i.e. what the schedule-independent guarantee of a JLD set costs.

first=True ("direct_first"): the same model, but every improving CP-SAT solution is judged by the referee as it
appears and the search stops at the first one that passes, so `time` is the time to a valid timetable (the plain
variant optimises until the CP time limit, which says nothing about how fast it finds a solution)."""
from __future__ import annotations
import time

import common  # noqa: F401  (sys.path)
import testbed_pipeline as tp
from verifier import verify_schedule


def run_direct(si, budget=60.0, cp_time=20.0, fifo=True, first=False):
    inst, chains = si.inst, si.chains
    t0 = time.perf_counter()
    out = {"method": "direct_first" if first else "direct", "ok": False, "reason": "", "time": 0.0}
    n_judged = [0]

    def accept(cand):
        n_judged[0] += 1
        return verify_schedule(inst, chains, cand, fifo=fifo).ok
    saved = (tp.DDS_TX, tp.DDS_RX, tp.GUARD, list(tp.DA_SPAN), list(tp.CHAIN_L))
    tp.DDS_TX = tp.DDS_RX = tp.GUARD = 0

    def ends(e):
        return (inst.flows[e].src, inst.flows[e].dst) if e in inst.flows else inst.locals[e]
    try:
        tp.DA_SPAN = [(e, *ends(e)) for ch in chains for e in ch[2] if inst.tasks[ends(e)[0]].T == inst.tasks[ends(e)[1]].T]
        tp.CHAIN_L = [(ch[0], ch[2], inst.tasks[ch[1][-1]].C, ch[3]) for ch in chains
                      if all(inst.tasks[t].T == inst.hp for t in ch[1])]
        pref = set(e for ch in chains for e in ch[2])
        sched, status = tp.schedule(inst, [], send_at_finish=True, ms_grid=False, time_limit=min(cp_time, budget),
                                    compact=True, consistent_reads=True, prefer_same_cycle=pref,
                                    on_solution=accept if first else None)
    except AssertionError:
        out.update(reason="instance infeasible: table without JLDs inconsistent", infeasible=True)
        sched, status = None, "INFEASIBLE"
    finally:
        tp.DDS_TX, tp.DDS_RX, tp.GUARD, tp.DA_SPAN, tp.CHAIN_L = saved
    if sched is None:
        out["reason"] = out["reason"] or f"CP-SAT {status}"
        out["time"] = time.perf_counter() - t0
        return out
    res = verify_schedule(inst, chains, sched, fifo=fifo)
    out.update(ok=res.ok, reason="" if res.ok else res.reasons[0], worst_ratio=res.worst_ratio,
               max_da=dict(res.max_da), sched=sched, cp_status=status, iterations=n_judged[0])
    out["time"] = time.perf_counter() - t0
    return out
