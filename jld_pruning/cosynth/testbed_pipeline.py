"""Testbed pipeline: the paper's method on the 3-ES / 8-switch TSN testbed (see TESTBED_PLAN.md).

  instance  -> Generate (sink-to-source construction, Checker after every JLD, minimality test)
            -> exact scheduler (CP-SAT: same constraints + job starts on the ms grid + send-at-finish)
            -> tables/<name>.csv for run_dag_exp.sh, and a JSON with every start time.

Units: microseconds.  H = 100 ms.  Periodic model: a read may refer to the preceding hyperperiod;
entry -1 = no JLD (the JLD on the last producer job of the preceding hyperperiod, always realized).

usage: python testbed_pipeline.py [--L1 150000] [--L2 50000] [--L3 100000] [--out NAME] [--no-send-at-finish]
"""
from __future__ import annotations
import argparse, json, math, os, sys
from dataclasses import dataclass, field

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tsn_merge import Task, Flow, Instance, Checker, build, candidates, job, hop, resources, coupled  # noqa: E402

import os
MS = 1000
H = int(os.environ.get("TB_HP_MS", "100")) * MS     # 10-25: TB_HP_MS=200 for what-if instances with 200-ms tasks


# --------------------------------------------------------------------------------------------------
# the testbed as an instance
# --------------------------------------------------------------------------------------------------
# links: "a>b".  ES2 on s1 (.1), ES3 on s8 (.8), ES1 on s2 (.2).
# 10-26: the paths MEASURED on the switches (big3/path_probe.py: per-port unicast counters around a probe burst;
# bridge link show: STP blocks s2 sw0p4 and s4 sw0p2; s3, s4, s7 carry none of the host-to-host traffic):
#   ES2<->ES1 over the direct link s1 sw0p5 - s2 sw0p5; ES2<->ES3 over s1 sw0p4 - s5 sw0p4, s5 sw0p2 - s6 sw0p2,
#   s6 sw0p4 - s8 sw0p4; ES1<->ES3 = s2 - s1 - s5 - s6 - s8.
# Until 10-26 the chain .1-.3-.5-.7-.8-.6-.4-.2 was assumed (ES2_TO_ES1 = es2>s1,s1>s3,s3>s5,s5>s7,s7>s8,s8>s6,s6>s4,
# s4>s2,s2>es1 etc.); its windows were installed on ports nothing used and the real ports' windows were off by a few hops.
ES2_TO_ES1 = ("es2>s1", "s1>s2", "s2>es1")
ES1_TO_ES2 = ("es1>s2", "s2>s1", "s1>es2")
ES1_TO_ES3 = ("es1>s2", "s2>s1", "s1>s5", "s5>s6", "s6>s8", "s8>es3")
ES3_TO_ES1 = ("es3>s8", "s8>s6", "s6>s5", "s5>s1", "s1>s2", "s2>es1")
ES3_TO_ES2 = ("es3>s8", "s8>s6", "s6>s5", "s5>s1", "s1>es2")
ES2_TO_ES3 = ("es2>s1", "s1>s5", "s5>s6", "s6>s8", "s8>es3")
ALL_ROUTES = (ES2_TO_ES1, ES1_TO_ES2, ES1_TO_ES3, ES3_TO_ES1, ES3_TO_ES2, ES2_TO_ES3)

SW_PROC = 2          # switch processing per hop (measured ~1.5 us)
DDS_TX = 300         # producer side: DDS software cost (~22 us) + the host's time-aware shaper (taprio
                     # txtime-assist, txtime-delay 250 us: a frame leaves the NIC at max(publish + 250 us,
                     # window open), so the planned first-hop instant finish + DDS_TX is met whenever the
                     # job finishes within its WCET).  Was 25 before 2026-10-19 (hosts unshaped).
DDS_RX = 25          # consumer side
CP_WORKERS = 8       # CP-SAT search workers (the simulation runner lowers it when several instances run in parallel)
GUARD = 1000         # margin between a frame's arrival (+DDS_RX) and the consumer's start: receive path of the
                     # consumer host (NIC interrupt moderation, kernel, Cyclone receive thread).  Was 300 until
                     # 2026-10-19 evening: with 425 us of real slack one read of 518 missed its frame (TBBIG24).

def wire_us(nbytes):
    """transmission time of one message on a 1 Gbit/s link, IP fragments included (1500-byte frames)."""
    frames = math.ceil(nbytes / 1472)
    return math.ceil((nbytes + frames * 42) * 8 / 1000)   # 42 = eth+ip+udp overhead per frame


def make_instance(T_ctrl=50 * MS, T_sim=25 * MS):
    tasks = {}
    def task(name, T, C, cu):
        tasks[name] = Task(name, T, C, cu)
    # WCET = max observed exec in logs/dag/FINAL, rounded up to ms, + DDS receive cost folded in
    task("dag",    100 * MS, 1 * MS, "es1:c0")      # harness: objects + route at slot 0
    task("track",  100 * MS, 2 * MS, "es2:c2")
    task("pred",   100 * MS, 1 * MS, "es2:c3")
    task("cruise", 100 * MS, 2 * MS, "es1:c2")
    task("vs",     100 * MS, 5 * MS, "es1:c3")
    task("pv",     100 * MS, 2 * MS, "es1:c4")
    task("ctrl",   T_ctrl,   3 * MS, "es3:c2")
    task("gate",   100 * MS, 1 * MS, "es3:c3")
    task("sim",    T_sim,    1 * MS, "es3:c4")
    flows = {
        # name: (src, dst, bytes, route)
        "f_obj":  ("dag",  "track",  2000, ES1_TO_ES2),   # detected objects (harness -> tracker)
        "f_pred": ("pred", "cruise", 5800, ES2_TO_ES1),   # predicted objects
        "f_traj": ("pv",   "ctrl",   8100, ES1_TO_ES3),   # validated trajectory
        "f_odom": ("sim",  "cruise", 2400, ES3_TO_ES1),   # odometry + accel + steering (3 small msgs)
    }
    fl = {}
    for name, (src, dst, nbytes, route) in flows.items():
        fl[name] = Flow(name, src, dst, wire_us(nbytes) + SW_PROC, tuple(route), 6)
    switch_links = frozenset(l for r in (ES2_TO_ES1, ES1_TO_ES2, ES1_TO_ES3, ES3_TO_ES1) for l in r
                             if l.startswith("s"))
    locals_ = {
        "e_tp": ("track", "pred"),
        "e_cv": ("cruise", "vs"),
        "e_vp": ("vs", "pv"),
        "e_cg": ("ctrl", "gate"),
        "e_gs": ("gate", "sim"),
        "e_sc": ("sim", "ctrl"),
    }
    return Instance(H, tasks, fl, switch_links, locals_)


