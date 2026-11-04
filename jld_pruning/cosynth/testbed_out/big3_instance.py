"""BIG3 instance (10-23): BIG2's planning + control data path plus the CPU-only sensing / localization / perception
chain of Autoware's logging simulator (sample rosbag: 3 Velodyne lidars, IMU, GNSS, vehicle status; no camera).

    python big3_instance.py [gen_budget_s] [cp_time_s] [--alpha=2.0] [--nocheck] [--one-to-one]

Sources: the rosbag player is the environment (free running); the DAG sources are the three packet decoders (100 ms),
the IMU corrector and the vehicle-velocity converter (50 ms).  Placement for network utilization: the decoders on ES3
(bag replay there too), everything else of sensing/localization/perception on ES2, planning on ES1, control on ES3:
the decoded top-lidar cloud (~6.5 MB per scan, 10 Hz) crosses the 5 switches ES3->ES2.
WCETs: BIG2's measured values (big2_wcet.json) for the planning/control roles; the new nodes carry the max of the
self-reported processing_time_ms measured 10-23 on ES2 (sample bag, 80 s), rounded up, or ESTIMATES where the node
does not report (decoders, cluster, occupancy grid, ...).  Replace with tt_load measurements once wired.
L per chain = alpha * sum of the distinct periods (alpha default 2: a 32-task chain cannot meet alpha = 1, its WCETs
alone sum to ~265 ms).
"""
import ast
import json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import testbed_pipeline as tp
from testbed_pipeline import MS, H, Task, Flow, Instance, wire_us, SW_PROC, ALL_ROUTES, Generator, schedule, theta, \
    da_guaranteed, jld_list, fmt, one_to_one
from tsn_merge import Checker

ROUTE = {("es1", "es2"): tp.ES1_TO_ES2, ("es2", "es1"): tp.ES2_TO_ES1, ("es1", "es3"): tp.ES1_TO_ES3,
         ("es3", "es1"): tp.ES3_TO_ES1, ("es3", "es2"): tp.ES3_TO_ES2, ("es2", "es3"): tp.ES2_TO_ES3}
Q7 = frozenset({"sf", "sd", "ctrl", "gate", "aeb", "ekf", "gyro", "t2a"})

