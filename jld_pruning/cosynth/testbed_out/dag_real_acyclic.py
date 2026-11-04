import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

fig, ax = plt.subplots(figsize=(13.5, 9.5))
# name: (x, y, host, T, C, core, new)
N = {
 "dag":   (5.2, 9.3, "ES1", 100, 1, "-", False),
 "olf":   (7.3, 9.3, "ES3", 100, "?", 3, True),
 "track": (1.0, 8.4, "ES2", 100, 2, 2, False), "pred": (1.0, 7.3, "ES2", 100, 1, 3, False),
 "cruise":(5.2, 7.3, "ES1", 100, 2, 2, False), "vs": (5.2, 6.2, "ES1", 100, 5, 3, False), "pv": (5.2, 5.1, "ES1", 100, 2, 4, False),
 "veh":   (9.4, 8.0, "ES3", 25, 1, 4, False),
 "ctrl":  (9.4, 6.4, "ES3", 50, 3, 2, False),  "gate": (9.4, 5.1, "ES3", 100, 1, 3, False),
 "sf":    (5.2, 3.6, "ES1", 25, "?", 2, True),  "sd": (5.2, 2.2, "ES1", 50, "?", 4, True),
 "cv":    (1.0, 3.6, "ES2", 100, "?", 4, True),
 "pe":    (9.4, 3.6, "ES3", 100, "?", 4, True),
}
W, H = 1.2, 0.64
FULL = {"olf": "object_lanelet_filter", "sf": "stop_filter", "sd": "shift_decider", "cv": "control_validator", "pe": "planning_evaluator",
        "track": "multi_object_tracker", "pred": "map_based_prediction", "cruise": "obstacle_cruise_planner", "vs": "velocity_smoother",
        "pv": "planning_validator", "ctrl": "trajectory_follower", "gate": "vehicle_cmd_gate -> actuator", "veh": "vehicle (simulator): sensors out", "dag": "harness (stimulus)"}
for n, (x, y, host, T, C, core, new) in N.items():
    ax.add_patch(FancyBboxPatch((x - W / 2, y - H / 2), W, H, boxstyle="round,pad=0.02,rounding_size=0.08",
                                fc="#d9efd9" if new else "#fbe3c9", ec="#2e7d32" if new else "#a0522d", lw=1.6 if new else 1.3))
    ax.text(x, y + 0.11, n, ha="center", va="center", fontsize=10, weight="bold")
    ax.text(x, y - 0.17, f"T{T} C{C} c{core}", ha="center", va="center", fontsize=7.5, color="#333")
    ax.text(x, y - 0.5, FULL[n], ha="center", va="top", fontsize=7, color="#666", style="italic")

PATH = {("ES1", "ES2"): "#b02020", ("ES2", "ES1"): "#b02020", ("ES1", "ES3"): "#1f7a3a", ("ES3", "ES1"): "#1f7a3a",
        ("ES3", "ES2"): "#1d4fa8", ("ES2", "ES3"): "#1d4fa8"}
# (src, dst, label or None=local, rad, label fraction)
E = [
 ("dag", "olf", "objects", 0.0, 0.5), ("olf", "track", "objects", -0.1, 0.5),
 ("track", "pred", None, 0, 0), ("pred", "cruise", "pred. objects", 0.0, 0.5),
 ("cruise", "vs", None, 0, 0), ("vs", "pv", None, 0, 0),
 ("pv", "ctrl", "trajectory", 0.0, 0.3), ("ctrl", "gate", None, 0, 0),
 ("veh", "sf", "odometry", 0.0, 0.25), ("sf", "cruise", None, 0, 0), ("sf", "vs", None, 0, 0),
 ("sf", "ctrl", "odometry", 0.0, 0.55), ("veh", "cruise", "accel.", 0.0, 0.3),
 ("veh", "ctrl", None, 0, 0),
 ("ctrl", "sd", "control cmd", 0.0, 0.4), ("veh", "sd", "gear report", 0.0, 0.6),
 ("sd", "gate", "gear cmd", 0.0, 0.55),
 ("pv", "cv", "trajectory", 0.0, 0.45), ("ctrl", "cv", "pred. trajectory", 0.25, 0.5), ("sf", "cv", "odometry", 0.0, 0.5),
 ("pv", "pe", "trajectory", 0.0, 0.6), ("pred", "pe", "pred. objects", -0.3, 0.5), ("sf", "pe", "odometry", 0.0, 0.5),
]
def edge_pt(n, other):
    x, y = N[n][0], N[n][1]; ox, oy = N[other][0], N[other][1]
    dx, dy = ox - x, oy - y
    if abs(dx) * H > abs(dy) * W:
        return (x + (W / 2 if dx > 0 else -W / 2), y + dy * (W / 2) / abs(dx))
    return (x, y + (H / 2 if dy > 0 else -H / 2))