def make_instance_big():
    """14 real Autoware tasks on 3 ECUs, 16 flows (2026-10-19).  The simulator is the vehicle: a SOURCE task
    (veh) publishing the sensor data; the gate's command to it is the actuator output, not a data edge, so the
    task graph is acyclic.  WCETs = max observed exec after start-up (logs/dag/TBBIG2), rounded up to ms."""
    tasks = {}
    def task(name, T, C, cu):
        tasks[name] = Task(name, T, C, cu)
    # cores: three task cores per ECU with two or three tasks per core (the paper's setting: the schedule orders
    # the jobs of one computing unit).  ES1 (4 cores x 2 threads: 0/4 1/5 2/6 3/7): housekeeping on physical core
    # 0/4, tasks on CPUs 1, 2, 3 whose siblings 5, 6, 7 stay idle; ES2: 2, 3 (siblings 10, 11 idle); ES3 (no SMT): 2, 3, 4.
    task("dag",    100 * MS, 1 * MS, "es1:c0")      # harness: objects + reference trajectory at slot 0 (housekeeping)
    task("olf",    100 * MS, 2 * MS, "es3:c3")      # object_lanelet_filter (shares core 3 with the gate); first callback 1.2 ms
    task("track",  100 * MS, 3 * MS, "es2:c2")      # first callback up to 1.6 ms
    task("pred",   100 * MS, 1 * MS, "es2:c3")
    task("cruise", 100 * MS, 3 * MS, "es1:c3")      # first callback up to 1.7 ms
    task("vs",     100 * MS, 6 * MS, "es1:c2")      # first callback up to 4.8 ms
    task("pv",     100 * MS, 3 * MS, "es1:c1")      # first callback up to 2.0 ms
    task("ctrl",   50 * MS,  4 * MS, "es3:c2")      # up to 2.6 ms
    task("gate",   100 * MS, 2 * MS, "es3:c3")      # first callback up to 1.3 ms
    task("veh",    25 * MS,  1 * MS, "es3:c4")      # simple_planning_simulator = the vehicle (sensor source)
    task("sf",     25 * MS,  1 * MS, "es1:c3")      # stop_filter
    task("sd",     100 * MS, 1 * MS, "es1:c1")      # shift_decider (10 Hz timer)
    task("cv",     100 * MS, 1 * MS, "es2:c3")      # control_validator
    task("pe",     100 * MS, 1 * MS, "es3:c4")      # planning_evaluator
    # bytes = maximum UDP datagram length of the message measured in a 40 s capture on ES1 (run TBBIG6, 2026-10-19;
    # ES2->ES3 and ES3->ES2 flows carry the same messages as the observed copies at ES1)
    flows = {
        # name: (src, dst, bytes, route)
        "f_obj":     ("dag",   "olf",    1588, ES1_TO_ES3),   # detected objects (harness -> lanelet filter)
        "f_ref":     ("dag",   "pe",     9268, ES1_TO_ES3),   # reference trajectory (harness -> planning evaluator)
        "f_olf":     ("olf",   "track",  1588, ES3_TO_ES2),   # filtered objects
        "f_pred":    ("pred",  "cruise", 8636, ES2_TO_ES1),   # predicted objects
        "f_traj":    ("pv",    "ctrl",  14712, ES1_TO_ES3),   # validated trajectory
        "f_traj_pe": ("pv",    "pe",    14712, ES1_TO_ES3),
        "f_traj_cv": ("pv",    "cv",    14712, ES1_TO_ES2),
        "f_odom":    ("veh",   "sf",      804, ES3_TO_ES1),   # raw odometry
        "f_accel":   ("veh",   "cruise",  452, ES3_TO_ES1),   # acceleration
        "f_gear":    ("veh",   "sd",      104, ES3_TO_ES1),   # gear report
        "f_ctrl":    ("ctrl",  "sd",      168, ES3_TO_ES1),   # control command
        "f_sd":      ("sd",    "gate",    104, ES1_TO_ES3),   # gear command (104 B; the 988 B of 10-19 was a rosout message of the same process)
        "f_sf_ctrl": ("sf",    "ctrl",    836, ES1_TO_ES3),   # filtered odometry
        "f_sf_pe":   ("sf",    "pe",      836, ES1_TO_ES3),
        "f_sf_cv":   ("sf",    "cv",      836, ES1_TO_ES2),
        "f_ptraj":   ("ctrl",  "cv",     4516, ES3_TO_ES2),   # predicted trajectory of the MPC
        "f_pred_pe": ("pred",  "pe",     8636, ES2_TO_ES3),
    }
    # two traffic classes (2026-10-19): the queue of a flow is decided by its CONSUMER task, because the hosts can only
    # classify by the destination port (= the consumer's DDS participant port; Cyclone sends from ephemeral ports).
    # Inputs of the control tasks (sf, sd, ctrl, gate) go to PCP 7, everything else (perception, planning,
    # monitoring) to PCP 6.
    fl = {}
    FLOW_BYTES.clear()
    for name, (src, dst, nbytes, route) in flows.items():
        FLOW_BYTES[name] = nbytes
        fl[name] = Flow(name, src, dst, wire_us(nbytes) + SW_PROC, tuple(route), 7 if dst in Q7_CONSUMERS else 6)
    switch_links = frozenset(l for r in ALL_ROUTES for l in r if l.startswith("s"))
    locals_ = {
        "e_tp": ("track", "pred"),
        "e_cv": ("cruise", "vs"),
        "e_vp": ("vs", "pv"),
        "e_cg": ("ctrl", "gate"),
        "e_sfc": ("sf", "cruise"),
        "e_sfv": ("sf", "vs"),
        "e_vc": ("veh", "ctrl"),        # steering report, acceleration
        "e_dc": ("dag", "cruise"),      # reference trajectory
        "e_vpe": ("veh", "pe"),         # acceleration
    }
    return Instance(H, tasks, fl, switch_links, locals_)


Q7_CONSUMERS = frozenset({"sf", "sd", "ctrl", "gate"})
FLOW_BYTES = {}      # flow name -> message bytes of the last make_instance_big() (exported to the JSON for analyze_cap)
# fixed Cyclone participant indices per host (user unicast port = 7411 + 2*index); the map loaders stay "auto" (0..)
PARTICIPANT_INDEX = {"cnc": {"cruise": 20, "vs": 21, "pv": 22, "sf": 23, "sd": 24, "dag": 25},
                     "es2": {"track": 20, "pred": 21, "cv": 22, "obs": 23},
                     "rs":  {"olf": 20, "ctrl": 21, "gate2": 22, "sim": 23, "pe": 24, "obs": 25}}
CFG_DIR = {"cnc": "/exp/distributed_tt/cfg", "es2": "/ws/cfg", "rs": "/ws/cfg"}


def dds_port(host, role):
    return 7411 + 2 * PARTICIPANT_INDEX[host][role]


def make_chains_big():
    """L = sum of the distinct periods on the chain (WATERS convention); sensor -> actuator chains end at gate."""
    return [
        ("E1", ["dag", "olf", "track", "pred", "cruise", "vs", "pv", "ctrl", "gate"],
               ["f_obj", "f_olf", "e_tp", "f_pred", "e_cv", "e_vp", "f_traj", "e_cg"], 150 * MS),
        ("E2", ["veh", "sf", "ctrl", "gate"], ["f_odom", "f_sf_ctrl", "e_cg"], 175 * MS),
        ("E3", ["veh", "sf", "cruise", "vs", "pv", "ctrl", "gate"], ["f_odom", "e_sfc", "e_cv", "e_vp", "f_traj", "e_cg"], 175 * MS),
        ("E4", ["veh", "sd", "gate"], ["f_gear", "f_sd"], 175 * MS),
        ("E5", ["ctrl", "sd", "gate"], ["f_ctrl", "f_sd"], 150 * MS),
        ("E6", ["pv", "ctrl", "cv"], ["f_traj", "f_ptraj"], 150 * MS),
        ("E7", ["veh", "sf", "pe"], ["f_odom", "f_sf_pe"], 125 * MS),
        ("E8", ["pred", "pe"], ["f_pred_pe"], 100 * MS),
        ("E9", ["veh", "cruise", "vs", "pv", "ctrl", "gate"], ["f_accel", "e_cv", "e_vp", "f_traj", "e_cg"], 175 * MS),
    ]


