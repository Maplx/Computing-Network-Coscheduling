import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

fig, ax = plt.subplots(figsize=(13, 9))
# name: (x, y, host, T, C, core, real)
N = {
 "dag":   (5.2, 9.3, "ES1", 100, 1, "-", True),
 "track": (1.0, 8.6, "ES2", 100, 2, 2, True),  "pred": (1.0, 7.5, "ES2", 100, 1, 3, True),
 "cruise":(5.2, 7.5, "ES1", 100, 2, 2, True),  "vs":   (5.2, 6.5, "ES1", 100, 5, 3, True), "pv": (5.2, 5.5, "ES1", 100, 2, 4, True),
 "ctrl":  (9.4, 7.5, "ES3", 50, 3, 2, True),   "gate": (9.4, 6.5, "ES3", 100, 1, 3, True), "sim": (9.4, 5.5, "ES3", 25, 1, 4, True),
 "cam":   (0.4, 5.3, "ES2", 50, 3, 2, False),  "det":  (1.7, 5.3, "ES2", 50, 4, 3, False),
 "radar": (1.0, 4.1, "ES2", 25, 1, 4, False),  "hmi":  (1.0, 3.0, "ES2", 100, 1, 4, False), "mon": (1.0, 0.9, "ES2", 100, 2, 4, False),
 "fuse":  (5.2, 3.9, "ES1", 100, 4, 2, False), "plan2":(5.2, 2.6, "ES1", 100, 5, 3, False), "fb": (5.2, 0.9, "ES1", 50, 1, 4, False),
 "lidar": (8.7, 4.1, "ES3", 50, 3, 2, False),  "seg":  (10.1, 4.1, "ES3", 50, 3, 3, False),
 "loc":   (9.4, 3.0, "ES3", 25, 1, 3, False),  "act":  (9.4, 1.8, "ES3", 50, 2, 4, False),
}
W, H = 1.15, 0.62
for n, (x, y, host, T, C, core, real) in N.items():
    ax.add_patch(FancyBboxPatch((x - W / 2, y - H / 2), W, H, boxstyle="round,pad=0.02,rounding_size=0.08",
                                fc="#fbe3c9" if real else "#dfe8f5", ec="#a0522d" if real else "#2b4c7e", lw=1.4))
    ax.text(x, y + 0.1, n, ha="center", va="center", fontsize=10, weight="bold")
    ax.text(x, y - 0.16, f"T{T} C{C} c{core}", ha="center", va="center", fontsize=7.5, color="#333")

PATH = {("ES1", "ES2"): ("#b02020", "8 sw"), ("ES2", "ES1"): ("#b02020", "8 sw"),
        ("ES1", "ES3"): ("#1f7a3a", "4 sw"), ("ES3", "ES1"): ("#1f7a3a", "4 sw"),
        ("ES3", "ES2"): ("#1d4fa8", "5 sw"), ("ES2", "ES3"): ("#1d4fa8", "5 sw")}
E = [  # (src, dst, bytes or None for local, label offset)
 ("dag", "track", 2000), ("track", "pred", None), ("pred", "cruise", 5800), ("cruise", "vs", None), ("vs", "pv", None),
 ("pv", "ctrl", 8100), ("ctrl", "gate", None), ("gate", "sim", None), ("sim", "ctrl", None), ("sim", "cruise", 2400),
 ("cam", "det", None), ("det", "fuse", 4000), ("radar", "fuse", 1200), ("hmi", "plan2", 400),
 ("lidar", "seg", None), ("seg", "fuse", 3000), ("loc", "plan2", 600), ("loc", "act", None), ("fuse", "plan2", None),
 ("plan2", "act", 6000), ("act", "fb", 300), ("fuse", "mon", 5000), ("act", "mon", 300),
]
def edge_pt(n, other):
    x, y = N[n][0], N[n][1]; ox, oy = N[other][0], N[other][1]
    dx, dy = ox - x, oy - y
    if abs(dx) * H > abs(dy) * W:   # leave through a side
        return (x + (W / 2 if dx > 0 else -W / 2), y + dy * (W / 2) / abs(dx))
    return (x, y + (H / 2 if dy > 0 else -H / 2))
for s, d, b in E:
    p1, p2 = edge_pt(s, d), edge_pt(d, s)
    if b is None:
        ax.annotate("", xy=p2, xytext=p1, arrowprops=dict(arrowstyle="-|>", color="#777", lw=1.2, ls="--", shrinkA=1, shrinkB=1))
    else:
        col, lab = PATH[(N[s][2], N[d][2])]
        rad = 0.15 if (s, d) in (("sim", "cruise"), ("act", "mon"), ("fuse", "mon"), ("radar", "fuse"), ("hmi", "plan2")) else 0.0
        ax.annotate("", xy=p2, xytext=p1, arrowprops=dict(arrowstyle="-|>", color=col, lw=1.7, shrinkA=1, shrinkB=1,
                                                         connectionstyle=f"arc3,rad={rad}"))
        f = {("pv", "ctrl"): 0.22, ("sim", "cruise"): 0.22, ("fuse", "mon"): 0.3, ("hmi", "plan2"): 0.3,
             ("act", "mon"): 0.3, ("plan2", "act"): 0.3, ("loc", "plan2"): 0.3, ("det", "fuse"): 0.3}.get((s, d), 0.5)
        mx, my = p1[0] + f * (p2[0] - p1[0]), p1[1] + f * (p2[1] - p1[1]) + 0.35 * rad * (p2[0] - p1[0]) / 4
        ax.text(mx, my + 0.12, f"{b} B", ha="center", va="bottom", fontsize=7.5, color=col,
                bbox=dict(fc="white", ec="none", pad=0.6, alpha=0.85))

for x, host, cores in ((1.0, "ES2  (192.168.0.12, switch .1)", "task cores 2, 3, 4"), (5.2, "ES1  (192.168.0.10, switch .2)", "task cores 2, 3, 4"), (9.4, "ES3  (192.168.0.11, switch .8)", "task cores 2, 3, 4")):
    ax.text(x, 10.15, host, ha="center", fontsize=11, weight="bold"); ax.text(x, 9.85, cores, ha="center", fontsize=9, color="#444")
    ax.plot([x - 1.6, x + 1.6], [9.7, 9.7], color="#999", lw=0.8)
ax.text(0.0, -0.3, "boxes: orange = real Autoware task, blue = synthetic task (busy-loop C ms, publishes the given payload); "
        "T period ms, C WCET ms, c core.\nflows: red = ES1<->ES2 (8 switches), green = ES1<->ES3 (4), blue = ES3->ES2 (5); "
        "grey dashed = local edge (shared memory on one host).  13 flows, 10 local edges, 21 tasks, H = 100 ms.",
        fontsize=8.5, va="top")
ax.set_xlim(-0.6, 11.2); ax.set_ylim(-0.9, 10.5); ax.axis("off")
plt.tight_layout(); plt.savefig("dag_big.png", dpi=150); print("saved")
