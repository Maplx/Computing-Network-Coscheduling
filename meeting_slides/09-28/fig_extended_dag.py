"""Platform topology, application DAG with placement, and the extended DAG with one network task per hop."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
from pathlib import Path

OUT = Path(__file__).resolve().parent
BLUE, GRN, ORG = "#dfe9f5", "#e3f2e3", "#fff3d6"


def box(ax, x, y, w, h, text, fc="white", fs=9.5, ec="black", lw=1.3):
    ax.add_patch(FancyBboxPatch((x - w / 2, y - h / 2), w, h, boxstyle="round,pad=0.02,rounding_size=0.15",
                                fc=fc, ec=ec, lw=lw, zorder=2))
    ax.text(x, y, text, ha="center", va="center", fontsize=fs, zorder=3, linespacing=1.3)


def arrow(ax, x0, y0, x1, y1, text=None, ty=0.32, col="black", lw=1.5, ls="-", fs=8.5):
    ax.annotate("", xy=(x1, y1), xytext=(x0, y0),
                arrowprops=dict(arrowstyle="->", lw=lw, color=col, ls=ls, shrinkA=0, shrinkB=0), zorder=1)
    if text:
        ax.text((x0 + x1) / 2, (y0 + y1) / 2 + ty, text, ha="center", va="center", fontsize=fs, color=col)


fig, axes = plt.subplots(3, 1, figsize=(11, 8.2), gridspec_kw=dict(height_ratios=[1.0, 0.9, 1.0]))
for ax in axes:
    ax.set_xlim(0, 11)
    ax.axis("off")

# ---------------- (a) platform ---------------------------------------------------------
ax = axes[0]
ax.set_ylim(0, 3.4)
ax.set_title("(a) Platform: two ECUs, one switch, fixed GCL on every link", fontsize=10.5, loc="left")
box(ax, 1.8, 1.5, 2.4, 1.5, "ECU1\n\n", fc=BLUE)
box(ax, 1.8, 1.25, 1.3, 0.55, "CU1", fc="white", fs=9)
box(ax, 5.5, 1.5, 1.6, 1.0, "SW1", fc=BLUE)
box(ax, 9.2, 1.5, 2.4, 1.5, "ECU2\n\n", fc=BLUE)
box(ax, 9.2, 1.25, 1.3, 0.55, "CU2", fc="white", fs=9)
arrow(ax, 3.0, 1.5, 4.7, 1.5, "link ECU1→SW1\nno gate at the end station", ty=1.15)
arrow(ax, 6.3, 1.5, 8.0, 1.5, "link SW1→ECU2\nSW1 egress port: queue q3, gate every 5 ms", ty=1.15)

# ---------------- (b) application DAG --------------------------------------------------
ax = axes[1]
ax.set_ylim(0, 3.0)
ax.set_title("(b) Application DAG with placement", fontsize=10.5, loc="left")
box(ax, 2.0, 1.4, 2.0, 1.1, "A\nT = 10\non CU1", fc=GRN)
box(ax, 5.5, 1.4, 2.0, 1.1, "B\nT = 20\non CU2", fc=GRN)
box(ax, 9.0, 1.4, 2.0, 1.1, "C\nT = 20\non CU2", fc=GRN)
arrow(ax, 3.0, 1.4, 4.5, 1.4, "remote edge\n(2 hops, q3 at SW1)", ty=0.95)
arrow(ax, 6.5, 1.4, 8.0, 1.4, "local edge", ty=0.85)

# ---------------- (c) extended DAG -----------------------------------------------------
ax = axes[2]
ax.set_ylim(0, 3.6)
ax.set_title("(c) Extended DAG: one network task per hop, same period as the producer", fontsize=10.5, loc="left")
xs = [0.9, 3.0, 5.5, 8.0, 10.1]
box(ax, xs[0], 1.7, 1.5, 1.1, "A\nT = 10\non CU1", fc=GRN)
box(ax, xs[1], 1.7, 2.1, 1.1, "N₁\nT = 10\nECU1→SW1, no gate", fc=ORG, fs=8.5)
box(ax, xs[2], 1.7, 2.1, 1.1, "N₂\nT = 10\nSW1→ECU2, q3 gated", fc=ORG, fs=8.5)
box(ax, xs[3], 1.7, 1.5, 1.1, "B\nT = 20\non CU2", fc=GRN)
box(ax, xs[4], 1.7, 1.5, 1.1, "C\nT = 20\non CU2", fc=GRN)
arrow(ax, 1.65, 1.7, 1.95, 1.7, "fixed\n$A_k \\to N_{1,k}$", ty=1.1, fs=8.3)
arrow(ax, 4.05, 1.7, 4.45, 1.7, "fixed\n$N_{1,k} \\to N_{2,k}$", ty=1.1, fs=8.3)
arrow(ax, 6.55, 1.7, 7.25, 1.7, "JLD choice\n$B_l$ after $N_{2,k}$", ty=1.1, col="#c0392b", fs=8.3)
arrow(ax, 8.75, 1.7, 9.35, 1.7, "JLD choice\n$C_l$ after $B_k$", ty=1.1, col="#c0392b", fs=8.3)
ax.text(5.5, 0.35, "A network job $N_{i,k}$ carries $A_k$'s frame over hop i; on a switch egress port it can run only in the open gates of its queue.   "
                   "The consumer depends on the last hop, not on the producer.", ha="center", va="center", fontsize=9)
fig.tight_layout()
fig.savefig(OUT / "extended_dag.png", dpi=180, bbox_inches="tight")
print("written")
