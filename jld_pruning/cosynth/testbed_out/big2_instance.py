"""Extended testbed instance (10-21): every periodic data-path node of Autoware's planning simulator (25 tasks), on
FEW cores so that the busiest core is loaded >= 40 %.  Builds the instance, prints the load per core and per link,
runs Generate (+Check) lazily and the CP-SAT scheduler on the first set that schedules, and writes
tb_big2_<placement>.json in the format of tb_big_jld.json.

    python big2_instance.py [2cores|3cores] [gen_budget_s] [cp_time_s] [--one-to-one]

WCETs: the 14 tasks of the 10-19 instance keep their measured values; the 11 new planning/control nodes carry
ESTIMATES (ms) to be replaced by tt_load measurements once the nodes are wired: behavior_path_planner 15,
behavior_velocity_planner 6, elastic-band smoother 3, path_optimizer 12, motion_velocity_planner 3,
scenario_selector 1, external_velocity_limit_selector 1, surround_obstacle_checker 2, lane_departure_checker 1,
autonomous_emergency_braking 2, operation_mode_transition_manager 1.  Message sizes: measured ones reused,
path_with_lane_id / path 30 KB, trajectories 8 KB, status messages 64 B (estimates, same caveat).
"""
import json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import testbed_pipeline as tp
from testbed_pipeline import MS, H, Task, Flow, Instance, wire_us, SW_PROC, ALL_ROUTES, Generator, schedule, theta, \
    da_guaranteed, jld_list, fmt, one_to_one
from tsn_merge import Checker

ROUTE = {("es1", "es2"): tp.ES1_TO_ES2, ("es2", "es1"): tp.ES2_TO_ES1, ("es1", "es3"): tp.ES1_TO_ES3,
         ("es3", "es1"): tp.ES3_TO_ES1, ("es3", "es2"): tp.ES3_TO_ES2, ("es2", "es3"): tp.ES2_TO_ES3}
Q7 = frozenset({"sf", "sd", "ctrl", "gate", "aeb"})