import math
# acyclicity check (Kahn)
adj = {n: [] for n in N}; indeg = {n: 0 for n in N}
for a, b, *_ in E: adj[a].append(b); indeg[b] += 1
q = [n for n in N if indeg[n] == 0]; seen = 0
while q:
    n = q.pop(); seen += 1
    for m in adj[n]:
        indeg[m] -= 1
        if indeg[m] == 0: q.append(m)
print("acyclic:", seen == len(N), " sources:", [n for n in N if not any(b == n for _, b, *_ in E)], " sinks:", [n for n in N if not adj[n]])
for s, d, lab, rad, f in E:
    p1, p2 = edge_pt(s, d), edge_pt(d, s)
    if lab is None:
        ax.annotate("", xy=p2, xytext=p1, arrowprops=dict(arrowstyle="-|>", color="#777", lw=1.2, ls="--", shrinkA=1, shrinkB=1))
        continue
    col = PATH[(N[s][2], N[d][2])]
    ax.annotate("", xy=p2, xytext=p1, arrowprops=dict(arrowstyle="-|>", color=col, lw=1.6, shrinkA=1, shrinkB=1,
                                                     connectionstyle=f"arc3,rad={rad}"))
    mx, my = p1[0] + f * (p2[0] - p1[0]), p1[1] + f * (p2[1] - p1[1])
    # offset of a quadratic arc at parameter f: rad * |chord| * 4 f (1-f) / 2 perpendicular
    dx, dy = p2[0] - p1[0], p2[1] - p1[1]; L = math.hypot(dx, dy)
    off = rad * L * 2 * f * (1 - f)
    mx, my = mx - off * dy / L, my + off * dx / L
    ax.text(mx, my, lab, ha="center", va="center", fontsize=7.3, color=col, bbox=dict(fc="white", ec="none", pad=0.5, alpha=0.9))

for x, host, cores in ((1.0, "ES2  (switch .1)", "perception; task cores 2, 3, 4"), (5.2, "ES1  (switch .2)", "planning + localization; task cores 2, 3, 4"), (9.4, "ES3  (switch .8)", "vehicle + control; task cores 2, 3, 4")):
    ax.text(x, 10.35, host, ha="center", fontsize=11, weight="bold"); ax.text(x, 10.05, cores, ha="center", fontsize=8.5, color="#444")
    ax.plot([x - 1.7, x + 1.7], [9.85, 9.85], color="#999", lw=0.8)
ax.text(-0.5, 0.95, "orange = task already in the testbed, green = real Autoware component to add (C measured in the first run).\n"
        "arrows: red = ES1<->ES2 (8 switches), green = ES1<->ES3 (4), blue = ES2<->ES3 (5), grey dashed = same-host edge.\n"
        "The vehicle (simulator) is the plant: a source task publishing the sensor data (odometry, accel., steering, gear report);\n"
        "the gate command to the vehicle is the actuator output, not a data edge.  14 tasks, 16 flows, 8 local edges, H = 100 ms; acyclic.",
        fontsize=8.5, va="top")
ax.set_xlim(-0.7, 11.3); ax.set_ylim(-0.3, 10.7); ax.axis("off")
plt.tight_layout(); plt.savefig("dag_real_acyclic.png", dpi=150); print("saved")
