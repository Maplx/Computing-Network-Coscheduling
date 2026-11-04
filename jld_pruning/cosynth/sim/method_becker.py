"""Baseline: Becker, Dasari, Mubeen, Behnam, Nolte, "Synthesizing Job-Level Dependencies for Automotive
Multi-Rate Effect Chains" (RTCSA 2016), extended to the network by the user's rule "every network hop is a
computing job": a remote edge A -> B becomes A -> N -> B where the network task N has A's period, a WCET equal
to the end-to-end transmission time of the frame (every hop, store-and-forward) and the fixed 1:1 relation
"job k of N carries the data of job k of A".  Becker's intervals, Follows, local D'_min, the JLD-adjusted R'
intervals, the logical boundaries, the propagation tree and the synthesis heuristic (Alg. 3: minimum invalid
path -> JLD at the first mixed parent, chains longest first) are implemented as in the paper (Sections IV-VI).
The resulting JLD set is then scheduled with the same CP-SAT model as our method and judged by the referee.

Job indices are 1-based inside this module (as in the paper); the conversion to our 0-based entries is at the end.
"""
from __future__ import annotations
import math
import time
from functools import lru_cache

import common  # noqa: F401
import testbed_pipeline as tp
from verifier import verify_schedule

tp.DDS_TX = 0
tp.DDS_RX = 0
tp.GUARD = 0
SKIP_INFEASIBLE = False   # 11-03: off = as published (an infeasible candidate JLD ends the attempt); True was my own extension     # 10-31: my addition to Alg. 3 (not in the paper): a JLD whose window is empty goes one level higher


def lcm(a, b):
    return a * b // math.gcd(a, b)