def make_chains(L1, L2, L3):
    """chain = (name, tasks, edges, L)"""
    return [
        ("E1", ["dag", "track", "pred", "cruise", "vs", "pv", "ctrl", "gate", "sim"],
               ["f_obj", "e_tp", "f_pred", "e_cv", "e_vp", "f_traj", "e_cg", "e_gs"], L1),
        ("E2", ["sim", "ctrl"], ["e_sc"], L2),
        ("E3", ["sim", "cruise"], ["f_odom"], L3),
    ]


# --------------------------------------------------------------------------------------------------
# JLD sets: entries, guaranteed source, DA guarantee
# --------------------------------------------------------------------------------------------------
def edge_ends(inst, e):
    if e in inst.flows:
        return inst.flows[e].src, inst.flows[e].dst
    return inst.locals[e]


def entry(psi, inst, e, l):
    """Psi(e, l) for any integer l (periodic extension: Psi(e, l - n_j) = Psi(e, l) - n_i)."""
    src, dst = edge_ends(inst, e)
    ni, nj = inst.n(src), inst.n(dst)
    shift = 0
    while l < 0:
        l += nj
        shift -= ni
    while l >= nj:
        l -= nj
        shift += ni
    return psi.get((e, l), -1) + shift


def gamma(psi, inst, chain, l):
    """guaranteed source of sink job l of the chain (may be negative)."""
    _, tasks, edges, _ = chain
    idx = l
    for e in reversed(edges):
        idx = entry(psi, inst, e, idx)
    return idx