# name: (period ms, WCET ms, measured?)
TASKS = {
    "dag": (100, 1, True), "olf": (100, 2, True), "track": (100, 3, True), "pred": (100, 1, True),
    "bpp": (100, 15, False), "bvp": (100, 6, False), "ebs": (100, 3, False), "popt": (100, 12, False),
    "mvp": (100, 3, False), "cruise": (100, 3, True), "ss": (100, 1, False), "evls": (100, 1, False),
    "vs": (100, 6, True), "pv": (100, 3, True), "soc": (100, 2, False),
    "ctrl": (50, 4, True), "ldc": (100, 1, False), "aeb": (100, 2, False), "omtm": (100, 1, False),
    "gate": (100, 2, True), "sd": (100, 1, True), "cv": (100, 1, True), "pe": (100, 1, True),
    "veh": (25, 1, True), "sf": (25, 1, True),
}
# measured WCETs (ms, from tools/big2_logstats.py of a tt_load run: max exec after the 10 warm-up jobs, rounded up)
# override the estimates when testbed_out/big2_wcet.json exists: {"role": ms, ...}
_WCET_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "big2_wcet.json")
if os.path.exists(_WCET_FILE):
    for _n, _ms in json.load(open(_WCET_FILE)).items():
        if _n in TASKS:
            TASKS[_n] = (TASKS[_n][0], max(1, int(-(-float(_ms) // 1))), True)
# cN = the REAL cpu number of the host (export_table pins with `taskset -c N`): housekeeping cpus are ES1 0,4 / ES2 0,1,5-9,13-15
# / ES3 0,1 (run_tb.sh isolate_cores), so the task cores are ES1 1 / ES2 2 / ES3 2 and the harness sits on ES1 cpu 6
PLACEMENTS = {
    "3cores": {"es2:c2": ["olf", "track", "pred", "bpp", "bvp"],
               "es1:c1": ["ebs", "popt", "mvp", "cruise", "ss", "evls", "vs", "pv", "soc", "sf", "sd"],
               "es3:c2": ["ctrl", "ldc", "aeb", "omtm", "gate", "cv", "pe", "veh"],
               "es1:c6": ["dag"]},
    "2cores": {"es1:c1": ["bpp", "bvp", "ebs", "popt", "mvp", "cruise", "ss", "evls", "vs", "pv", "soc", "sf", "sd"],
               "es3:c2": ["olf", "track", "pred", "ctrl", "ldc", "aeb", "omtm", "gate", "cv", "pe", "veh"],
               "es1:c6": ["dag"]},
}
# data edges: (src, dst, bytes)
EDGES = [
    ("dag", "olf", 1588), ("olf", "track", 1588), ("track", "pred", 8636),
    ("pred", "bpp", 8636), ("pred", "bvp", 8636), ("pred", "mvp", 8636), ("pred", "cruise", 8636), ("pred", "pe", 8636),
    ("dag", "pe", 9268),
    ("bpp", "bvp", 30000), ("bvp", "ebs", 30000), ("ebs", "popt", 30000), ("popt", "mvp", 8000), ("mvp", "cruise", 8000),
    ("cruise", "ss", 8000), ("ss", "vs", 8000), ("soc", "evls", 64), ("evls", "vs", 64),
    ("vs", "pv", 7772), ("pv", "ctrl", 7772), ("pv", "pe", 7772), ("pv", "cv", 7772),
    ("ctrl", "gate", 168), ("ctrl", "cv", 4428), ("ctrl", "sd", 168), ("sd", "gate", 104), ("omtm", "gate", 64),
    ("veh", "sf", 804), ("veh", "cruise", 452), ("veh", "sd", 104), ("veh", "ctrl", 452), ("veh", "pe", 452),
    ("veh", "aeb", 104),      # AEB's velocity input is the simulator's VelocityReport (/output/twist), not sf's odometry
                              # (run TBBIG2_5: the modelled sf->aeb flow carried nothing); local on ES3 in both placements
] + [("sf", d, 804) for d in ("bpp", "bvp", "ebs", "popt", "mvp", "cruise", "ss", "vs", "pv", "soc", "ldc",
                              "omtm", "ctrl", "cv", "pe")]
CHAINS = [
    ("E1", ["dag", "olf", "track", "pred", "bpp", "bvp", "ebs", "popt", "mvp", "cruise", "ss", "vs", "pv", "ctrl", "gate"]),
    ("E2", ["veh", "sf", "ctrl", "gate"]),
    ("E3", ["veh", "sf", "bpp", "bvp", "ebs", "popt", "mvp", "cruise", "ss", "vs", "pv", "ctrl", "gate"]),
    ("E4", ["veh", "sd", "gate"]), ("E5", ["ctrl", "sd", "gate"]), ("E6", ["pv", "ctrl", "cv"]),
    ("E7", ["veh", "sf", "pe"]), ("E8", ["pred", "pe"]),
    ("E9", ["veh", "sf", "soc", "evls", "vs", "pv", "ctrl", "gate"]),
    ("E10", ["veh", "aeb"]), ("E11", ["veh", "sf", "ldc"]), ("E12", ["veh", "sf", "omtm", "gate"]),
]


def build(placement):
    cu_of = {t: cu for cu, ts in PLACEMENTS[placement].items() for t in ts}
    assert set(cu_of) == set(TASKS), set(TASKS) ^ set(cu_of)
    tasks = {n: Task(n, T * MS, C * MS, cu_of[n]) for n, (T, C, _) in TASKS.items()}
    flows, locals_, edge_name, nbytes = {}, {}, {}, {}
    for s, d, nb in EDGES:
        es_s, es_d = cu_of[s].split(":")[0], cu_of[d].split(":")[0]
        if es_s == es_d:
            name = f"e_{s}_{d}"; locals_[name] = (s, d)
        else:
            name = f"f_{s}_{d}"
            flows[name] = Flow(name, s, d, wire_us(nb) + SW_PROC, tuple(ROUTE[(es_s, es_d)]), 7 if d in Q7 else 6)
            nbytes[name] = nb
        edge_name[(s, d)] = name
    switch_links = frozenset(l for r in ALL_ROUTES for l in r if l.startswith("s"))
    inst = Instance(H, tasks, flows, switch_links, locals_)
    chains = []
    for name, ts in CHAINS:
        L = sum(sorted({TASKS[t][0] for t in ts})) * MS
        chains.append((name, ts, [edge_name[(a, b)] for a, b in zip(ts, ts[1:])], L))
    return inst, chains, nbytes


def loads(inst):
    core, link = {}, {}
    for t in inst.tasks.values():
        core[t.cu] = core.get(t.cu, 0) + inst.n(t.name) * t.C
    for f in inst.flows.values():
        for l in f.route:
            link[l] = link.get(l, 0) + inst.nf(f.name) * f.length
    return {k: v / H for k, v in core.items()}, {k: v / H for k, v in link.items()}


def main():
    placement = next((a for a in sys.argv[1:] if a in PLACEMENTS), "2cores")
    nums = [float(a) for a in sys.argv[1:] if a.replace(".", "").isdigit()]
    gen_budget = nums[0] if nums else 900.0
    cp_time = nums[1] if len(nums) > 1 else 300.0
    o2o = "--one-to-one" in sys.argv
    nocheck = "--nocheck" in sys.argv          # table propagation only; CP-SAT decides (the full Check is slow at 13 tasks per core)
    # GUARD = margin between a frame's planned arrival and the consumer's start.  10-21 evening: the DE-IP switches' gate
    # cycle shifts by up to one closed gap (<= 3.6 ms for class 7, 2.6 ms for class 6 with the 10-ms folded GCL) when the
    # run's data traffic starts (TBBIG2_22 gate map), so BIG2_GUARD=4000 makes every JLD robust to any such shift
    tp.DDS_TX, tp.DDS_RX, tp.GUARD = 300, 25, int(os.environ.get("BIG2_GUARD", 1000))   # testbed constants
    print(f"GUARD {tp.GUARD} us")
    inst, chains, nbytes = build(placement)
    core, link = loads(inst)
    print(f"placement {placement}: {len(inst.tasks)} tasks, {len(inst.flows)} flows, {len(inst.locals)} local edges, "
          f"{sum(inst.nf(f) for f in inst.flows)} frames/hp, {len(chains)} chains")
    print("core load:", {k: f"{v * 100:.0f}%" for k, v in sorted(core.items())})
    print("busiest links:", [(k, f"{v * 100:.1f}%") for k, v in sorted(link.items(), key=lambda kv: -kv[1])[:5]])
    for name, ts, edges, L in chains:
        print(f"  {name}: L={L // MS} ms  {'->'.join(ts)}")
    t0 = time.perf_counter()
    gen = Generator(inst, chains, check=not nocheck, verbose=False)
    for ch in chains:
        name, ts, edges, L = ch
        for l in range(inst.n(ts[-1])):
            th = theta(inst, ch, l)
            if th > gen.reach(ch, len(ts) - 1, l):
                print(f"NO DA-guaranteed set: {name} sink {l} needs {th} > reach {gen.reach(ch, len(ts) - 1, l)}")
                return
    result = {}

    class Stop(Exception):
        pass

    class CB(list):
        def append(self, psi):
            psi = dict(psi)
            if not gen.minimal(psi):
                psi = gen.lower(psi)
            if o2o:
                psi = one_to_one(psi, inst, gen)
            assert da_guaranteed(psi, inst, chains)
            jl = jld_list(psi)
            print(f"set found after {time.perf_counter() - t0:.0f} s ({gen.stats.nodes} nodes, {gen.stats.rejected} rejected), "
                  f"{len(jl)} JLDs: {fmt(psi)[:200]}", flush=True)
            sched, st = schedule(inst, jl, send_at_finish=True, ms_grid=True, time_limit=cp_time, compact=True)
            print(f"  CP-SAT: {st} ({time.perf_counter() - t0:.0f} s)", flush=True)
            if sched is not None:
                result.update(psi=psi, jl=jl, sched=sched)
                raise Stop()

    orig = gen._search

    def guarded(*a, **k):
        if time.perf_counter() - t0 > gen_budget:
            raise Stop()
        return orig(*a, **k)
    gen._search = guarded
    gen.out = CB()
    seq = gen.items()
    req = {(ch[0], len(ch[1]) - 1, l): theta(inst, ch, l) for ch in chains for l in range(inst.n(ch[1][-1]))}
    try:
        if nocheck:
            class TableChecker(Checker):
                def run(self):
                    return self.ok
            chk = TableChecker(inst, fifo=True)
        else:
            chk = Checker(inst, fifo=True)
        gen._search(0, seq, {}, req, chk)
    except Stop:
        pass
    print(f"Generate: {gen.stats.nodes} nodes, {gen.stats.checks} checks, {gen.stats.rejected} rejected, "
          f"{time.perf_counter() - t0:.0f} s")
    if not result:
        print("no schedule within the budget"); return
    sched = result["sched"]
    da = tp.measured_reads_and_da(inst, chains, sched)       # {(chain, sink job): (da_us, L_us, path)}
    worst = {}
    for (name, l), (d, L, path) in da.items():
        worst[name] = max(worst.get(name, 0), d)
    print("planned max DA (WCET) per chain [ms]:", {k: f"{v / MS:.1f}/{dict((c[0], c[3]) for c in chains)[k] // MS}" for k, v in sorted(worst.items())})
    out = {"L": {c[0]: c[3] for c in chains},
           "chains": [{"name": c[0], "tasks": c[1], "edges": c[2], "L": c[3]} for c in chains],
           "tasks": {t.name: {"T": t.T, "C": t.C, "cu": t.cu} for t in inst.tasks.values()},
           "flows": {f.name: {"src": f.src, "dst": f.dst, "length": f.length, "route": list(f.route), "queue": f.queue,
                              "bytes": nbytes[f.name]} for f in inst.flows.values()},
           "locals": {e: list(v) for e, v in inst.locals.items()},
           "jlds": result["jl"], "sched_us": sched, "placement": placement, "one_to_one": o2o,
           "wcet_estimated": [n for n, (_, _, m) in TASKS.items() if not m]}
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), f"tb_big2_{placement}{'_1to1' if o2o else ''}{'_nocheck' if nocheck else ''}.json")
    json.dump(out, open(path, "w"), indent=1)
    print("written", path)
    # run table (rows for run_table.py on the three hosts): export_table with the BIG2 extras, then the environment
    # rows -- map loaders on every host, mission planner + the env helper (dummy inputs, initial pose, route, engage)
    # on cnc -- and the map-frame route for the harness
    tp.EXTRA_BIG = {"vs": "VS_IN=/tt/traj_ss", "cruise": "CRUISE_IN=/tt/traj_mvp", "track": "TRACK_IN=/tt/objects_filtered",
                    "veh": "SIM_ODOM=/tt/odom_raw SIM_INIT=INITIAL_POSE_TOPIC",
                    "bvp": "BVP_MODULES=[autoware::behavior_velocity_planner::StopLineModulePlugin,autoware::behavior_velocity_planner::CrosswalkModulePlugin,autoware::behavior_velocity_planner::DetectionAreaModulePlugin,autoware::behavior_velocity_planner::NoStoppingAreaModulePlugin]"}
    csv_path = path[:-5] + ".csv"
    lines = tp.export_table(inst, sched, csv_path, big=True)
    # map-frame route for the harness.  The harness keeps publishing the AUTONOMOUS operation mode: with `--no-mode`
    # (tried in TBBIG2_4..6) the transition manager's own transition times out after ~10 s and the gate stops the car
    # (local A/B runs B8 vs B9); the route refusal of TBBIG2_3/4 was the missing map, not the mode
    lines = [l.replace("route_real.csv", "route_map.csv") for l in lines]
    # NOTE (10-21): a compute / middleware core split (tt_load TT_JOB_CPU: job thread on the compute core, process on
    # the idle sibling core) was tried in runs TBBIG2_8/9 against a constant 10.85 ms per bvp job.  It cured the job
    # time but the frames then left the hosts at random phases, and the real cause turned out to be a 10 ms transform
    # lookup timeout on "now"-stamped dummy inputs (fixed in big2_env.py).  Keep the plain pinning.
    env_rows = [f"cnc,maps,-,,CYCLONEDDS_URI=file://{tp.CFG_DIR['cnc']}/maps.xml MAP=/exp/distributed_tt/map",
                f"cnc,mission,100:50,,CYCLONEDDS_URI=file://{tp.CFG_DIR['cnc']}/mission.xml MAP=/exp/distributed_tt/map",
                f"cnc,env,100:0,,CYCLONEDDS_URI=file://{tp.CFG_DIR['cnc']}/env.xml MAP=/exp/distributed_tt/map"]
    lines = lines[:1] + env_rows + lines[1:]
    open(csv_path, "w", newline="\n").write("\n".join(lines) + "\n")
    print("written", csv_path, f"({len(lines) - 1} rows)")


if __name__ == "__main__":
    main()
