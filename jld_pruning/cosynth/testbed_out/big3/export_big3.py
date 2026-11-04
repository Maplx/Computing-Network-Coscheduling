"""export_big3.py <tb_big3.json> <out.csv>  (local): run-table rows of the BIG3 schedule for run_table.py on the three hosts.
One row per scheduled task (release offsets in ms, pinned core, fixed Cyclone config per role) plus the environment:
  rs  : bag       rosbag player (ES3, free running; the decoders read its packets locally)
  es2 : env3      Autoware vehicle TF + map loaders + localization/sensing environment (pose initializer, GNSS poser,
                  automatic init); big3_env.sh kills the nodes that the schedule runs itself
  cnc : maps      lanelet2 map of the rosbag map for the planners
"""
import csv, io, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import testbed_pipeline as tp

MS, H = 1000, 100000
# 10-24: the shipped planners' obstacle inputs come from the real perception (occ_out / occ_grid on ES2, best-effort class 5
# until the edges are in the instance) instead of BIG2's empty dummies; traffic signals stay a dummy (big3_route.py)
SPLIT_ES2 = os.environ.get("BIG3_SPLIT_ES2", "1") == "1"     # 10-25: ES2 job thread on cpu n, DDS threads on sibling n+8
PERC_IN = "PC_IN=/perception/obstacle_segmentation/pointcloud GRID_IN=/perception/occupancy_grid_map/map"
OPM = "OPMODE_IN=/tt/op_mode_state"
# 10-25 (TBBIG3_23): behavior_path_planner subscribes /system/operation_mode/state by its ABSOLUTE name (no launch remap),
# so it waited ("waiting for operation_mode") although the route was set.  Every scheduled node except the publisher
# (omtm) gets a global remap of that name to the environment's topic; nodes that do not use it ignore the rule.
OPM_REMAP = " /system/operation_mode/state:=/tt/op_mode_state"   # 10-25: operation mode from big3_route.py (see there)
EXTRA = {"ndt": "TT_CLIENT_THREAD=1", "vs": "VS_IN=/tt/traj_ss " + OPM, "ss": OPM, "ctrl": OPM, "gate": OPM, "cruise": "CRUISE_IN=/tt/traj_mvp", "track": "TRACK_IN=/tt/objects_filtered",
         "sf": "SF_IN=/localization/pose_twist_fusion_filter/kinematic_state",
         # 10-25 (DAG scale-down, BIG3_GROUPED): the merged groups take the union of their members' environment
         "g_det": "TRACK_IN=/tt/objects_filtered",
         # 10-28 (BIG3_CONCAT_TIMEOUT, TBBIG3IW4_1): concat's timeout timer runs on sim time, which advances ~104 ms INSIDE g_grid's
         # job when the pending /clock messages are processed, so with timeout_sec 0.1 a set whose top cloud is a few ms late
         # is published without it in the same job ("top is nullptr", 5 % of the cycles).  With every input present every
         # cycle (one-per-release lidars) a complete set publishes at once; a long timeout only guards against a missing cloud.
         "g_grid": (f"CONCAT_TIMEOUT={os.environ['BIG3_CONCAT_TIMEOUT']}" if os.environ.get("BIG3_CONCAT_TIMEOUT") else ""),
         # 10-25 (plan 7.1): decode only the newest queued scan per release (9.6-Hz bag vs 10-Hz releases)
         # 10-28 (BIG3_ONE_PER_RELEASE=1, TBBIG3IW3_1): the recorded scans jitter +-30 ms, "latest only" lost 3.4 % of the top
         # scans at any phase -> one scan per release from a FIFO (tt_load TT_ONE_PER_RELEASE, cap TT_FIFO_MAX 4: the left /
         # right lidars run at 10.38 Hz at bag rate 1.040688 and drop their surplus at the cap instead of growing the queue)
         "g_lidarpre_top": ("TT_ONE_PER_RELEASE" if os.environ.get("BIG3_ONE_PER_RELEASE") else "TT_LATEST_ONLY") + "=/sensing/lidar/top/velodyne_packets",
         "dec_left": ("TT_ONE_PER_RELEASE" if os.environ.get("BIG3_ONE_PER_RELEASE") else "TT_LATEST_ONLY") + "=/sensing/lidar/left/velodyne_packets",
         "dec_right": ("TT_ONE_PER_RELEASE" if os.environ.get("BIG3_ONE_PER_RELEASE") else "TT_LATEST_ONLY") + "=/sensing/lidar/right/velodyne_packets",
         # 10-28 (BIG3_RELEASE_TIMERS=1, TBBIG3IW4_1): the planners' 100-ms sim-time timers are driven by the release (tt_load
         # TT_RELEASE_TIMERS): no empty g_plan jobs (timer not due / jumped) and no double runs when sim time runs 4 % fast
         "g_plan": ("TT_RELEASE_TIMERS=100 " if os.environ.get("BIG3_RELEASE_TIMERS") else "") + PERC_IN + " VS_IN=/tt/traj_ss CRUISE_IN=/tt/traj_mvp " + OPM + " BVP_MODULES=[autoware::behavior_velocity_planner::StopLineModulePlugin,autoware::behavior_velocity_planner::CrosswalkModulePlugin,autoware::behavior_velocity_planner::DetectionAreaModulePlugin,autoware::behavior_velocity_planner::NoStoppingAreaModulePlugin]",
         "bpp": PERC_IN, "mvp": PERC_IN,       # 10-25: soc / aeb no longer subscribe the obstacle cloud (they do not use it)
         "bvp": PERC_IN + " BVP_MODULES=[autoware::behavior_velocity_planner::StopLineModulePlugin,autoware::behavior_velocity_planner::CrosswalkModulePlugin,autoware::behavior_velocity_planner::DetectionAreaModulePlugin,autoware::behavior_velocity_planner::NoStoppingAreaModulePlugin]"}