class BeckerSystem:
    """task set Gamma (compute tasks + network tasks), chains over them, JLD set Psi."""

    def __init__(self, si):
        inst = si.inst
        self.T, self.C = {}, {}
        for t in inst.tasks.values():
            self.T[t.name], self.C[t.name] = t.T, t.C
        self.net_of_flow = {}
        for f in inst.flows.values():
            n = "N_" + f.name
            self.T[n] = inst.tasks[f.src].T
            self.C[n] = f.length * len(f.route)          # end-to-end transmission, store-and-forward
            self.net_of_flow[f.name] = n
        self.fixed = set()                                 # (A, N): 1:1 edges
        self.chains = []                                   # (name, [tasks...], L)
        for name, tasks, edges, L in si.chains:
            seq = [tasks[0]]
            for e, b in zip(edges, tasks[1:]):
                if e in inst.flows:
                    n = self.net_of_flow[e]
                    self.fixed.add((seq[-1], n))
                    seq += [n, b]
                else:
                    seq.append(b)
            self.chains.append((name, seq, L))
        self.psi = {}                                      # (task_i, task_k) -> (x, y) 1-based periodic JLD
        self.hp = inst.hp

    # -- intervals (1-based job j) -------------------------------------------------------------------
    def Rmin(self, i, j):
        return (j - 1) * self.T[i]

    def Rmax(self, i, j):
        return j * self.T[i] - self.C[i]

    def Dmin(self, i, j):
        return self.Rmin(i, j) + self.C[i]

    def Dmax(self, i, j):
        return self.Rmax(i, j + 1) + self.C[i]

    # -- JLD-adjusted intervals (Section IV-C.1) ---------------------------------------------------------
    def _deps(self):
        """JLDs plus the fixed 1:1 edges A -> N (job k of N carries the data of job k of A: periodic (1, 1))."""
        return list(self.psi.items()) + [((a, n), (1, 1)) for (a, n) in self.fixed]

    def preds(self, k, l):
        """JLD predecessors (f, a) of job (k, l): tau_f -(x,y)-> tau_k with l = y mod delta_k."""
        out = []
        for (i, kk), (x, y) in self._deps():
            if kk != k:
                continue
            di, dk = lcm(self.T[i], self.T[k]) // self.T[i], lcm(self.T[i], self.T[k]) // self.T[k]
            if (l - y) % dk == 0:
                m = (l - y) // dk
                a = x + m * di
                if a >= 1:
                    out.append((i, a))
        return out

    def succs(self, i, j):
        out = []
        for (ii, k), (x, y) in self._deps():
            if ii != i:
                continue
            di, dk = lcm(self.T[i], self.T[k]) // self.T[i], lcm(self.T[i], self.T[k]) // self.T[k]
            if (j - x) % di == 0:
                m = (j - x) // di
                b = y + m * dk
                if b >= 1:
                    out.append((k, b))
        return out

    def Rmin_adj(self, k, l, depth=0):
        r = self.Rmin(k, l)
        if depth > 8:
            return r
        for f, a in self.preds(k, l):
            r = max(r, self.Rmin_adj(f, a, depth + 1) + self.C[f])
        return r

    def Rmax_adj(self, i, j, depth=0):
        r = self.Rmax(i, j)
        if depth > 8:
            return r
        for f, a in self.succs(i, j):
            r = min(r, self.Rmax_adj(f, a, depth + 1) - self.C[i])
        return r

    def Dmin_adj(self, i, j):
        return self.Rmin_adj(i, j) + self.C[i]

    def Dmax_adj(self, i, j):
        return self.Rmax_adj(i, j + 1) + self.C[i]

    # -- Follows with logical boundaries (Section IV-C.2) ---------------------------------------------------
    def boundary_ok(self, i, j, k, l):
        """edge tau_{i,j} -> tau_{k,l} allowed under the JLDs between tau_i and tau_k."""
        if (i, k) not in self.psi:
            return True
        x, y = self.psi[(i, k)]
        L = lcm(self.T[i], self.T[k])
        di, dk = L // self.T[i], L // self.T[k]
        if (l - y) % dk != 0:
            return True
        m = (l - y) // dk
        p = x + m * di
        return j >= p                 # an older instance than the one that must precede tau_{k,l} cannot be read

    def follows(self, i, j, k, l, dmin_eff):
        """Follows(tau_{i,j}, tau_{k,l}) using the branch-local D'_min of tau_{i,j} (dmin_eff)."""
        if (i, k) in self.fixed:
            return l == j
        if not (self.Rmax_adj(k, l) >= dmin_eff and self.Rmin_adj(k, l) < self.Dmax_adj(i, j)):
            return False
        return self.boundary_ok(i, j, k, l)

    # -- propagation tree of one root job (Section V) -----------------------------------------------------
    def children(self, chain, q, j, dmin_eff):
        """successor jobs of tau_{chain[q], j} at level q+1 with their branch-local D'_min."""
        i, k = chain[q], chain[q + 1]
        if (i, k) in self.fixed:
            return [(j, max(dmin_eff + self.C[k], self.Dmin_adj(k, j)))]
        out = []
        lo = max(1, math.ceil(dmin_eff / self.T[k]))       # eq. (2): first instance that can read
        l = max(1, lo - 2)
        last = l + int((2 * self.T[i]) // self.T[k]) + 6
        while l <= last:
            if self.follows(i, j, k, l, dmin_eff):
                out.append((l, max(dmin_eff + self.C[k], self.Dmin_adj(k, l))))
            l += 1
        return out

    def leaf_latency(self, chain, root_job, leaf_job):
        root, leaf = chain[0], chain[-1]
        return self.Rmax_adj(leaf, leaf_job) + self.C[leaf] - self.Rmin(root, root_job)

    def paths(self, chain, root_job):
        """all root-to-leaf paths [(level, job), ...] of the propagation tree of tau_{root, root_job}."""
        res = []

        def rec(q, j, dmin_eff, path):
            if q == len(chain) - 1:
                res.append(path)
                return
            for l, d2 in self.children(chain, q, j, dmin_eff):
                rec(q + 1, l, d2, path + [(q + 1, l)])
        rec(0, root_job, self.Dmin_adj(chain[0], root_job), [(0, root_job)])
        return res

    def root_jobs(self, chain):
        L = 1
        for t in chain:
            L = lcm(L, self.T[t])
        return range(1, L // self.T[chain[0]] + 1)

    def max_latency(self, chain):
        lmax = 0
        for a in self.root_jobs(chain):
            for p in self.paths(chain, a):
                lmax = max(lmax, self.leaf_latency(chain, a, p[-1][1]))
        return lmax

    # -- Algorithm 3 ----------------------------------------------------------------------------------------
    def root_max_latency(self, chain, a):
        # a root job whose data no path reads (overwritten before any consumer can take it) has no latency
        return max((self.leaf_latency(chain, a, p[-1][1]) for p in self.paths(chain, a)), default=0)

    def synthesize_chain(self, chain, L, log):
        """returns True (success) or False (unsuccessful) for one chain, adding JLDs to self.psi.
        Root jobs are treated one after the other; the latency that decides whether root job a is done is the
        maximum over ITS propagation tree (a JLD added for a later root job can only remove paths, never add
        one, so earlier root jobs stay valid).  Before 10-30 the whole chain's maximum was used here, which
        declared root job 1 'unsuccessful' because of stale paths of root jobs not yet processed."""
        for a in self.root_jobs(chain):
            dep = True
            while dep:
                paths = self.paths(chain, a)
                invalid = [p for p in paths if self.leaf_latency(chain, a, p[-1][1]) > L]
                if not invalid:
                    break
                # the minimum invalid path: the invalid leaf with the smallest release time
                invalid.sort(key=lambda p: (p[-1][1], p))
                path = invalid[0]
                dep = self.add_dependency(chain, a, path, paths, L, log)
            lmax = self.root_max_latency(chain, a)
            if lmax > L:
                log.append(f"{chain}: root job {a}: lmax {lmax} > L {L}: unsuccessful")
                return False
        lmax = self.max_latency(chain)
        if lmax > L:                                   # cannot happen (see above); kept as a guard
            log.append(f"{chain}: lmax {lmax} > L {L} after all root jobs: unsuccessful")
            return False
        return True

    def add_dependency(self, chain, root_job, path, paths, L, log):
        """Section VI-A/B: from the invalid leaf upwards find the first parent with both valid and invalid
        children; add tau_i -(k+1, l)-> tau_j between the parent's next job and the child on the invalid path.
        If a JLD between those two tasks exists already, the dependency is added one level higher (closer to the
        root); if every level up to the root already has one, return False (unsuccessful)."""
        valid_leaf = {}
        for p in paths:
            ok = self.leaf_latency(chain, root_job, p[-1][1]) <= L
            for depth in range(1, len(p)):
                valid_leaf.setdefault(p[depth - 1], set()).add(ok)      # validity of the subtrees below a node
        start = None
        for depth in range(len(path) - 1, 0, -1):
            flat = valid_leaf.get(path[depth - 1], set())
            if True in flat and False in flat:
                start = depth
                break
        if start is None:
            return False
        for depth in range(start, 0, -1):
            parent, child = path[depth - 1], path[depth]
            i, k = chain[parent[0]], parent[1]
            j, l = chain[child[0]], child[1]
            if (i, j) in self.fixed or (i, j) in self.psi:
                continue
            # the child must be able to read the parent's next job (window feasibility, Follows' first
            # condition); otherwise the JLD cannot be realised and the dependency goes one level higher
            if SKIP_INFEASIBLE and self.Rmax_adj(j, l) < self.Dmin_adj(i, k + 1):
                continue
            Lij = lcm(self.T[i], self.T[j])
            di, dj = Lij // self.T[i], Lij // self.T[j]
            # periodic representative over the lcm: shift BOTH jobs by the same number m of lcm periods
            m = k // di                              # (k + 1 - 1) // di
            x = k + 1 - m * di
            y = l - m * dj
            if y < 1:
                continue
            self.psi[(i, j)] = (x, y)
            log.append(f"JLD {i} -({k + 1},{l})-> {j}  (periodic ({x},{y}) over lcm {Lij})")
            return True
        return False

    def synthesize(self, log):
        chains = sorted(self.chains, key=lambda c: -len(c[1]))
        ok = True
        for name, chain, L in chains:
            if not self.synthesize_chain(chain, L, log):
                ok = False
                break
        return ok

    # -- conversion to our JLD list (0-based entries on the instance's edges) -------------------------------
    def to_entries(self, si):
        inst = si.inst
        psi = {}
        flow_of_net = {n: f for f, n in self.net_of_flow.items()}
        for (i, k), (x, y) in self.psi.items():
            if i in flow_of_net:
                e, src = flow_of_net[i], inst.flows[flow_of_net[i]].src
                dst = k
            elif k in flow_of_net:
                continue                                   # A -> N: implied by the 1:1 relation
            else:
                e = next((n for n, (a, b) in inst.locals.items() if a == i and b == k), None)
                if e is None:
                    continue
                src, dst = i, k
            n_src, n_dst = inst.n(src), inst.n(dst)
            Lij = lcm(self.T[i], self.T[k])
            di, dk = Lij // self.T[i], Lij // self.T[k]
            for m in range(inst.hp // Lij):
                l0 = (y - 1) + m * dk
                k0 = (x - 1) + m * di
                if 0 <= l0 < n_dst:
                    psi[(e, l0)] = max(psi.get((e, l0), -1), k0)
        # normal form: entries non-decreasing in the consumer index (a JLD on job l also binds later jobs)
        for e in list(inst.flows) + list(inst.locals):
            src, dst = (inst.flows[e].src, inst.flows[e].dst) if e in inst.flows else inst.locals[e]
            cur = -1
            for l in range(inst.n(dst)):
                cur = max(cur, psi.get((e, l), -1))
                if cur >= 0:
                    psi[(e, l)] = cur
        return psi


def run_becker(si, budget=60.0, cp_time=20.0, fifo=True):
    t0 = time.perf_counter()
    out = {"method": "becker", "ok": False, "reason": "", "time": 0.0}
    sys_ = BeckerSystem(si)
    log = []
    success = sys_.synthesize(log)
    out["n_becker_jlds"] = len(sys_.psi)
    out["becker_log"] = log[-5:]
    out["jld_time"] = time.perf_counter() - t0
    if not success:
        out["reason"] = "Becker: unsuccessful (" + (log[-1] if log else "") + ")"
        out["time"] = time.perf_counter() - t0
        return out
    psi = sys_.to_entries(si)
    jl = tp.jld_list(psi)
    out["n_jlds"] = len(jl)
    out["da_guaranteed"] = tp.da_guaranteed(psi, si.inst, si.chains)
    left = budget - (time.perf_counter() - t0)
    sched, status = tp.schedule(si.inst, jl, send_at_finish=True, ms_grid=False, time_limit=max(1.0, min(cp_time, left)),
                                compact=False)
    if sched is None:
        out["reason"] = f"Becker's JLD set: CP-SAT {status}"
        out["time"] = time.perf_counter() - t0
        return out
    res = verify_schedule(si.inst, si.chains, sched, fifo=fifo, jlds=jl)
    out["worst_ratio"] = res.worst_ratio
    out["max_da"] = dict(res.max_da)
    if res.ok:
        out.update(ok=True, sched=sched, jlds=jl)
    else:
        out["reason"] = "Becker's JLD set scheduled, referee: " + res.reasons[0]
    out["time"] = time.perf_counter() - t0
    return out


if __name__ == "__main__":
    # the paper's example (Fig. 7): tau1 = (4, 2), tau2 = (8, 1), tau3 = (2, 1), chain tau1 -> tau2 -> tau3,
    # hyperperiod 8: l_min = 4, l_max = 20 (table in Fig. 7)
    class _T:
        pass
    sys_ = BeckerSystem.__new__(BeckerSystem)
    sys_.T = {"t1": 4, "t2": 8, "t3": 2}
    sys_.C = {"t1": 2, "t2": 1, "t3": 1}
    sys_.fixed = set(); sys_.psi = {}; sys_.hp = 8; sys_.net_of_flow = {}
    sys_.chains = [("c", ["t1", "t2", "t3"], 0)]
    ch = ["t1", "t2", "t3"]
    lats = []
    for a in sys_.root_jobs(ch):
        for p in sys_.paths(ch, a):
            lats.append((a, p, sys_.leaf_latency(ch, a, p[-1][1])))
    print("root jobs", list(sys_.root_jobs(ch)), "paths", len(lats), "lmin", min(x[2] for x in lats), "lmax", max(x[2] for x in lats))
    for a, p, l in lats:
        print("  root", a, "->", [x[1] for x in p[1:]], "latency", l)
    # synthesis with a bound of 10 on this chain
    log = []
    sys_.chains = [("c", ch, 10)]
    ok = sys_.synthesize(log)
    print("synthesis with L=10:", ok, log, "lmax now", sys_.max_latency(ch))