def theta(inst, chain, l):
    _, tasks, edges, L = chain
    d = (l + 1) * inst.tasks[tasks[-1]].T
    T1 = inst.tasks[tasks[0]].T
    # DA <= L  <=>  d - r_gamma <= L  <=>  gamma >= ceil((d - L) / T1)
    return -((L - d) // T1)


def da_guaranteed(psi, inst, chains):
    for ch in chains:
        for l in range(inst.n(ch[1][-1])):
            if gamma(psi, inst, ch, l) < theta(inst, ch, l):
                return False
    return True


def is_jld_set(psi, inst):
    """entries non-decreasing in the consumer index, >= -1."""
    for (e, l), k in psi.items():
        if k < -1:
            return False
        if l > 0 and psi.get((e, l - 1), -1) > k:
            return False
    return True


# --------------------------------------------------------------------------------------------------
# Generate: the construction of the minimal DA-guaranteed JLD sets
# --------------------------------------------------------------------------------------------------
LOG_CAP = 200          # keep only the first entries of the generator's log (10-30)


@dataclass
class GenStats:
    nodes: int = 0
    checks: int = 0
    rejected: int = 0
    completed: int = 0
    nonminimal: int = 0
    raised: int = 0
    lowered: int = 0
    log: list = field(default_factory=list)


class Generator:
    def __init__(self, inst, chains, check=True, verbose=False, order="old"):
        self.inst, self.chains, self.verbose = inst, chains, verbose
        self.check = check
        self.order = order     # enumeration order of the candidates at a job: "old" (weakest first, the paper's
                               # listing) or "fresh" (freshest first); the set of outputs is the same
        self.tb0, ok = build(inst, [])
        assert ok, "table without JLDs is inconsistent"
        self.follows = {}      # (edge, consumer job) -> max Follows (>= -1)
        for e in list(inst.flows) + list(inst.locals):
            src, dst = edge_ends(inst, e)
            for l in range(inst.n(dst)):
                c = candidates(inst, self.tb0, e, l)
                self.follows[(e, l)] = max(c) if c else -1
        self._reach = {}
        self.stats = GenStats()
        self.out = []

    # reach_E(tau_{q,k}): source index reached with the freshest entries all the way
    def reach(self, chain, q, k):
        name, tasks, edges, _ = chain
        key = (name, q, k)
        if key in self._reach:
            return self._reach[key]
        if q == 0:
            r = k
        else:
            e = edges[q - 1]
            nq = self.inst.n(tasks[q])
            shift = 0
            kk = k
            while kk < 0:
                kk += nq
                shift -= 1
            m = self.follows[(e, kk)]
            n_prev = self.inst.n(tasks[q - 1])
            n_src = self.inst.n(tasks[0])
            # job kk of task q is job k shifted by `shift` hyperperiods; producer index shifts by n_prev per hp
            m_shifted = m + shift * n_prev
            r = self.reach(chain, q - 1, m_shifted) if m_shifted >= 0 else self.reach(chain, q - 1, m_shifted % n_prev) - n_src * ((-m_shifted + n_prev - 1) // n_prev)
            # the line above: reach of a previous-hp job = reach of the same job in this hp minus n_src per hp
        self._reach[key] = r
        return r

    def guaranteed(self, psi, chain, q, k):
        """source index guaranteed from job k of task q under the entries of psi, every entry not in psi at its
        smallest value (-1: the previous hyperperiod's last job) -- the path "with every entry not yet chosen at
        the smallest value it may take" of case (i)."""
        name, tasks, edges, _ = chain
        idx = k
        for qq in range(q, 0, -1):
            idx = entry(psi, self.inst, edges[qq - 1], idx)
        return idx

    def items(self):
        """decision order: chain by chain, from the sink task toward the source, jobs in index order."""
        seq = []
        for ch in self.chains:
            name, tasks, edges, L = ch
            for q in range(len(tasks) - 1, 0, -1):
                for k in range(self.inst.n(tasks[q])):
                    seq.append((ch, q, k))
        return seq

    def run(self):
        seq = self.items()
        req = {}        # (chain name, q, k) -> required source index
        for ch in self.chains:
            name, tasks, edges, L = ch
            for l in range(self.inst.n(tasks[-1])):
                th = theta(self.inst, ch, l)
                req[(name, len(tasks) - 1, l)] = th
                if th > self.reach(ch, len(tasks) - 1, l):
                    self.stats.log.append(f"{name}: sink job {l} needs source index {th} > reach {self.reach(ch, len(tasks)-1, l)}: no DA-guaranteed set")
                    return []
        checker = Checker(self.inst, fifo=True) if self.check else None
        self._search(0, seq, {}, req, checker)
        # minimality: a completed set whose entries were raised for a later chain can be non-minimal; lower it
        # (one entry at a time while DA stays guaranteed: a weaker set is never rejected by the check), then dedupe
        final, seen = [], set()
        for psi in self.out:
            if not self.minimal(psi):
                self.stats.nonminimal += 1
                psi = self.lower(psi)
            key = tuple(sorted(psi.items()))
            if key not in seen:
                seen.add(key)
                final.append(psi)
        return final

    def lower(self, psi):
        psi = dict(psi)
        changed = True
        while changed:
            changed = False
            for (e, l), k in sorted(psi.items()):
                if k <= -1:
                    continue
                p2 = dict(psi)
                p2[(e, l)] = k - 1
                if is_jld_set(p2, self.inst) and da_guaranteed(p2, self.inst, self.chains):
                    psi = p2
                    self.stats.lowered += 1
                    changed = True
                    break
        assert self.minimal(psi)
        return psi

    def _pass_req(self, req, chain, q, k, value):
        """hand `value` to job k of task q of the chain (k may be -1: previous hp's last job, shifted)."""
        name, tasks, edges, L = chain
        nq = self.inst.n(tasks[q])
        n_src = self.inst.n(tasks[0])
        kk, shift = k, 0
        while kk < 0:
            kk += nq
            shift += 1
        key = (name, q, kk)
        new = value + shift * n_src
        old = req.get(key)
        req[key] = new if old is None else max(old, new)
        return key, old

    def _search(self, i, seq, psi, req, checker):
        self.stats.nodes += 1
        if i == len(seq):
            self.out.append(dict(psi))
            self.stats.completed += 1
            if self.verbose:
                print("complete:", fmt(psi))
            return
        ch, q, k = seq[i]
        name, tasks, edges, L = ch
        e = edges[q - 1]
        prev_task = tasks[q - 1]
        n_prev = self.inst.n(prev_task)
        n_src = self.inst.n(tasks[0])
        need = req.get((name, q, k), -10 ** 9)
        inherited = psi.get((e, k - 1), -1) if k > 0 else -1
        already = psi.get((e, k))

        def reach_prev(kp):           # reach of producer job kp (kp may be -1)
            if kp >= 0:
                return self.reach(ch, q - 1, kp)
            return self.reach(ch, q - 1, n_prev - 1) - n_src

        maxf = self.follows[(e, k)]
        if already is not None:       # decided by an earlier chain through the same edge
            # case (i) for a fixed entry: the requirement is met with it and no further JLD upstream
            if self.guaranteed(psi, ch, q, k) >= need:
                self._continue(i, seq, psi, req, checker, ch, q, k, already)
                return
            # otherwise keep it (requirement handed upstream) or raise it: a stronger entry serves both chains;
            # the deeper entries of the earlier chain may then be non-minimal -> lowered in run()
            cands = [kp for kp in range(already, maxf + 1) if reach_prev(kp) >= need]
            if not cands:
                self.stats.log.append(f"{name}: job {k} of {tasks[q]}: entry {e}({already}) fixed by an earlier chain "
                                      f"reaches {reach_prev(already)} < required {need}, no stronger candidate")
                return
            if q - 1 == 0:            # case (ii): source task -> smallest candidate only
                cands = cands[:1]
            for kp in (cands if self.order == "old" else reversed(cands)):
                c2 = checker
                if kp != already:
                    self.stats.raised += 1
                    c2 = checker.copy() if checker is not None else None
                    if c2 is not None:
                        self.stats.checks += 1
                        if not (c2.add_jld(e, kp, k) and c2.run()):
                            self.stats.rejected += 1
                            if len(self.stats.log) < LOG_CAP:      # formatting psi per rejection dominated the search
                                self.stats.log.append(f"rejected: {fmt(psi)} + {e}({kp},{k}) [raise]")
                            if self.order == "old":
                                break         # larger candidates are stronger: not tried
                            continue
                psi[(e, k)] = kp
                self._continue(i, seq, psi, req, c2, ch, q, k, kp)
                psi[(e, k)] = already
            return
        # case (i): the requirement is met with the inherited entry and every entry not yet chosen at the
        # smallest value it may take (no further JLD needed on this path) -> no other candidate
        p2 = dict(psi)
        if inherited >= 0:
            p2[(e, k)] = inherited
        if self.guaranteed(p2, ch, q, k) >= need:
            psi[(e, k)] = inherited
            self._continue(i, seq, psi, req, checker, ch, q, k, inherited)
            del psi[(e, k)]
            return
        # candidates: the inherited entry itself (requirement handed upstream) and every fresher Follows entry
        # through which the requirement can still be met
        cands = [kp for kp in range(inherited, maxf + 1) if reach_prev(kp) >= need]
        if not cands:
            self.stats.log.append(f"{name}: job {k} of {tasks[q]} has no candidate meeting {need}")
            return
        if q - 1 == 0:                # case (ii): source task -> smallest candidate only
            cands = cands[:1]
        for kp in (cands if self.order == "old" else reversed(cands)):   # case (iii): one branch per candidate
            c2 = checker
            if kp > inherited and kp >= 0:        # a new JLD (the inherited one is implied by job k-1's)
                c2 = checker.copy() if checker is not None else None
                if c2 is not None:
                    self.stats.checks += 1
                    if not (c2.add_jld(e, kp, k) and c2.run()):
                        self.stats.rejected += 1
                        if len(self.stats.log) < LOG_CAP:
                            self.stats.log.append(f"rejected: {fmt(psi)} + {e}({kp},{k})")
                        if self.order == "old":
                            break     # larger candidates are stronger: not tried
                        continue
            psi[(e, k)] = kp
            self._continue(i, seq, psi, req, c2, ch, q, k, kp)
            del psi[(e, k)]

    def _continue(self, i, seq, psi, req, checker, ch, q, k, kp):
        name, tasks, edges, L = ch
        need = req.get((name, q, k))
        undo = None
        if need is not None and q - 1 >= 1:   # the producer job carries the requirement onward (not for the source task)
            undo = self._pass_req(req, ch, q - 1, kp, need)
        self._search(i + 1, seq, psi, req, checker)
        if undo is not None:
            key, old = undo
            if old is None:
                del req[key]
            else:
                req[key] = old

    def minimal(self, psi):
        for (e, l), k in list(psi.items()):
            if k <= -1:
                continue
            p2 = dict(psi)
            p2[(e, l)] = k - 1
            if is_jld_set(p2, self.inst) and da_guaranteed(p2, self.inst, self.chains):
                return False
        return True


def fmt(psi):
    return ", ".join(f"{e}({k}->{l})" for (e, l), k in sorted(psi.items()) if k >= 0) or "{}"


def one_to_one(psi, inst, gen):
    """10-21: on every edge whose producer and consumer have the SAME period, raise the entry of consumer job l to l
    (job l reads the producer job of its own period) wherever that read is timing-feasible (in Follows).  Every job
    of such a consumer then has new input and publishes once per job, so that the RTPS sequence number of its
    messages equals the job index plus a constant (sequence-number attribution in analyze_cap.py).  A raised entry
    is a fresher read, so the set stays DA-guaranteed (Lemma up); the Check / CP-SAT decide schedulability."""
    psi = dict(psi)
    for e in list(inst.flows) + list(inst.locals):
        src, dst = edge_ends(inst, e)
        if inst.tasks[src].T != inst.tasks[dst].T:
            continue
        for l in range(inst.n(dst)):
            if gen.follows.get((e, l), -1) >= l:
                psi[(e, l)] = max(psi.get((e, l), -1), l)
    return psi


def jld_list(psi):
    return [(e, k, l) for (e, l), k in sorted(psi.items()) if k >= 0]


# --------------------------------------------------------------------------------------------------
# exact scheduler (CP-SAT) with testbed constraints
# --------------------------------------------------------------------------------------------------
STRICT_FILTER = None       # 10-25: optional predicate edge-name -> bool limiting consistent_reads="strict" to some edges
# 10-25 (TBBIG3_45): producers that send their (MB-sized, IP-fragmenting, unshaped) samples synchronously INSIDE the job: the
# job's WCET includes the transmission (rof_top: 10 ms of work + ~59 ms of sending), so the sample can be complete at the
# consumer as early as start + transmission time -- not after the modelled hops behind the job.  For such flows the strict
# "not yet" rule uses that earliest completion (start + flow length) instead of the modelled arrival.
SYNC_SEND_SRC = set()
# earliest completion of such a sample = producer WCET end minus this margin (the send happens at the END of the job: rof_top
# 10 ms of work + ~59 ms of sending; actual job lengths 67-71 ms of a 72-ms WCET), never earlier than start + transmission
SYNC_EARLY = 15000
# 10-25 (BIG3 plan 7.1, step C): two properties of the deployment that the plain model lacks (NOT the in-job-send rules):
# LOCAL_GUARD[e] (us): a local edge carrying a large sample between two PROCESSES on one host is visible to the consumer only
#   after the receiving process has read and reassembled it (5-MB cloud g_lidarpre_top -> rof_top: 1-2 ms; TBBIG3G_3 missed
#   17 % of the clouds with a 1.4-ms gap) -> consumer start >= producer start + WCET + guard on the same-cycle read.
# UNSHAPED_SRC: senders whose frames are not held by the host shaper (point clouds ride the always-open class 5: their IP
#   fragments carry no port, make_cfg leaves them unclassified) -- such frames can arrive as early as producer start + train
#   length, which the strict "not yet visible" rule must use instead of the modelled (late) hops.
LOCAL_GUARD = {}
UNSHAPED_SRC = set()
# 10-28 (TBBIG3IW3_1): FLOW_EXTRA[flow] = (tx_extra_us, guard_extra_us) for big samples.  A 3-MB cloud is serialised and
# handed to the kernel at ~4.6 ms/MB before its first fragment can leave (the train of rof_top -> g_grid started ~14 ms
# after the modelled instant), and a 2000-fragment train completes with several ms of jitter; without these terms g_grid
# started ~2 ms after the modelled completion and concat found the top cloud missing in ~6 % of the cycles.
FLOW_EXTRA = {}
# 10-25 (plan 7.1 C): DA_SPAN = [(edge, src, dst)] equal-period edges of the chains judged against L.  With consistent reads
# a chain's data age is  s_sink - s_source + C_sink + T * (#previous-cycle reads), i.e. the sum over its edges of
# s_dst - s_src + T * (1 - rd).  DA_W weights that sum in the objective: PREFER_W alone only minimised the NUMBER of
# previous-cycle reads, not where the forced ones fall (big3g: S1 223 ms where 175 was possible).
DA_SPAN = []
DA_W = 100
# 10-25 (TBBIG3G_12 WCETs): CHAIN_L = [(name, edges, C_sink, L)] judged chains whose tasks all have period hp (one job
# each): their data age is EXACTLY sum(span_e) + C_sink, so L is a hard constraint.  The span sum in the objective alone
# traded one chain for the others (Q1 261/200 ms while ~170 was possible).
CHAIN_L = []
PREFER_W = 10_000_000      # objective weight of one previous-cycle read on a preferred edge (> any sum of start times)
FLOW_W = 10                # objective weight per us of first-hop -> last-hop time of a compacted flow


def schedule(inst, jlds, send_at_finish=True, ms_grid=True, time_limit=60.0, compact=True, consistent_reads=False,
             prefer_same_cycle=None, compact_flows=None, on_solution=None):
    from ortools.sat.python import cp_model
    tb, ok = build(inst, jlds)
    if not ok:
        return None, "table inconsistent"
    m = cp_model.CpModel()
    s = {n: m.NewIntVar(tb.est[n], tb.lst[n], n) for n in tb.est}
    iv = {n: m.NewIntervalVar(s[n], tb.dur[n], s[n] + tb.dur[n], "i" + n) for n in tb.est}
    for u in tb.out:
        for v, w in tb.out[u]:
            m.Add(s[v] >= s[u] + w)
    for r, chains in resources(inst).items():
        m.AddNoOverlap([iv[x] for ch in chains for x in ch])
    for f, g, sh, pf, pg in coupled(inst):
        for kf in range(inst.nf(f.name)):
            for kg in range(inst.nf(g.name)):
                b = m.NewBoolVar(f"o_{f.name}{kf}_{g.name}{kg}")
                for p in sh:
                    m.Add(s[hop(f.name, kf, p)] + f.length <= s[hop(g.name, kg, p)]).OnlyEnforceIf(b)
                    m.Add(s[hop(g.name, kg, p)] + g.length <= s[hop(f.name, kf, p)]).OnlyEnforceIf(b.Not())
                # FIFO: the frame ahead must enter the first shared queue STRICTLY earlier (frames arriving in the
                # same microsecond are enqueued in an order the schedule cannot rely on)
                m.Add(s[hop(f.name, kf, pf)] + f.length + 1 <= s[hop(g.name, kg, pg)] + g.length).OnlyEnforceIf(b)
                m.Add(s[hop(g.name, kg, pg)] + g.length + 1 <= s[hop(f.name, kf, pf)] + f.length).OnlyEnforceIf(b.Not())
    # testbed: job starts on the ms grid (tt_load tables are in ms)
    if ms_grid:
        for t in inst.tasks.values():
            for k in range(inst.n(t.name)):
                m.AddModuloEquality(0, s[job(t.name, k)], MS)
    # testbed without host TAS: a frame leaves the ECU when the job finishes (+ DDS cost); a job with several
    # flows sends them back to back, so each first hop starts within the burst window after the finish
    if send_at_finish:
        for f in inst.flows.values():
            burst = sum(g.length for g in inst.flows.values() if g.src == f.src)
            tx_x = FLOW_EXTRA.get(f.name, (0, 0))[0]
            for k in range(inst.nf(f.name)):
                m.Add(s[hop(f.name, k, f.route[0])] >= s[job(f.src, k)] + inst.tasks[f.src].C + DDS_TX + tx_x)
                m.Add(s[hop(f.name, k, f.route[0])] <= s[job(f.src, k)] + inst.tasks[f.src].C + DDS_TX + tx_x + burst)
    # testbed: the consumer sees the data only DDS_RX after the last hop; GUARD absorbs rx jitter
    for e, k, l in jlds:
        if e in inst.flows:
            f = inst.flows[e]
            m.Add(s[job(f.dst, l)] >= s[hop(e, k, f.route[-1])] + f.length + DDS_RX + GUARD + FLOW_EXTRA.get(e, (0, 0))[1])
    # 10-25 (BIG3, TBBIG3_25..27): an event-driven consumer (twist2accel, ...) publishes only when a NEW input arrived since its
    # previous job.  With the induced reads of a JLD-free table, sf.0 ran before t2a.0 but sf.1 after t2a.1, so t2a.0 found two
    # new messages and t2a.1 none (t2a flows 41.5 %).  consistent_reads: on every edge whose producer and consumer have the SAME
    # period, one boolean per edge fixes the read offset for ALL jobs: either every consumer job l starts after producer job l's
    # output is available (reads l), or every consumer job l starts before producer job l starts (and after job l-1's output is
    # available, cyclically), so it reads l-1.  Either way each consumer job finds exactly one new message (all jobs stay in
    # their period windows).  Remote edges use the frame's arrival (+ DDS_RX + GUARD) and, for "not yet", the first hop.
    rd_vars = {}
    if consistent_reads:
        for e in list(inst.flows) + list(inst.locals):
            if e in inst.flows:
                src, dst = inst.flows[e].src, inst.flows[e].dst
            else:
                src, dst = inst.locals[e]
            if inst.tasks[src].T != inst.tasks[dst].T:
                continue
            n = inst.n(src)
            b = m.NewBoolVar(f"rd_{e}")
            rd_vars[e] = b
            for l in range(n):
                if e in inst.flows:
                    f = inst.flows[e]
                    g_x = FLOW_EXTRA.get(e, (0, 0))[1]
                    arr = s[hop(e, l, f.route[-1])] + f.length + DDS_RX + GUARD + g_x
                    lp = (l - 1) % n
                    arr_prev = s[hop(e, lp, f.route[-1])] + f.length + DDS_RX + GUARD + g_x - (inst.hp if l == 0 else 0)
                    not_yet = s[hop(e, l, f.route[0])]
                    after_end = s[hop(e, l, f.route[-1])] + f.length + DDS_RX       # earliest the new frame can be seen
                    if src in UNSHAPED_SRC:
                        after_end = s[job(src, l)] + f.length + DDS_RX              # leaves as soon as the job hands it over
                    if src in SYNC_SEND_SRC:
                        # sent from inside the producer's job: complete no earlier than start + transmission time and no later
                        # than the producer's WCET end (the modelled hops behind the job are later than reality)
                        after_end = s[job(src, l)] + max(f.length, inst.tasks[src].C - SYNC_EARLY)
                        arr = s[job(src, l)] + inst.tasks[src].C + DDS_RX + GUARD
                        arr_prev = s[job(src, lp)] + inst.tasks[src].C + DDS_RX + GUARD - (inst.hp if l == 0 else 0)
                else:
                    arr = s[job(src, l)] + inst.tasks[src].C + LOCAL_GUARD.get(e, 0)
                    arr_prev = None              # producer job l-1 finished by its deadline <= consumer job l's release
                    not_yet = s[job(src, l)]
                    after_end = s[job(src, l)]   # the producer cannot publish before it starts
                m.Add(s[job(dst, l)] >= arr).OnlyEnforceIf(b)
                # (a local pair whose WCETs exceed the period must overlap -- e.g. dc_top 53 + rof_top 72 > 100 ms -- strict
                # would be infeasible there; such pairs keep the plain "starts before the producer" rule)
                fits = e in inst.flows or inst.tasks[src].C + inst.tasks[dst].C <= inst.tasks[dst].T
                if consistent_reads == "strict" and fits and (STRICT_FILTER is None or STRICT_FILTER(e)):
                    # 10-25 (TBBIG3_33): tt_load keeps taking new messages for the WHOLE job (spin_all), so "starts before
                    # the producer" is not enough -- occ_obs (start 1 ms) published inside occ_grid's job (0-20 ms) and the
                    # grid's exact-time synchronizer completed the newer stamp first and dropped the older one (grid 5.6 of
                    # 10 Hz).  strict: the new value may become visible only after the consumer job's WCET end.
                    m.Add(after_end >= s[job(dst, l)] + inst.tasks[dst].C).OnlyEnforceIf(b.Not())
                else:
                    m.Add(s[job(dst, l)] + 1 <= not_yet).OnlyEnforceIf(b.Not())
                if arr_prev is not None:
                    m.Add(s[job(dst, l)] >= arr_prev).OnlyEnforceIf(b.Not())
    # 10-25 (data age): with consistent_reads every equal-period edge reads either the same cycle (rd=1) or the previous one
    # (rd=0, +one period of age).  prefer_same_cycle = edges (e.g. all chain edges): every previous-cycle read on them costs
    # PREFER_W in the objective, far above the compact term, so the solver keeps chain hops in order within a cycle wherever
    # the constraints allow (big3zd: E2 = 13 hops x ~one period = 774 ms).
    pen = [1 - rd_vars[e] for e in (prefer_same_cycle or ()) if e in rd_vars]
    # 10-25: compact_flows = flows whose frames should cross the network as fast as possible (first hop -> last hop).  The
    # compact term only pulls JOB starts early; hop times were free, so a frame could sit in a switch for most of a period
    # (big3zf: pv -> ctrl 73 ms first hop -> arrival for an 11-KB frame), and the GCL opens its windows exactly there.
    fl = [s[hop(fn, k, inst.flows[fn].route[-1])] - s[hop(fn, k, inst.flows[fn].route[0])]
          for fn in (compact_flows or ()) if fn in inst.flows for k in range(inst.nf(fn))]
    span = [s[job(dst, 0)] - s[job(src, 0)] + inst.tasks[src].T * (1 - rd_vars[e]) for e, src, dst in DA_SPAN if e in rd_vars]
    span_of = {e: s[job(dst, 0)] - s[job(src, 0)] + inst.tasks[src].T * (1 - rd_vars[e]) for e, src, dst in DA_SPAN if e in rd_vars}
    for name, edges, c_sink, L in CHAIN_L:
        if all(e in span_of for e in edges):
            m.Add(sum(span_of[e] for e in edges) + c_sink <= L)
    if compact:
        starts = sum(s[job(t.name, k)] for t in inst.tasks.values() for k in range(inst.n(t.name)))
        m.Minimize(PREFER_W * sum(pen) + DA_W * sum(span) + FLOW_W * sum(fl) + starts if (pen or fl or span) else starts)
    elif pen:
        m.Minimize(sum(pen))
    sol = cp_model.CpSolver()
    sol.parameters.max_time_in_seconds = time_limit
    sol.parameters.num_workers = CP_WORKERS
    if on_solution is None:
        st = sol.Solve(m)
    else:
        # sim v2: every improving solution is handed to on_solution(sched); the search stops at the first one it
        # accepts, and that solution is returned (not the solver's last one)
        hit = {}

        class _CB(cp_model.CpSolverSolutionCallback):
            def on_solution_callback(self):
                if hit:
                    return
                cand = {n: self.Value(s[n]) for n in s}
                if on_solution(cand):
                    hit["sched"] = cand
                    self.StopSearch()
        st = sol.Solve(m, _CB())
        if hit:
            return hit["sched"], "ACCEPTED"
    if st in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return {n: sol.Value(s[n]) for n in s}, sol.StatusName(st)
    return None, sol.StatusName(st)


def verify(inst, jlds, sched):
    """independent re-check of a schedule: S1-S4 and every JLD."""
    errs = []
    for t in inst.tasks.values():
        for k in range(inst.n(t.name)):
            st = sched[job(t.name, k)]
            if not (k * t.T <= st and st + t.C <= (k + 1) * t.T):
                errs.append(f"S1 {job(t.name,k)} start {st}")
    for r, chains in resources(inst).items():
        rows = sorted((sched[x], x) for ch in chains for x in ch)
        for (a, x), (b, y) in zip(rows, rows[1:]):
            if a + (inst.tasks[x.split('.')[0]].C if '@' not in x else inst.flows[x.split('.')[0]].length) > b:
                errs.append(f"S2 overlap on {r}: {x} {y}")
    for e, k, l in jlds:
        if e in inst.flows:
            f = inst.flows[e]
            avail = sched[hop(e, k, f.route[-1])] + f.length + DDS_RX
            if avail > sched[job(f.dst, l)]:
                errs.append(f"JLD {e}({k}->{l}) not realized: avail {avail} > start {sched[job(f.dst,l)]}")
        else:
            src, dst = inst.locals[e]
            if sched[job(src, k)] + inst.tasks[src].C > sched[job(dst, l)]:
                errs.append(f"JLD {e}({k}->{l}) not realized")
    return errs


def measured_reads_and_da(inst, chains, sched):
    """rd and data age of the schedule itself (model-side prediction, before the testbed run)."""
    def avail(e, k):
        if e in inst.flows:
            f = inst.flows[e]
            return sched[hop(e, k % inst.nf(e), f.route[-1])] + f.length + (k // inst.nf(e)) * inst.hp
        src, _ = inst.locals[e]
        return sched[job(src, k % inst.n(src))] + inst.tasks[src].C + (k // inst.n(src)) * inst.hp
    out = {}
    for name, tasks, edges, L in chains:
        for l in range(inst.n(tasks[-1])):
            idx, shift = l, 0
            path = [(tasks[-1], l)]
            for q in range(len(tasks) - 1, 0, -1):
                e = edges[q - 1]
                src = tasks[q - 1]
                start = sched[job(tasks[q], idx)] + shift * inst.hp
                # latest producer job whose output is available at `start`
                # 10-25: search relative to the consumer's own hyperperiod.  The old window [-3 hp, +1 hp) was absolute: on
                # long chains (E2: 13 hops of ~one period each) the walk went past -3 hp, nothing matched, and the fallback
                # -3n picked a job NEWER than the consumer -> planned DA 274 ms printed where the table really gives 774 ms.
                best = None
                lo = (shift - 3) * inst.n(src)
                for kk in range(lo, (shift + 1) * inst.n(src)):
                    if avail(e, kk) + (DDS_RX if e in inst.flows else 0) <= start:
                        best = kk
                if best is None:
                    best = lo
                kk = best
                sh = kk // inst.n(src)
                kk = kk - sh * inst.n(src)
                idx, shift = kk, sh            # `best` is an absolute index: sh is the hp of that job
                path.append((src, idx + shift * inst.n(src)))
            src_task = tasks[0]
            da = sched[job(tasks[-1], l)] + inst.tasks[tasks[-1]].C - (sched[job(src_task, idx)] + shift * inst.hp)
            out[(name, l)] = (da, L, path)
    return out


# --------------------------------------------------------------------------------------------------
# export
# --------------------------------------------------------------------------------------------------
HOST = {"es1": "cnc", "es2": "es2", "es3": "rs"}
ROLE = {"track": "track", "pred": "pred", "cruise": "cruise", "vs": "vs", "pv": "pv",
        "ctrl": "ctrl", "gate": "gate2", "sim": "sim", "veh": "sim",
        "olf": "olf", "sf": "sf", "sd": "sd", "cv": "cv", "pe": "pe",
        # BIG2 (10-21): the rest of the planning-simulator data path (chain_node_big2.inc)
        "bpp": "bpp", "bvp": "bvp", "ebs": "ebs", "popt": "popt", "mvp": "mvp", "ss": "ss", "evls": "evls",
        "soc": "soc", "ldc": "ldc", "aeb": "aeb", "omtm": "omtm"}
# BIG2 roles get fixed participant indices too (31.., 30 is make_cfg's diagnostic index); the old entries are unchanged
# so that the 14-task configs (TBBIG26..30) regenerate identically
_BIG2_ROLES = ["olf", "track", "pred", "cruise", "vs", "pv", "sf", "sd", "cv", "pe", "ctrl", "gate2", "sim", "dag",
               "bpp", "bvp", "ebs", "popt", "mvp", "ss", "evls", "soc", "ldc", "aeb", "omtm", "mission", "env"]
for _h in ("cnc", "es2", "rs"):
    _i = 31
    for _r in _BIG2_ROLES:
        if _r not in PARTICIPANT_INDEX[_h]:
            PARTICIPANT_INDEX[_h][_r] = _i
            _i += 1
# BIG3 (10-23): sensing / localization / perception roles of the rosbag instance (big3_instance.py); role == task name;
# indices continue after the BIG2 block so that every earlier deployment regenerates identically
_BIG3_ROLES = ["dec_top", "dec_left", "dec_right", "cbs_top", "cbm_top", "dc_top", "rof_top", "cbs_left", "cbm_left", "dc_left",
               "rof_left", "cbs_right", "cbm_right", "dc_right", "rof_right", "concat", "imu", "vvc", "loc_crop", "loc_vox",
               "loc_rand", "ndt", "gyro", "ekf", "t2a", "obs_crop", "ground", "occ_raw", "occ_obs", "occ_grid", "occ_out",
               "det_vox", "det_cmap", "cluster", "shape", "dofr", "valid", "dbt", "mrg2", "mrg1", "bag", "wait3", "route3",
               # 10-25 (DAG scale-down): merged pipelines = one tt_load --group process each (chain_node role g_<name>)
               "g_lidar_top", "g_lidar_left", "g_lidar_right", "g_grid", "g_loc", "g_det", "g_plan", "g_lidarpre_top", "g_lidarpost_left", "g_lidarpost_right"]
for _r in _BIG3_ROLES:
    ROLE.setdefault(_r, _r)
for _h in ("cnc", "es2", "rs"):
    _i = max(PARTICIPANT_INDEX[_h].values()) + 1
    for _r in _BIG3_ROLES:
        if _r not in PARTICIPANT_INDEX[_h]:
            PARTICIPANT_INDEX[_h][_r] = _i
            _i += 1
# BIG3 deployments (tb3.py sets BIG3=1 before importing): every ES2 role index + 100, so that the ~45 auto-indexed
# processes of the Autoware environment launch on ES2 (indices 0..~60) never take a scheduled node's ports (10-23:
# "rtps_init: failed to create unicast sockets ... participant index 30")
if os.environ.get("BIG3"):      # Cyclone accepts participant indices <= 119: only the roles placed on ES2 in big3_instance,
    _ES2_BIG3 = ["concat", "cbs_left", "cbm_left", "dc_left", "rof_left", "cbs_right", "cbm_right", "dc_right", "rof_right",   # numbered
                 "imu", "vvc", "gyro", "ekf", "sf", "t2a", "loc_crop", "loc_vox", "loc_rand", "dbt", "mrg2", "mrg1", "olf",     # 60..97
                 "track", "pred", "ndt", "obs_crop", "ground", "occ_obs", "occ_out", "occ_raw", "occ_grid", "det_vox",         # (env3's
                 "det_cmap", "cluster", "shape", "dofr", "valid", "obs", "g_grid", "g_loc", "g_det", "g_lidarpost_left", "g_lidarpost_right"]                        # autos 0..~45)
    PARTICIPANT_INDEX["es2"] = {r: 60 + k for k, r in enumerate(_ES2_BIG3)}
    assert max(PARTICIPANT_INDEX["es2"].values()) <= 119, PARTICIPANT_INDEX["es2"]
# extra environment per role (the core comes from the task's cu)
EXTRA = {"vs": "VS_IN=/tt/traj_cruise"}
EXTRA_BIG = {"vs": "VS_IN=/tt/traj_cruise", "track": "TRACK_IN=/tt/objects_filtered", "veh": "SIM_ODOM=/tt/odom_raw"}
OBS_TOPICS = ("olf=/tt/objects_filtered=autoware_perception_msgs/msg/DetectedObjects;"
              "objs=/tt/objects_detected=autoware_perception_msgs/msg/DetectedObjects;"
              "veh=/tt/odom_raw=nav_msgs/msg/Odometry;"
              "accel=/localization/acceleration=geometry_msgs/msg/AccelWithCovarianceStamped;"
              "gearrep=/output/gear_report=autoware_vehicle_msgs/msg/GearReport;"
              "sd=/control/command/gear_cmd=autoware_vehicle_msgs/msg/GearCommand;"
              "predtraj=/controller/output/predicted_trajectory=autoware_planning_msgs/msg/Trajectory;"
              "cv=/tt/cv_status=autoware_control_validator/msg/ControlValidatorStatus;"
              "pe=/tt/pe_metrics=diagnostic_msgs/msg/DiagnosticArray")


def export_table(inst, sched, path, big=False):
    """one row per scheduled task (release offsets in ms), plus maps / observers / harness rows."""
    import csv, io
    extra_env = EXTRA_BIG if big else EXTRA
    rows = [("es2", "maps", "-", "", "MAP=/ws/map")]
    if big:
        rows = [("es2", "maps", "-", "", f"CYCLONEDDS_URI=file://{CFG_DIR['es2']}/maps.xml MAP=/ws/map"),
                ("rs", "maps", "-", "", f"CYCLONEDDS_URI=file://{CFG_DIR['rs']}/maps.xml MAP=/ws/map")]
    for t in inst.tasks:
        if t == "dag":
            continue
        task = inst.tasks[t]
        host_key, core = task.cu.split(":")
        host = HOST[host_key]
        offs = sorted(sched[job(t, k)] // MS for k in range(inst.n(t)))
        table = f"{H // MS}:" + ",".join(str(o) for o in offs)
        # big: the process is only pinned; tt_load raises its MAIN thread to SCHED_FIFO TT_PRIO itself, the DDS helper
        # threads stay normal (with chrt on the whole process they inherited FIFO 80 and blocked the first jobs)
        rt = f'TT_PRIO=80 RT="taskset -c {core[1:]}"' if big else f'RT="chrt -f 80 taskset -c {core[1:]}"'
        extra = (extra_env[t] + " " + rt) if t in extra_env else rt
        if big:   # fixed DDS participant index per process (deterministic ports for the PCP classification)
            extra = f"CYCLONEDDS_URI=file://{CFG_DIR[host]}/{ROLE[t]}.xml " + extra
        rows.append((host, ROLE[t], table, "", extra))
    if not big:
        rows.append(("rs", "obs", "-", "", 'RT="chrt -f 80 taskset -c 5"'))
        rows.append(("es2", "obs", "-", "", 'RT="chrt -f 80 taskset -c 4"'))
        dag_extra = "DAG_ROUTE=/exp/distributed_tt/map/route_real.csv"
    else:
        # no observers: the measurement is a passive packet capture at every host (run_tb_cap.sh + analyze_cap.py);
        # the harness publishes the stimulus only (--no-observe), real-time main thread on CPU 6 (idle sibling of vs)
        dag_extra = (f"CYCLONEDDS_URI=file://{CFG_DIR['cnc']}/dag.xml DAG_ROUTE=/exp/distributed_tt/map/route_real.csv "
                     f'DAG_FLAGS="--no-gear --no-observe" TT_PRIO=80 RT="taskset -c 6"')
    rows.append(("cnc", "dag", "-", "", dag_extra))
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["host", "role", "table", "jld_offset", "extra"])
    w.writerows(rows)
    with open(path, "w", newline="\n") as fh:
        fh.write(buf.getvalue())
    return buf.getvalue().splitlines()


# --------------------------------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--L1", type=int, default=150 * MS)
    ap.add_argument("--L2", type=int, default=50 * MS)
    ap.add_argument("--L3", type=int, default=100 * MS)
    ap.add_argument("--out", default="tb_jld")
    ap.add_argument("--no-send-at-finish", action="store_true")
    ap.add_argument("--no-check", action="store_true")
    ap.add_argument("--all", action="store_true", help="schedule every minimal set, not only the first schedulable")
    ap.add_argument("--big", action="store_true", help="the 14-task / 16-flow instance (make_instance_big)")
    ap.add_argument("--time-limit", type=float, default=60.0)
    ap.add_argument("--one-to-one", action="store_true", help="same-period edges: job l reads job l (every job publishes once)")
    a = ap.parse_args()
    inst = make_instance_big() if a.big else make_instance()
    chains = make_chains_big() if a.big else make_chains(a.L1, a.L2, a.L3)
    print("flows:", {f.name: (f.length, len(f.route)) for f in inst.flows.values()})
    gen = Generator(inst, chains, check=not a.no_check, verbose=False)
    for ch in chains:
        name, tasks, edges, L = ch
        print(f"{name}: L={L/MS:.0f} ms, thresholds",
              {l: theta(inst, ch, l) for l in range(inst.n(tasks[-1]))},
              "reach", {l: gen.reach(ch, len(tasks) - 1, l) for l in range(inst.n(tasks[-1]))})
    sets = gen.run()
    st = gen.stats
    print(f"Generate: nodes {st.nodes}, checks {st.checks}, rejected {st.rejected}, completed {st.completed}, "
          f"non-minimal {st.nonminimal}, minimal sets {len(sets)}")
    for line in st.log[:20]:
        print("  ", line)
    results = []
    for i, psi in enumerate(sets):
        assert da_guaranteed(psi, inst, chains)
        if a.one_to_one:
            psi = one_to_one(psi, inst, gen)
            assert da_guaranteed(psi, inst, chains)
        jl = jld_list(psi)
        print(f"\nset {i}: {fmt(psi)}")
        sched, status = schedule(inst, jl, send_at_finish=not a.no_send_at_finish, time_limit=a.time_limit)
        print("  exact:", status)
        if sched is None:
            continue
        errs = verify(inst, jl, sched)
        print("  verify:", "OK" if not errs else errs[:5])
        for t in inst.tasks.values():
            print("  ", t.name, [sched[job(t.name, k)] / MS for k in range(inst.n(t.name))])
        for f in inst.flows.values():
            print("  ", f.name, [(sched[hop(f.name, k, f.route[0])] / MS, sched[hop(f.name, k, f.route[-1])] / MS + f.length / MS)
                                 for k in range(inst.nf(f.name))], "(first-hop start, arrival) ms")
        for (name, l), (da, L, path) in measured_reads_and_da(inst, chains, sched).items():
            print(f"   DA {name} sink {l}: {da/MS:.3f} ms (L {L/MS:.0f}) path {path}")
        results.append((i, psi, jl, sched))
        if not a.all:
            break
    if results:
        i, psi, jl, sched = results[0]
        os.makedirs("testbed_out", exist_ok=True)
        csv_path = f"testbed_out/{a.out}.csv"
        lines = export_table(inst, sched, csv_path, big=a.big)
        json.dump({"L": [ch[3] for ch in chains], "chains": [{"name": ch[0], "tasks": ch[1], "edges": ch[2], "L": ch[3]} for ch in chains],
                   "tasks": {t.name: {"T": t.T, "C": t.C, "cu": t.cu} for t in inst.tasks.values()},
                   "flows": {f.name: {"src": f.src, "dst": f.dst, "length": f.length, "route": list(f.route), "queue": f.queue,
                                      "bytes": FLOW_BYTES.get(f.name)} for f in inst.flows.values()},
                   "participant_index": PARTICIPANT_INDEX if a.big else None,
                   "locals": {e: list(v) for e, v in inst.locals.items()},
                   "jlds": jl, "sched_us": sched,
                   "entries": {f"{e}|{l}": k for (e, l), k in psi.items()}},
                  open(f"testbed_out/{a.out}.json", "w"), indent=1)
        print("\nwrote", csv_path, "and .json")
        print("\n".join(lines))


if __name__ == "__main__":
    main()