# name: (period ms, WCET ms, measured?)
TASKS = {
    # --- sensing (new) ---
    "dec_top": (100, 12, True), "dec_left": (100, 3, False), "dec_right": (100, 3, False),
    "cbs_top": (100, 17, True), "cbm_top": (100, 17, True), "dc_top": (100, 24, True), "rof_top": (100, 72, True),   # tt_load load test 10-23 (6.5 MB clouds incl. deserialisation)
    "cbs_left": (100, 2, True), "cbm_left": (100, 1, True), "dc_left": (100, 2, True), "rof_left": (100, 2, True),
    "cbs_right": (100, 2, True), "cbm_right": (100, 1, True), "dc_right": (100, 1, True), "rof_right": (100, 1, True),
    "concat": (100, 22, True), "imu": (50, 1, False), "vvc": (50, 1, False),
    # --- localization (new) ---
    "loc_crop": (100, 6, True), "loc_vox": (100, 9, True), "loc_rand": (100, 2, False), "ndt": (100, 43, True),
    "gyro": (50, 1, False), "ekf": (50, 2, False), "sf": (50, 1, True), "t2a": (50, 1, False),
    # --- perception (new) ---
    "obs_crop": (100, 6, True), "ground": (100, 25, True), "occ_raw": (100, 22, True), "occ_obs": (100, 6, True),
    "occ_grid": (100, 20, False), "occ_out": (100, 10, False), "det_vox": (100, 5, False), "det_cmap": (100, 10, False),
    "cluster": (100, 15, False), "shape": (100, 5, False), "dofr": (100, 1, False), "valid": (100, 5, False),
    "dbt": (100, 5, False), "mrg2": (100, 2, False), "mrg1": (100, 2, False),
    "olf": (100, 2, True), "track": (100, 12, True), "pred": (100, 3, True),
    # --- planning (BIG2) ---
    "bpp": (100, 15, False), "bvp": (100, 6, False), "ebs": (100, 3, False), "popt": (100, 12, False),
    "mvp": (100, 3, False), "cruise": (100, 3, True), "ss": (100, 1, False), "evls": (100, 1, False),
    "vs": (100, 6, True), "pv": (100, 3, True), "soc": (100, 2, False),
    # --- control (BIG2) ---
    "ctrl": (50, 4, True), "ldc": (100, 1, False), "aeb": (100, 2, False), "omtm": (100, 1, False),
    "gate": (100, 2, True), "sd": (100, 1, True), "cv": (100, 1, True), "pe": (100, 1, True),
}
_WCET_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "big2_wcet.json")
if os.path.exists(_WCET_FILE):
    for _n, _ms in json.load(open(_WCET_FILE)).items():
        if _n in TASKS:
            TASKS[_n] = (TASKS[_n][0], max(1, int(-(-float(_ms) // 1))), True)

# 10-25: measured WCETs of the BIG3 nodes with real data (Q32/Q33 job logs, p99 x 1.1, only raised): the old values were
# far too small (dc_top 24 vs p99 47.6 ms, det_cmap 10 vs 25.8, concat 22 vs 37) -> jobs ran past their slots, consumers
# released right after the planned finish missed the data, the next release saw two messages -> bursts and drops downstream
_WCET3_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "big3_wcet.json")
if os.path.exists(_WCET3_FILE):
    for _n, _ms in json.load(open(_WCET3_FILE)).items():
        if _n in TASKS and int(_ms) > TASKS[_n][1]:
            TASKS[_n] = (TASKS[_n][0], int(_ms), TASKS[_n][2])

# 10-25 (TBBIG3_27): ES2 = 8 physical cores x 2 hyperthreads (CPU n and n+8 share a core).  The earlier placement used both
# threads of cores 2, 3 and 4 (c2+c10, c3+c11, c4+c12): ground slowed from ~33 to ~50 ms whenever NDT ran on its sibling,
# so it processed only every other cycle.  Now one ES2 group per PHYSICAL core, CPUs 1..7 (siblings 9..15 idle, 0 = OS).
PLACEMENT = {   # 10-23 late: top-lidar preprocessing moved to ES3 (user: utilization may drop, the schedule must run first)
    "es3:c2": ["dec_top", "dec_left", "dec_right"],
    "es3:c3": ["ctrl", "ldc", "aeb", "omtm", "gate", "cv", "pe", "sd"],
    "es3:c4": ["cbs_top", "cbm_top"],
    "es3:c1": ["dc_top"],                        # 10-25: measured WCETs -> c4 would be 103 %
    "es3:c5": ["rof_top"],
    "es2:c1": ["concat", "cbs_left", "cbm_left", "dc_left", "rof_left", "cbs_right", "cbm_right", "dc_right", "rof_right"],
    "es2:c2": ["imu", "vvc", "gyro", "ekf", "sf", "t2a", "dbt", "mrg2", "mrg1", "olf", "track", "pred"],
    "es2:c7": ["loc_crop", "loc_vox", "loc_rand", "det_cmap"],   # 10-25: one physical core each (see below)
    "es2:c3": ["ndt", "obs_crop"],
    "es2:c4": ["ground", "occ_obs", "cluster", "shape", "dofr", "valid"],   # 10-25 (TBBIG3_47): det chain moved here,          # 10-25 (TBBIG3_34): occ_out moved to c6 -- its batched 60-110-ms jobs delayed
                                              # ground on this core, which fed the batching back (occ_out -> ground -> occ_obs
                                              # -> occ_grid -> occ_out); on c6 only its own downstream (det chain) waits
    "es2:c5": ["occ_raw", "occ_grid", "det_vox"],
    "es2:c6": ["occ_out"],                    # occ_out alone: ~31 ms work + ~18 ms per remote 1-MB copy sent in the job
    "es1:c1": ["bpp", "bvp", "ebs", "popt", "mvp", "cruise", "ss", "evls", "vs", "pv", "soc"],
}
EDGES = []
for _s, _big in (("top", True), ("left", False), ("right", False)):
    _raw, _mid, _out = (6_500_000, 5_000_000, 3_000_000) if _big else (300_000, 200_000, 150_000)
    EDGES += [(f"dec_{_s}", f"cbs_{_s}", _raw), (f"cbs_{_s}", f"cbm_{_s}", _mid), (f"cbm_{_s}", f"dc_{_s}", _mid),
              (f"dc_{_s}", f"rof_{_s}", _mid), (f"rof_{_s}", "concat", _out), ("imu", f"dc_{_s}", 300), ("vvc", f"dc_{_s}", 400)]
EDGES += [
    ("vvc", "concat", 400), ("imu", "gyro", 300), ("vvc", "gyro", 400), ("gyro", "ekf", 400), ("ndt", "ekf", 400),
    ("ekf", "sf", 800), ("gyro", "t2a", 400), ("sf", "t2a", 800),
    ("concat", "loc_crop", 3_300_000), ("loc_crop", "loc_vox", 1_000_000), ("loc_vox", "loc_rand", 100_000), ("loc_rand", "ndt", 25_000),
    ("concat", "obs_crop", 3_300_000), ("obs_crop", "ground", 2_000_000), ("ground", "occ_obs", 600_000), ("ground", "occ_out", 600_000),
    ("concat", "occ_raw", 3_300_000), ("occ_raw", "occ_grid", 500_000), ("occ_obs", "occ_grid", 300_000), ("occ_grid", "occ_out", 100_000),
    ("occ_out", "det_vox", 500_000), ("det_vox", "det_cmap", 400_000), ("sf", "det_cmap", 800),
    ("det_cmap", "cluster", 400_000), ("det_cmap", "valid", 400_000), ("cluster", "shape", 350_000),
    ("shape", "dofr", 100_000), ("shape", "dbt", 100_000), ("dofr", "valid", 50_000), ("dofr", "mrg2", 50_000),
    ("valid", "mrg2", 50_000), ("mrg2", "mrg1", 50_000), ("dbt", "mrg1", 50_000), ("mrg1", "olf", 50_000),
    ("olf", "track", 50_000), ("track", "pred", 8636),
    ("pred", "bpp", 8636), ("pred", "bvp", 8636), ("pred", "mvp", 8636), ("pred", "cruise", 8636), ("pred", "pe", 8636),
    ("bpp", "bvp", 30000), ("bvp", "ebs", 30000), ("ebs", "popt", 30000), ("popt", "mvp", 8000), ("mvp", "cruise", 8000),
    ("cruise", "ss", 8000), ("ss", "vs", 8000), ("soc", "evls", 64), ("evls", "vs", 64),
    ("vs", "pv", 7772), ("pv", "ctrl", 7772), ("pv", "pe", 7772), ("pv", "cv", 7772),
    ("ctrl", "gate", 168), ("ctrl", "cv", 4428), ("ctrl", "sd", 168), ("sd", "gate", 104), ("omtm", "gate", 64),
] + [("sf", d, 804) for d in ("bpp", "bvp", "ebs", "popt", "mvp", "cruise", "ss", "vs", "pv", "soc", "ldc", "omtm", "ctrl", "cv", "pe")] \
  + [("t2a", d, 400) for d in ("bpp", "bvp", "mvp", "cruise", "ctrl", "pe")]
# Step 4 (10-25): the planners' obstacle inputs come from the real perception (were BIG2 dummies): obstacle cloud of the
# occupancy-grid outlier filter (measured 1.0 MB at ~7 Hz in Q28/Q29) and the occupancy grid (90 KB data)
# 10-25 (user decision 11:40): soc and aeb run with use_pointcloud(_data):=false -- they never use the obstacle cloud, but each
# subscription cost occ_out one more 1-MB copy sent from inside its job (82 -> 108 ms with aeb, > its 100-ms period)
EDGES += [("occ_out", d, 1_050_000) for d in ("bvp", "mvp")] + [("occ_grid", d, 92_000) for d in ("bpp", "bvp", "mvp")]
TOP = ["dec_top", "cbs_top", "cbm_top", "dc_top", "rof_top", "concat"]
PLAN = ["bpp", "bvp", "ebs", "popt", "mvp", "cruise", "ss", "vs", "pv", "ctrl", "gate"]
PERC = ["obs_crop", "ground", "occ_obs", "occ_grid", "occ_out", "det_vox", "det_cmap", "cluster", "shape", "dofr", "mrg2", "mrg1", "olf", "track", "pred"]
LOC = ["loc_crop", "loc_vox", "loc_rand", "ndt", "ekf", "sf"]
CHAINS = [
    ("E1", TOP + PERC + PLAN),                                   # lidar -> perception -> planning -> control (32 tasks)
    ("E2", TOP + LOC + ["ctrl", "gate"]),                        # lidar -> localization -> control
    ("E3", ["imu", "gyro", "ekf", "sf", "ctrl", "gate"]),
    ("E4", ["dec_left", "cbs_left", "cbm_left", "dc_left", "rof_left", "concat"] + LOC),
    ("E5", ["vvc", "gyro", "t2a", "ctrl", "gate"]),
    ("E6", ["sf", "soc", "evls", "vs", "pv", "ctrl", "gate"]),
    ("E7", ["pv", "ctrl", "cv"]), ("E8", ["sf", "ldc"]), ("E9", ["sf", "omtm", "gate"]), ("E10", ["ctrl", "sd", "gate"]),
    ("E11", ["pred", "pe"]), ("E12", ["sf", "pe"]),
    ("E13", TOP + ["occ_raw", "occ_grid", "occ_out", "det_vox", "det_cmap", "valid", "mrg2", "mrg1", "olf", "track", "pred"]),
]


# ======================================================================================================================
# 10-25 DAG SCALE-DOWN (plan section 7, BIG3_GROUPED=1): the per-process point-cloud pipelines become ONE task each
# (tt_load --group, intra-process comms; chain_node role g_<name>, component lists in big3/group_node.sh); the 8 nodes that
# never do anything in the bag-driven setup (evls, ldc, cv, omtm, aeb, gate, pe, sd) are dropped; chains are defined by
# function with L = alpha * sum of distinct periods (alpha 2, 1 if it fits); one end-to-end chain is reported separately.
# Cross-host edges kept: g_lidar_top -> g_grid (3 MB), occ_out / g_grid -> g_plan, so the link load stays ~30 %.
# WCETs: big3/group_wcet.json (p99 x 1.1; since 10-25 evening measured in the FULL run TBBIG3G_12 -- the single-host
# es23 tests under-estimated ndt / g_det / g_plan / occ_out / ekf); missing entries use the placeholders below.
# ======================================================================================================================
if os.environ.get("BIG3_GROUPED"):
    _GW = {"g_lidarpre_top": 33, "rof_top": 72, "g_lidar_left": 3, "g_lidar_right": 3, "g_grid": 60, "g_loc": 20, "g_det": 40, "g_plan": 35, "occ_out": 55}
    _gwf = os.path.join(os.path.dirname(os.path.abspath(__file__)), "big3", "group_wcet.json")
    if os.path.exists(_gwf):
        _GW.update({k: int(v) for k, v in json.load(open(_gwf)).items()})
    TASKS = {
        "g_lidarpre_top": (100, _GW["g_lidarpre_top"], True), "rof_top": (100, _GW["rof_top"], True),   # 10-25 (TBBIG3G_1): split, see group_node.sh
        # 10-25 (plan 7.1 F): left / right decoders stay on ES3, their filters run on ES2 -> the raw clouds cross the link
        "dec_left": (100, _GW.get("dec_left", 3), True), "dec_right": (100, _GW.get("dec_right", 3), True),
        "g_lidarpost_left": (100, _GW.get("g_lidarpost_left", 4), True), "g_lidarpost_right": (100, _GW.get("g_lidarpost_right", 4), True),
        **{t: (TASKS[t][0], _GW.get(t, TASKS[t][1]), TASKS[t][2]) for t in ("imu", "vvc", "gyro", "ekf", "sf", "t2a")},   # 10-25 (TBBIG3G_12): measured WCETs for the small tasks too
        "ndt": (100, _GW.get("ndt", TASKS["ndt"][1]), True), "g_loc": (100, _GW["g_loc"], True), "g_grid": (100, _GW["g_grid"], True), "occ_out": (100, _GW["occ_out"], True),
        "g_det": (100, _GW["g_det"], True), "g_plan": (100, _GW["g_plan"], True), "ctrl": (TASKS["ctrl"][0], _GW.get("ctrl", TASKS["ctrl"][1]), TASKS["ctrl"][2]),
    }
    if os.environ.get("BIG3_T200"):     # 10-25 what-if: these tasks get period 200 ms (needs TB_HP_MS=200)
        for _t in os.environ["BIG3_T200"].split(","):
            TASKS[_t] = (200, TASKS[_t][1], TASKS[_t][2])
    PLACEMENT = {
        "es3:c5": ["rof_top"], "es3:c4": ["g_lidarpre_top"], "es3:c2": ["dec_left", "dec_right"], "es3:c3": ["ctrl"],
        "es2:c1": ["g_grid"], "es2:c2": ["imu", "vvc", "gyro", "ekf", "sf", "t2a"], "es2:c3": ["ndt"], "es2:c4": ["g_loc", "g_lidarpost_left", "g_lidarpost_right"],
        "es2:c5": ["occ_out"], "es2:c6": ["g_det"],
        "es1:c1": ["g_plan"],
    }
    EDGES = [
        ("imu", "g_lidarpre_top", 300), ("vvc", "g_lidarpre_top", 400), ("g_lidarpre_top", "rof_top", 5_000_000), ("imu", "g_lidarpost_left", 300), ("vvc", "g_lidarpost_left", 400),
        ("imu", "g_lidarpost_right", 300), ("vvc", "g_lidarpost_right", 400),
        ("dec_left", "g_lidarpost_left", 300_000), ("dec_right", "g_lidarpost_right", 300_000),
        ("rof_top", "g_grid", 3_000_000), ("g_lidarpost_left", "g_grid", 150_000), ("g_lidarpost_right", "g_grid", 150_000), ("vvc", "g_grid", 400),
        ("imu", "gyro", 300), ("vvc", "gyro", 400), ("gyro", "ekf", 400), ("ndt", "ekf", 400), ("ekf", "sf", 800), ("gyro", "t2a", 400), ("sf", "t2a", 800),
        ("g_grid", "g_loc", 3_300_000), ("g_loc", "ndt", 25_000),
        ("g_grid", "occ_out", 700_000), ("occ_out", "g_det", 500_000), ("sf", "g_det", 800),
        ("g_det", "g_plan", 8636), ("g_grid", "g_plan", 92_000), ("occ_out", "g_plan", 1_050_000),
        ("sf", "g_plan", 804), ("t2a", "g_plan", 400), ("g_plan", "ctrl", 7772), ("sf", "ctrl", 804), ("t2a", "ctrl", 400),
    ]
    if os.environ.get("BIG3_DROP_EDGES"):     # diagnostic only: drop "src>dst" edges (comma list)
        _drop = {tuple(x.split(">")) for x in os.environ["BIG3_DROP_EDGES"].split(",")}
        EDGES = [e for e in EDGES if (e[0], e[1]) not in _drop]
    CHAINS = [
        ("P1", ["g_lidarpre_top", "rof_top", "g_grid", "occ_out", "g_det"]),                     # perception: top lidar -> predicted objects
        ("P2", ["g_lidarpre_top", "rof_top", "g_grid", "g_loc", "ndt", "ekf", "sf"]),            # localization: top lidar -> pose
        ("P3", ["imu", "gyro", "ekf", "sf", "ctrl"]),                              # imu fusion -> control
        ("P4", ["g_det", "g_plan", "ctrl"]),                                       # objects -> planning -> control
        ("P5", ["vvc", "gyro", "t2a", "ctrl"]),                                    # vehicle velocity -> acceleration -> control
        ("P6", ["sf", "g_plan", "ctrl"]),                                          # pose -> planning -> control
        ("P7", ["dec_left", "g_lidarpost_left", "g_grid", "g_loc", "ndt", "ekf", "sf"]),           # left lidar -> pose
        ("P8", ["g_grid", "g_plan", "ctrl"]),                                      # occupancy grid -> planning -> control
        ("E2E", ["g_lidarpre_top", "rof_top", "g_grid", "occ_out", "g_det", "g_plan", "ctrl"]),  # end to end, reported separately
        # 10-25 (plan 7.1 C): with measured WCETs P1 (sum 226 > L 200) and P2 (lower bound ~311 > L 300: 230 ms WCET + 27 ms
        # cloud on the link + up to one ekf period of staleness) cannot meet alpha 2 -> split by function at the occupancy
        # grid; P1 / P2 / E2E stay in the table and are reported separately (REPORT_ONLY), not judged against L
        ("S1", ["g_lidarpre_top", "rof_top", "g_grid"]),                           # sensing: top lidar -> merged cloud / grid
        ("Q1", ["g_grid", "occ_out", "g_det"]),                                    # perception: grid -> predicted objects
        ("Q2", ["g_grid", "g_loc", "ndt", "ekf", "sf"]),                           # localization: grid -> pose
    ]
    REPORT_ONLY = {"P1", "P2", "E2E"}
    TOP = PLAN = PERC = LOC = []
    # alpha per chain (10-25 13:50, planned DA of the alpha-2 solve): P1 / P2 / E2E cannot meet alpha 2 -- their WCET sums
    # (lidar group 90 incl. the 3-MB send, grid 53, occ_out 55, det 40 = 238 > 200) exceed it -> 3; P3 / P5 fit alpha 1.
    CHAIN_ALPHA = {"P3": 1, "P5": 1}     # 10-25 (plan 7.1 C): everything else at the target alpha 2
    # 10-25 evening (user definition): the chains are read off the task graph -- from the sink (ctrl) backward along every
    # path to a task without predecessor, one chain per path (86 here) -- and L = WCET sum + transmission times of the
    # chain's flows, rounded up to a multiple of 50 ms (chains_from_dag.py).  BIG3_CHAINS=split restores the chains above.
    if os.environ.get("BIG3_CHAINS", "dag") == "dag":
        from chains_from_dag import dag_chains
        CHAINS = dag_chains(EDGES)
        REPORT_ONLY, CHAIN_ALPHA, L_RULE = set(), {}, "ceil50"
    # strict reads (new value visible only after the consumer's WCET end) are needed only where a consumer synchronises
    # several inputs by stamp: concat inside g_grid (top / left / right clouds from other processes).  occ_grid's two inputs
    # are inside g_grid now (sequential, no race); the planners and det_vox take plain consistent reads.  With strict on
    # every equal-period edge the instance is INFEASIBLE (minimal set: rof_top->g_grid, g_grid->g_plan, occ_out->g_plan,
    # occ_out->g_det: the 66 / 40 / 58-ms jobs cannot all avoid each other's windows inside 100 ms).
    tp.STRICT_FILTER = lambda e: e.endswith("_g_grid")


CHAIN_ALPHA = globals().get("CHAIN_ALPHA", {})
REPORT_ONLY = globals().get("REPORT_ONLY", set())     # chains shown in the DA table but not judged against L


def build(alpha):
    cu_of = {t: cu for cu, ts in PLACEMENT.items() for t in ts}
    assert set(cu_of) == set(TASKS), set(TASKS) ^ set(cu_of)
    tasks = {n: Task(n, T * MS, C * MS, cu_of[n]) for n, (T, C, _) in TASKS.items()}
    flows, locals_, edge_name, nbytes = {}, {}, {}, {}
    for s, d, nb in EDGES:
        es_s, es_d = cu_of[s].split(":")[0], cu_of[d].split(":")[0]
        if es_s == es_d:
            name = f"e_{s}_{d}"; locals_[name] = (s, d)
        else:
            name = f"f_{s}_{d}"
            flows[name] = Flow(name, s, d, wire_us(nb) + SW_PROC, tuple(ROUTE[(es_s, es_d)]), 7 if d in Q7 else 6,
                               hop=(wire_us(1472) + SW_PROC) if nb > 1472 else 0)
            nbytes[name] = nb
        edge_name[(s, d)] = name
    switch_links = frozenset(l for r in ALL_ROUTES for l in r if l.startswith("s"))
    inst = Instance(H, tasks, flows, switch_links, locals_)
    chains = []
    for name, ts in CHAINS:
        for a, b in zip(ts, ts[1:]):
            assert (a, b) in edge_name, (name, a, b)
        L = int(CHAIN_ALPHA.get(name, alpha) * sum(sorted({TASKS[t][0] for t in ts})) * MS)   # 10-25: per-chain alpha (grouped)
        es = [edge_name[(a, b)] for a, b in zip(ts, ts[1:])]
        if globals().get("L_RULE") == "ceil50":     # 10-25 evening: WCETs + transmission times, rounded up to 50 ms
            from chains_from_dag import bound_us
            L = bound_us(ts, {t: TASKS[t][1] * MS for t in ts}, sum(flows[e].length for e in es if e in flows))
        chains.append((name, ts, es, L))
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
    nums = [float(a) for a in sys.argv[1:] if a.replace(".", "").isdigit()]
    gen_budget = nums[0] if nums else 900.0
    cp_time = nums[1] if len(nums) > 1 else 300.0
    alpha = next((float(a.split("=")[1]) for a in sys.argv[1:] if a.startswith("--alpha=")), 3.0)
    o2o = "--one-to-one" in sys.argv
    nocheck = "--nocheck" in sys.argv
    cons = "strict" if "--consistent=strict" in sys.argv else ("--consistent" in sys.argv)   # 10-25: same read offset in every
    # period on equal-period edges (event-driven consumers); strict: a "not yet" value may appear only after the consumer's end
    tp.DDS_TX, tp.DDS_RX, tp.GUARD = 300, 25, int(os.environ.get("BIG3_GUARD", 1000))
    # 10-25 (plan 7.1 C): with the lean egress filters a cloud is handed to the host queue in a few ms and sent after the job
    # -> the grouped instance drops the in-job-send rules (BIG3_SYNC_SEND=1 brings them back for the old instances)
    if os.environ.get("BIG3_SYNC_SEND", "0" if os.environ.get("BIG3_GROUPED") else "1") == "1":     # 10-25: cloud senders transmit inside their job (see testbed_pipeline)
        _src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "make_cfg.py"), encoding="utf-8").read()
        _node = next(n for n in ast.parse(_src).body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "BIG3_BIG")
        tp.SYNC_SEND_SRC = set(ast.literal_eval(_node.value))      # read, not imported: make_cfg runs its generation on import
        if os.environ.get("BIG3_SYNC_SEND_ONLY"):               # 10-25: restrict to some senders (all of BIG3_BIG is infeasible)
            tp.SYNC_SEND_SRC &= set(os.environ["BIG3_SYNC_SEND_ONLY"].split(","))
    inst, chains, nbytes = build(alpha)
    if os.environ.get("BIG3_GROUPED"):
        _src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "make_cfg.py"), encoding="utf-8").read()
        _node = next(n for n in ast.parse(_src).body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "BIG3_BIG")
        tp.UNSHAPED_SRC = set(ast.literal_eval(_node.value))          # make_cfg leaves these senders' flows unclassified (class 5)
        if os.environ.get("CLASSIFY_FRAGMENTED", "1") == "1":       # 10-26 (plan 8): the clouds are marked + shaped like every flow
            tp.UNSHAPED_SRC = set()
        _size = {(a, b): sz for a, b, sz in EDGES}
        # 10-28 (TBBIG3IW2_1): BIG3_LOCAL_GUARD_KB (default 1000) = size from which a LOCAL edge gets the 2-ms guard.  The
        # 150-KB clouds g_lidarpost_left/right -> g_grid had NO guard: lidarpost 13 (WCET 2) -> g_grid 15, i.e. < 1 ms for
        # the inter-process DDS delivery, and concat found the set incomplete in ~13 of 228 cycles ("is nullptr, skipping")
        _gmin = int(os.environ.get("BIG3_LOCAL_GUARD_KB", "1000")) * 1000
        tp.LOCAL_GUARD = {e: 2000 for e, (a, b) in inst.locals.items() if _size.get((a, b), 0) >= _gmin}
        print(f"local guard (>= {_gmin // 1000} KB between processes):", sorted(tp.LOCAL_GUARD))
        # 10-28 (TBBIG3IW3_1): per-flow serialisation delay and completion guard proportional to the sample size
        # (BIG3_TX_US_PER_MB, BIG3_GUARD_US_PER_MB; default 0 = old model).  3 MB at 4600/2000 -> +13.8 ms before the first
        # fragment, +6 ms guard after the modelled completion; see testbed_pipeline.FLOW_EXTRA.
        _txmb, _gmb = int(os.environ.get("BIG3_TX_US_PER_MB", "0")), int(os.environ.get("BIG3_GUARD_US_PER_MB", "0"))
        if _txmb or _gmb:
            tp.FLOW_EXTRA = {f: (nbytes[f] * _txmb // 1_000_000, nbytes[f] * _gmb // 1_000_000) for f in inst.flows if nbytes[f] >= 100_000}
            print("flow extra (tx, guard) us:", {f: v for f, v in tp.FLOW_EXTRA.items()})
    core, link = loads(inst)
    print(f"BIG3: {len(inst.tasks)} tasks, {len(inst.flows)} flows, {len(inst.locals)} local edges, "
          f"{sum(inst.nf(f) for f in inst.flows)} frames/hp, {len(chains)} chains, alpha {alpha}, GUARD {tp.GUARD} us")
    print("core load:", {k: f"{v * 100:.0f}%" for k, v in sorted(core.items())})
    print("busiest links:", [(k, f"{v * 100:.1f}%") for k, v in sorted(link.items(), key=lambda kv: -kv[1])[:6]])
    for name, ts, edges, L in chains:
        wc = sum(TASKS[t][1] for t in ts)
        print(f"  {name}: L={L // MS} ms  sum WCET {wc} ms  {len(ts)} tasks  {'->'.join(ts)}"[:230])
    t0 = time.perf_counter()
    if "--nojld" in sys.argv:      # fallback (10-24): no Generate; CP-SAT schedules the periodic jobs + flows only (reads = induced)
        pref = set(e for ch in chains for e in ch[2]) if "--prefer-chains" in sys.argv else None   # 10-25: data age
        if "--prefer-chains" in sys.argv:      # 10-25 (plan 7.1 C): minimise the span of every chain judged against L
            def _ends(e):
                return (inst.flows[e].src, inst.flows[e].dst) if e in inst.flows else inst.locals[e]
            tp.DA_SPAN = [(e, *_ends(e)) for ch in chains if ch[0] not in REPORT_ONLY for e in ch[2]
                          if inst.tasks[_ends(e)[0]].T == inst.tasks[_ends(e)[1]].T]
            print(f"  data-age span terms: {len(tp.DA_SPAN)} equal-period chain edges")
            tp.CHAIN_L = [(ch[0], ch[2], inst.tasks[ch[1][-1]].C, ch[3]) for ch in chains if ch[0] not in REPORT_ONLY
                          and all(inst.tasks[t].T == inst.hp for t in ch[1])]     # 10-25: exact DA -> L is hard
            if os.environ.get("BIG3_HARD") is not None:     # diagnostic: which chains are hard (comma list)
                tp.CHAIN_L = [c for c in tp.CHAIN_L if c[0] in os.environ["BIG3_HARD"].split(",")]
            print(f"  hard chain bounds (one job per hp): {[c[0] for c in tp.CHAIN_L]}")
        sched, st = schedule(inst, [], send_at_finish=True, ms_grid=True, time_limit=cp_time, compact=True, consistent_reads=cons,
                             prefer_same_cycle=pref)
        print(f"  CP-SAT (no JLDs): {st} ({time.perf_counter() - t0:.0f} s)", flush=True)
        if sched is None:
            print("no schedule"); return
        result = {"psi": {}, "jl": [], "sched": sched}
        gen = None
    else:
        result = None
        gen = Generator(inst, chains, check=not nocheck, verbose=False)
        pref = None
        if "--prefer-chains" in sys.argv:      # 10-26 (plan 8): the exact scheduler of the method also minimises the chains'
            # data age (same span terms as the --nojld path) -- the JLDs only GUARANTEE L, the objective makes it fresh
            def _ends(e):
                return (inst.flows[e].src, inst.flows[e].dst) if e in inst.flows else inst.locals[e]
            pref = set(e for ch in chains for e in ch[2])
            tp.DA_SPAN = [(e, *_ends(e)) for ch in chains if ch[0] not in REPORT_ONLY for e in ch[2]
                          if inst.tasks[_ends(e)[0]].T == inst.tasks[_ends(e)[1]].T]
            print(f"  data-age span terms: {len(tp.DA_SPAN)} equal-period chain edges")
            # 10-28: BIG3_SPAN_CAP="T08:230000,L08:180000" -- hard cap (us) on the sum of a chain's equal-period span terms,
            # i.e. its planned data age up to the last equal-period task (the ctrl hop is not a span term).  Used to force a
            # full period of margin on the occ_out->g_plan chains, whose +100-ms cycles (no new grid, 9.61-Hz lidar) sat
            # exactly on the 90 % line in TBBIG3I_1 / TBBIG3IW_2.
            if os.environ.get("BIG3_SPAN_CAP"):
                caps = dict((kv.split(":")[0], int(kv.split(":")[1])) for kv in os.environ["BIG3_SPAN_CAP"].split(","))
                span_edges = {e for e, _, _ in tp.DA_SPAN}
                tp.CHAIN_L = [(ch[0], [e for e in ch[2] if e in span_edges], 0, caps[ch[0]]) for ch in chains if ch[0] in caps]
                print(f"  span caps (us): {[(c[0], c[3]) for c in tp.CHAIN_L]}")
    for ch in (chains if gen else []):
        name, ts, edges, L = ch
        for l in range(inst.n(ts[-1])):
            th = theta(inst, ch, l)
            if th > gen.reach(ch, len(ts) - 1, l):
                print(f"NO DA-guaranteed set: {name} sink {l} needs {th} > reach {gen.reach(ch, len(ts) - 1, l)}")
                return
    if result is None:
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
                  f"{len(jl)} JLDs", flush=True)
            sched, st = schedule(inst, jl, send_at_finish=True, ms_grid=True, time_limit=cp_time, compact=True, consistent_reads=cons,
                                 prefer_same_cycle=pref)
            print(f"  CP-SAT: {st} ({time.perf_counter() - t0:.0f} s)", flush=True)
            if sched is not None:
                result.update(psi=psi, jl=jl, sched=sched)
                raise Stop()
            if os.environ.get("BIG3_DIAG"):      # which CP-only constraint kills the set? (table itself is consistent)
                json.dump(jl, open("tb_big3_failed_jlds.json", "w"))
                for kw in ({"send_at_finish": False}, {"ms_grid": False}, {"send_at_finish": False, "ms_grid": False}):
                    s2, st2 = schedule(inst, jl, time_limit=60, compact=False, **{"send_at_finish": True, "ms_grid": True, **kw})
                    print(f"  diag {kw}: {st2}", flush=True)
                raise Stop()
            if os.environ.get("BIG3_DIAG"):      # which CP-only constraint kills the set? (table itself is consistent)
                json.dump(jl, open("tb_big3_failed_jlds.json", "w"))
                for kw in ({"send_at_finish": False}, {"ms_grid": False}, {"send_at_finish": False, "ms_grid": False}):
                    s2, st2 = schedule(inst, jl, time_limit=60, compact=False, **{"send_at_finish": True, "ms_grid": True, **kw})
                    print(f"  diag {kw}: {st2}", flush=True)
                raise Stop()

    if gen is None:
        orig = None
    else:
        orig = gen._search

    def guarded(*a, **k):
        if time.perf_counter() - t0 > gen_budget:
            raise Stop()
        return orig(*a, **k)
    if gen is not None:
      gen._search = guarded
      gen.out = CB()
      seq = gen.items()
      req = {(ch[0], len(ch[1]) - 1, l): theta(inst, ch, l) for ch in chains for l in range(inst.n(ch[1][-1]))}
    try:
        if gen is None:
            raise Stop()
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
    if gen is not None:
        print(f"Generate: {gen.stats.nodes} nodes, {gen.stats.checks} checks, {gen.stats.rejected} rejected, {time.perf_counter() - t0:.0f} s")
    if not result:
        print("no schedule within the budget"); return
    sched = result["sched"]
    da = tp.measured_reads_and_da(inst, chains, sched)
    worst = {}
    for (name, l), (d, L, path) in da.items():
        worst[name] = max(worst.get(name, 0), d)
    Ls = dict((c[0], c[3]) for c in chains)
    print("planned max DA (WCET) per chain [ms]:", {k: f"{v / MS:.1f}/{Ls[k] // MS}" + (" (report only)" if k in REPORT_ONLY else "")
                                                    for k, v in sorted(worst.items())})
    over = [k for k, v in worst.items() if k not in REPORT_ONLY and v > Ls[k]]
    print("judged chains over L:", over or "none")
    out = {"L": {c[0]: c[3] for c in chains}, "alpha": alpha,
           "chains": [{"name": c[0], "tasks": c[1], "edges": c[2], "L": c[3]} for c in chains],
           "tasks": {t.name: {"T": t.T, "C": t.C, "cu": t.cu} for t in inst.tasks.values()},
           "flows": {f.name: {"src": f.src, "dst": f.dst, "length": f.length, "route": list(f.route), "queue": f.queue,
                              "bytes": nbytes[f.name]} for f in inst.flows.values()},
           "locals": {e: list(v) for e, v in inst.locals.items()},
           "jlds": result["jl"], "sched_us": sched, "one_to_one": o2o, "consistent_reads": cons,
           "wcet_estimated": [n for n, (_, _, m) in TASKS.items() if not m]}
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), f"tb_big3{'_1to1' if o2o else ''}{'_nocheck' if nocheck else ''}{'_nojld' if '--nojld' in sys.argv else ''}.json")
    json.dump(out, open(path, "w"), indent=1)
    print("written", path)


if __name__ == "__main__":
    # 10-26: the 38-chain instance makes Generate recurse ~3 frames per decided consumer job (> 1000 levels) -> large
    # recursion limit, and the search runs in a thread with a 128-MB stack (Windows: < 256 MB) so that the C stack does not overflow
    import threading
    sys.setrecursionlimit(200000)
    threading.stack_size(128 * 1024 * 1024)
    _t = threading.Thread(target=main); _t.start(); _t.join()