# 10-24: NDT and the compare-map filter call the map loader's service from inside their callbacks (nested client wait); under
# tt_load's single-threaded spin_some that never returns (initialization stuck in state 2), so they run as FREE processes
# of the environment (big3_env.sh) for now -- not time-triggered.  The schedule still contains them.
ENV_FREE = set()   # 10-25 (big3v): NDT scheduled too (TT_CLIENT_THREAD: its map-loader replies on a background thread)   # 10-25: det_cmap back in the table (static whole map, no service call -> no deadlock under tt_load)
# 10-24: TT_SPIN_ALL_MS=50 -> tt_load drains all pending input per release (spin_all); without it a 30-Hz input into a
# 20-Hz node lagged 3.5 s (vehicle twist -> gyro odometer timeout -> EKF without velocity, TBBIG3_12..16)
MAP = {"cnc": "/exp/distributed_tt/map_rosbag", "es2": "/home2/big2_deploy/sample/sample-map-rosbag", "rs": "/exp/sample/sample-map-rosbag"}


def rows_for(pj):
    sched = pj["sched_us"]
    # 10-25 (plan 7.1 D, grouped instance): the bag starts once the ROS graph has settled (wait_discovery.py) instead of after
    # a fixed 150 s, and the route goal is given (learned in TBBIG3_49) instead of learned from the first lap
    bag_env = ('BAG_WAIT=\"--min=20 --quiet=10 --timeout=120\"' if os.environ.get("BIG3_GROUPED") else "BAG_DELAY_S=150")
    route_env = (' ROUTE_FLAGS=\"--engage --goal=89545.979,42385.816,42.865,2.11\"' if os.environ.get("BIG3_GROUPED") else "")
    # 10-28 (user decision, option 1): BIG3_BAG_RATE=1.04 plays the bag at the rate that makes the 9.61-Hz top lidar exactly
    # 10 Hz (= the period the schedule assumes; TBBIG3IW_2's *08 violations were the 33 cycles without a new scan) -- all
    # sensors and /clock 4 % faster; the knob is the chain_node bag role's BAG_RATE (patch_bag_rate.py, 10-25)
    bag_env += (f" BAG_RATE={os.environ['BIG3_BAG_RATE']}" if os.environ.get("BIG3_BAG_RATE") else "")
    # 10-28: BIG3_BAG_PHASE_MS=<ms> -> the bag role starts the player paused and resumes it so that the regular top scans
    # arrive at this phase of the hyperperiod (bag_start.py; the first regular top scan sits 197.8 ms into the bag)
    bag_env += (f" BAG_PHASE_MS={os.environ['BIG3_BAG_PHASE_MS']} BAG_SCAN_OFF_MS={os.environ.get('BIG3_BAG_SCAN_OFF_MS', '197.8')}"
                if os.environ.get("BIG3_BAG_PHASE_MS") else "")
    rows = [("rs", "bag", "-", "", f"CYCLONEDDS_URI=file://{tp.CFG_DIR['rs']}/bag.xml BAG=/exp/sample/sample-rosbag-1200s {bag_env}"),   # 10-25: see chain_node bag) and BIG3_PLAN 6.2
            ("es2", "env3", "-", "", f"CYCLONEDDS_URI=file://{tp.CFG_DIR['es2']}/env3.xml MAP3={MAP['es2']}"
                                     + (" REINIT_START_S=15 REINIT_POSE=89571.156,42301.191,-3.155,-0.008622,-0.001730,0.287559,0.957722"
                                        if os.environ.get("BIG3_GROUPED") else "")),   # 10-25 (plan 7.1 D; start pose learned in TBBIG3G_7)   # auto indices + explicit peers of ES1/ES3 (make_cfg)
            ("rs", "maps", "-", "", f"CYCLONEDDS_URI=file://{tp.CFG_DIR['rs']}/maps.xml MAP={MAP['rs']}"),
            ("cnc", "maps", "-", "", f"CYCLONEDDS_URI=file://{tp.CFG_DIR['cnc']}/maps.xml MAP={MAP['cnc']}"),
            # 10-24 planning environment on ES1: mission planner (BIG2 role, free core 2) + route helper (big3_route.py)
            ("cnc", "mission", "100:50", "", f"CYCLONEDDS_URI=file://{tp.CFG_DIR['cnc']}/mission.xml MAP={MAP['cnc']} {OPM} "
                                             'TT_EXTRA_ARGS="-p=use_sim_time:=true -p=check_footprint_inside_lanes:=false /system/operation_mode/state:=/tt/op_mode_state" RT="taskset -c 2"'),
            ("cnc", "route3", "100:0", "", f"CYCLONEDDS_URI=file://{tp.CFG_DIR['cnc']}/route3.xml RT=\"taskset -c 2\"{route_env}"),
            ("cnc", "wait3", "-", "", "")]   # foreground row: run_table.py keeps the run alive for run_s (patched to treat wait3 as the driver)
    for t, v in pj["tasks"].items():
        if t in ENV_FREE:
            continue
        es, core = v["cu"].split(":")
        host = tp.HOST[es]
        n = H // v["T"]
        offs = sorted(sched[f"{t}.{k}"] // MS for k in range(n))
        table = f"{H // MS}:" + ",".join(str(o) for o in offs)
        role = tp.ROLE.get(t, t)
        # 10-25 (TBBIG3_30): with the whole process pinned to its compute core, a node's DDS receive thread (normal priority)
        # cannot run while any job thread of that core runs at FIFO 80; a large cloud that arrives while e.g. occ_out
        # overruns is not yet received when ground starts -> ground idle, the obstacle chain at 35-64 %.  ES2 (8 cores x 2
        # hyperthreads, cpu n and n+8 siblings, every group on its own physical core n): the process starts on the sibling
        # n+8 (DDS threads stay there), only the job thread moves to n (tt_load TT_JOB_CPU, BIG2's core split).
        cpu = int(core[1:])
        pin = f'TT_JOB_CPU={cpu} RT="taskset -c {cpu + 8}"' if (host == "es2" and SPLIT_ES2) else f'RT="taskset -c {cpu}"'
        extra = f"CYCLONEDDS_URI=file://{tp.CFG_DIR[host]}/{role}.xml " + ((EXTRA[t] + " ") if t in EXTRA else "") + (f'TT_EXTRA_ARGS="-p=use_sim_time:=true{OPM_REMAP if t != "omtm" else ""}" TT_PRIO=80 TT_SPIN_ALL_MS=50 {pin}')
        rows.append((host, role, table, "", extra))
    return rows


if __name__ == "__main__":
    pj = json.load(open(sys.argv[1]))
    rows = rows_for(pj)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["host", "role", "table", "jld_offset", "extra"])
    w.writerows(rows)
    open(sys.argv[2], "w", newline="\n").write(buf.getvalue())
    print("written", sys.argv[2], len(rows), "rows")
