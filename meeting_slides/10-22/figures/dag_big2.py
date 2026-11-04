"""Task graph of the BIG2 instance (25 Autoware tasks, 19 flows, 29 local edges) -> dag_big2.png"""
import json, os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

HERE = os.path.dirname(os.path.abspath(__file__))
TB = os.path.join(HERE, "..", "..", "..", "jld_pruning", "cosynth", "testbed_out", "big2", "deploy", "big2a", "tb.json")
j = json.load(open(TB)); T, F, L = j["tasks"], j["flows"], j["locals"]
LABEL = {"dag": "harness", "olf": "object_lanelet_filter", "track": "multi_object_tracker", "pred": "map_based_prediction",
         "bpp": "behavior_path_planner", "bvp": "behavior_velocity_planner", "ebs": "elastic_band_smoother",
         "popt": "path_optimizer", "mvp": "motion_velocity_planner", "cruise": "obstacle_cruise_planner",
         "ss": "scenario_selector", "soc": "surround_obstacle_checker", "evls": "ext_velocity_limit_selector",
         "vs": "velocity_smoother", "pv": "planning_validator", "ctrl": "trajectory_follower", "gate": "vehicle_cmd_gate",
         "veh": "simple_planning_simulator", "sf": "stop_filter", "sd": "shift_decider", "cv": "control_validator",
         "pe": "planning_evaluator", "ldc": "lane_departure_checker", "aeb": "autonomous_emergency_braking",
         "omtm": "operation_mode_transition_mgr"}
# x: ES1 column 0..6, ES3 column 10..16; y top to bottom follows the planning chain
P = {"dag": (3.0, 13.0),
     "sf": (0.6, 11.6), "bpp": (3.0, 11.6), "bvp": (3.0, 10.5), "ebs": (3.0, 9.4), "popt": (3.0, 8.3), "mvp": (3.0, 7.2),
     "cruise": (3.0, 6.1), "ss": (3.0, 5.0), "vs": (3.0, 3.9), "pv": (3.0, 2.8), "soc": (0.6, 6.1), "evls": (0.6, 5.0),
     "sd": (5.6, 1.4),
     "olf": (13.0, 13.0), "track": (13.0, 11.9), "pred": (13.0, 10.8), "veh": (10.2, 8.3), "ctrl": (13.0, 2.8),
     "gate": (13.0, 1.4), "cv": (15.6, 4.2), "pe": (15.6, 9.4), "ldc": (9.9, 6.1), "aeb": (9.9, 5.0), "omtm": (9.9, 2.8)}
fig, ax = plt.subplots(figsize=(16, 11))
ax.set_xlim(-1.2, 17.4); ax.set_ylim(0.3, 14.2); ax.axis("off")
ax.text(3.0, 14.0, "ES1  (core 1: 13 planning / localization tasks;  harness on core 6)", ha="center", fontsize=13, weight="bold")
ax.text(13.0, 14.0, "ES3  (core 2: vehicle, perception, control, monitoring: 11 tasks)", ha="center", fontsize=13, weight="bold")
ax.plot([-1.0, 7.0], [13.75, 13.75], color="gray", lw=0.8); ax.plot([9.2, 17.2], [13.75, 13.75], color="gray", lw=0.8)
W, H = 2.3, 0.72
for t, (x, y) in P.items():
    col = "#dbe9ff" if t in ("dag", "veh") else ("#dff3d9" if T[t]["cu"].startswith("es3") else "#ffe9cc")
    ax.add_patch(FancyBboxPatch((x - W / 2, y - H / 2), W, H, boxstyle="round,pad=0.02,rounding_size=0.08", fc=col, ec="k", lw=0.8))
    ax.text(x, y + 0.12, f"{t}  ({LABEL[t]})", ha="center", va="center", fontsize=7.4, weight="bold")
    ax.text(x, y - 0.2, f"T={T[t]['T'] // 1000} ms   C={T[t]['C'] / 1000:g} ms", ha="center", va="center", fontsize=6.8)


def arrow(a, b, color, lw, style="-", rad=0.0):
    (xa, ya), (xb, yb) = P[a], P[b]
    dx, dy = xb - xa, yb - ya
    # start / end on the box border, horizontally if the boxes are side by side
    if abs(dx) > W:
        sa = (xa + (W / 2 if dx > 0 else -W / 2), ya); sb = (xb - (W / 2 if dx > 0 else -W / 2), yb)
    else:
        sa = (xa, ya + (H / 2 if dy > 0 else -H / 2)); sb = (xb, yb - (H / 2 if dy > 0 else -H / 2))
    ax.add_patch(FancyArrowPatch(sa, sb, arrowstyle="-|>", mutation_scale=9, color=color, lw=lw, ls=style,
                                 connectionstyle=f"arc3,rad={rad}", shrinkA=0, shrinkB=0, zorder=1))


for n, f in F.items():
    col = "#b02020" if f["queue"] == 7 else "#1f6fb0"
    rad = {"f_dag_pe": 0.25, "f_pv_pe": -0.3, "f_pv_cv": -0.25, "f_sf_pe": 0.35, "f_sf_cv": 0.3, "f_sf_ldc": 0.15, "f_sf_omtm": 0.3,
           "f_sf_ctrl": 0.4, "f_veh_cruise": 0.1, "f_veh_sd": -0.2, "f_ctrl_sd": 0.0, "f_pred_bvp": 0.05, "f_pred_mvp": 0.1,
           "f_pred_cruise": 0.15, "f_pred_bpp": 0.0, "f_dag_olf": 0.0, "f_pv_ctrl": 0.0, "f_sd_gate": 0.0, "f_veh_sf": 0.3}.get(n, 0.0)
    arrow(f["src"], f["dst"], col, 1.4, "-", rad)
for n, (a, b) in L.items():
    rad = {"e_sf_popt": -0.25, "e_sf_mvp": -0.3, "e_sf_cruise": -0.35, "e_sf_ss": -0.4, "e_sf_vs": -0.45, "e_sf_pv": -0.5,
           "e_sf_ebs": -0.2, "e_sf_bvp": -0.15, "e_veh_pe": 0.2, "e_veh_ctrl": -0.3, "e_ctrl_cv": 0.2, "e_pred_pe": 0.0,
           "e_veh_aeb": 0.0, "e_omtm_gate": 0.0, "e_evls_vs": 0.0, "e_soc_evls": 0.0}.get(n, 0.0)
    arrow(a, b, "#808080", 1.0, "-", rad)
ax.text(-1.1, 0.55, "red arrow = flow in class 7 (control inputs);  blue arrow = flow in class 6;  grey = local edge (same core, shared memory);  "
        "blue box = source task (harness, vehicle);\nE10 = veh -> aeb (local), E8 = pred -> pe (local); all 19 flows use the ES3 <-> ES1 path "
        "(4 switches); 12 chains, L = sum of the distinct periods.", fontsize=8.5, va="bottom")
fig.tight_layout()
out = os.path.join(HERE, "dag_big2.png"); fig.savefig(out, dpi=150); print("wrote", out)
