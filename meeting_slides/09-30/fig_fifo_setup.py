"""Setup of the FIFO counterexample: platform, application DAG with placement, extended DAG.

Two chains A -> B and C -> D.  A and C on CU1 (ECU1), B and D on CU2 (ECU2).  Both remote edges use the
same PCP, i.e. the same queue on the SW1 egress port towards ECU2.  GCL is synthesized (not given).
"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
from pathlib import Path

OUT = Path(__file__).resolve().parent
BLUE, GRN, ORG = "#dfe9f5", "#e3f2e3", "#fff3d6"
FBLUE, GORANGE, RED = "#5b7fa6", "#e67e22", "#c0392b"


def box(ax, x, y, w, h, text, fc="white", fs=9.5, ec="black", lw=1.3):
    ax.add_patch(FancyBboxPatch((x - w / 2, y - h / 2), w, h, boxstyle="round,pad=0.02,rounding_size=0.15",
                                fc=fc, ec=ec, lw=lw, zorder=2))
    ax.text(x, y, text, ha="center", va="center", fontsize=fs, zorder=3, linespacing=1.3)


def arrow(ax, x0, y0, x1, y1, text=None, ty=0.32, col="black", lw=1.5, ls="-", fs=8.5, tx=0.0):
    ax.annotate("", xy=(x1, y1), xytext=(x0, y0),
                arrowprops=dict(arrowstyle="->", lw=lw, color=col, ls=ls, shrinkA=0, shrinkB=0), zorder=1)
    if text:
        ax.text((x0 + x1) / 2 + tx, (y0 + y1) / 2 + ty, text, ha="center", va="center", fontsize=fs, color=col)


fig, axes = plt.subplots(3, 1, figsize=(11.5, 10.0), gridspec_kw=dict(height_ratios=[1.0, 1.15, 1.3]))
for ax in axes:
    ax.set_xlim(0, 11)
    ax.axis("off")

# ---------------- (a) platform ---------------------------------------------------------
ax = axes[0]
ax.set_ylim(0, 3.6)
ax.set_title("(a) Platform: two ECUs, one switch.  GCL is ours to synthesize; the queues are FIFO", fontsize=10.5, loc="left")
box(ax, 1.8, 1.5, 2.4, 1.5, "ECU1\n\n", fc=BLUE)
box(ax, 1.8, 1.25, 1.3, 0.55, "CU1", fc="white", fs=9)
box(ax, 5.5, 1.5, 1.6, 1.0, "SW1", fc=BLUE)
box(ax, 9.2, 1.5, 2.4, 1.5, "ECU2\n\n", fc=BLUE)
box(ax, 9.2, 1.25, 1.3, 0.55, "CU2", fc="white", fs=9)
arrow(ax, 3.0, 1.5, 4.7, 1.5, "link ECU1→SW1\n1 ms per 1 ms of frame", ty=1.15)
arrow(ax, 6.3, 1.5, 8.0, 1.5, "link SW1→ECU2\nSW1 egress port: ONE TT queue (FIFO),\ngate opens whenever the GCL says", ty=1.3)
ax.text(5.5, 0.3, "Nothing else uses the links.", ha="center", va="center", fontsize=9, color="#333333")

# ---------------- (b) application DAG --------------------------------------------------
ax = axes[1]
ax.set_ylim(0, 4.2)
ax.set_title("(b) Application DAG with placement: two independent chains, both remote, same PCP", fontsize=10.5, loc="left")
box(ax, 2.2, 3.0, 2.2, 1.0, "A   T = 10,  C = 1\non CU1", fc=GRN)
box(ax, 8.8, 3.0, 2.2, 1.0, "B   T = 10,  C = 1\non CU2", fc=GRN)
arrow(ax, 3.3, 3.0, 7.7, 3.0, "frame f = 3 ms on the wire", ty=0.3, col=FBLUE)
box(ax, 2.2, 1.1, 2.2, 1.0, "C   T = 10,  C = 3\non CU1", fc=GRN)
box(ax, 8.8, 1.1, 2.2, 1.0, "D   T = 10,  C = 3\non CU2", fc=GRN)
arrow(ax, 3.3, 1.1, 7.7, 1.1, "frame g = 1 ms on the wire", ty=0.3, col=GORANGE)
ax.text(5.5, 2.05, "both edges: ECU1 → SW1 → ECU2, same PCP ⇒ same queue at SW1", ha="center", va="center",
        fontsize=9, color=RED, bbox=dict(boxstyle="round,pad=0.25", fc="white", ec=RED, lw=1.0))
ax.text(5.5, 0.15, "All deadlines = period = 10.  Both tasks of a CU are released at 0.  Latency bound L = 12 on both chains.",
        ha="center", va="center", fontsize=9, color="#333333")

# ---------------- (c) extended DAG -----------------------------------------------------
ax = axes[2]
ax.set_ylim(0, 4.8)
ax.set_title("(c) Extended DAG and the JLD$_G$ under study", fontsize=10.5, loc="left")
xs = [0.9, 3.0, 5.4, 9.3]
for (y, src, dst, col, fr, cp, cc) in [(3.4, "A", "B", FBLUE, "f", 1, 1), (1.4, "C", "D", GORANGE, "g", 3, 3)]:
    box(ax, xs[0], y, 1.5, 1.0, f"{src}\nC = {cp}, CU1", fc=GRN)
    box(ax, xs[1], y, 2.1, 1.0, f"$N^{src}_1$\nECU1→SW1", fc=ORG, fs=9)
    box(ax, xs[2], y, 2.3, 1.0, f"$N^{src}_2$\nSW1→ECU2, queue q", fc=ORG, fs=9)
    box(ax, xs[3], y, 1.5, 1.0, f"{dst}\nC = {cc}, CU2", fc=GRN)
    arrow(ax, 1.65, y, 1.95, y, None)
    arrow(ax, 4.05, y, 4.25, y, None)
    arrow(ax, 6.55, y, 8.55, y, f"JLD choice: ${dst}_0$ after $N^{src}_{{2,0}}$", ty=0.4, col=RED, fs=8.5)
ax.text(2.0, 4.35, "fixed: $A_k \\to N^A_{1,k} \\to N^A_{2,k}$ (frame f follows $A_k$)", ha="center", va="center", fontsize=8.3)
ax.text(2.0, 2.4, "fixed: $C_k \\to N^C_{1,k} \\to N^C_{2,k}$ (frame g follows $C_k$)", ha="center", va="center", fontsize=8.3)
ax.plot([5.4, 5.4], [1.95, 2.85], color=RED, lw=1.2, ls=":")
ax.text(5.55, 2.4, "same port, same FIFO queue", ha="left", va="center", fontsize=8.3, color=RED)
ax.text(5.5, 0.35, "Latency-safe: worst-case DA = d(sink) − r(source) = 10 < L.   It makes f due at ECU2 by d(B) − C(B) = 9 and g by d(D) − C(D) = 7.\n"
                   "Question: is there a compute table + link schedule + GCL that realizes it?", ha="center", va="center", fontsize=9)
fig.tight_layout()
fig.savefig(OUT / "fifo_setup.png", dpi=180, bbox_inches="tight")
print("written", OUT / "fifo_setup.png")
