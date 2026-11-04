"""Challenge, example 1 WITHOUT any GCL: plain transmission time is enough to break the compute-only JLD.
A on ECU1 (T=10, C=4) -> B on ECU2 (T=20, C=5); two hops ECU1 -> SW1 -> ECU2, 1 ms per hop, store-and-forward,
links otherwise idle, no gates.  Compute-only generation prescribes B0 after A1 (A1 done by 14 <= B0's latest start 15),
but A1's frame arrives at 16 at the earliest; at runtime B0 starts at 15 and reads A0's frame: DA 20 instead of 10."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from pathlib import Path

OUT = Path(__file__).resolve().parent
H = 24
RED, GRY, BLK = "#c0392b", "#888888", "black"


def row(ax, y, T, name, boxes, C, n_rel):
    ax.plot([-0.3, H + 0.3], [y, y], color="black", lw=1.4)
    for k in range(n_rel):
        ax.annotate("", xy=(k * T, y + 1.3), xytext=(k * T, y), arrowprops=dict(arrowstyle="->", lw=1.1))
    for k, (x0, style) in boxes.items():
        dashed = style == "dashed"
        ax.add_patch(Rectangle((x0, y + 0.18), C, 0.85, fc="white", ec=RED if dashed else "black", lw=1.3,
                               ls="--" if dashed else "-", zorder=3))
        ax.text(x0 + C / 2, y + 0.6, f"{name}{k}", ha="center", va="center", fontsize=9.5, zorder=4,
                color=RED if dashed else "black")


def link(ax, y, frames):
    ax.plot([-0.3, H + 0.3], [y, y], color="black", lw=1.4)
    for (t0, label, col) in frames:
        ax.add_patch(Rectangle((t0, y + 0.18), 1, 0.85, fc="white", ec=col, lw=1.4, zorder=3))
        ax.text(t0 + 0.5, y + 0.6, label, ha="center", va="center", fontsize=8.2, color=col, zorder=4)


def arrow(ax, x0, y0, x1, y1, col="black", ls="-", lw=1.4):
    ax.annotate("", xy=(x1, y1), xytext=(x0, y0), arrowprops=dict(arrowstyle="->", lw=lw, color=col, ls=ls))


fig, ax = plt.subplots(figsize=(11.5, 6.2))
yA, yL1, yL2, yB = 8.4, 6.0, 3.6, 0.4
row(ax, yA, 10, "A", {0: (0, "solid"), 1: (10, "solid")}, 4, 3)
ax.text(-0.5, yA + 0.6, "A  (ECU1)\nT=10, C=4", ha="right", va="center", fontsize=8.5)

link(ax, yL1, [(4, "A0", GRY), (14, "A1", BLK)])
ax.text(-0.5, yL1 + 0.6, "link ECU1 → SW1\n1 ms per frame", ha="right", va="center", fontsize=8.3)
link(ax, yL2, [(5, "A0", GRY), (15, "A1", BLK)])
ax.text(-0.5, yL2 + 0.6, "link SW1 → ECU2\n1 ms per frame", ha="right", va="center", fontsize=8.3)

# frame paths
arrow(ax, 4, yA + 0.18, 4.3, yL1 + 1.1, col=GRY)
arrow(ax, 5, yL1 + 0.18, 5.3, yL2 + 1.1, col=GRY)
arrow(ax, 14, yA + 0.18, 14.3, yL1 + 1.1)
arrow(ax, 15, yL1 + 0.18, 15.3, yL2 + 1.1)
ax.text(5.4, yL1 + 1.35, "A0 ready 4 → hop 1 [4,5] → hop 2 [5,6] → arrives 6", fontsize=8.3, color=GRY)
ax.text(15.4, yL1 + 1.35, "A1 ready 14 → hop 1 [14,15] → hop 2 [15,16] → arrives 16", fontsize=8.3)

row(ax, yB, 20, "B", {0: (15, "solid")}, 5, 2)
ax.add_patch(Rectangle((16, yB + 1.45), 5, 0.85, fc="none", ec=RED, lw=1.3, ls="--", zorder=3))
ax.text(18.5, yB + 1.87, "B0 if it waited for A1", ha="center", va="center", fontsize=8.8, color=RED)
arrow(ax, 6, yL2 + 0.1, 15, yB + 1.1, col=GRY)
arrow(ax, 16, yL2 + 0.1, 16, yB + 2.4, col=RED, ls="--")
ax.text(-0.5, yB + 0.6, "B  (ECU2)\nT=20, C=5", ha="right", va="center", fontsize=8.5)
ax.text(15.2, yB - 0.55, "B0 starts at 15, its latest start, as designed: A1's frame is not there,\n"
                         "the buffer holds A0's frame  →  B0 actually uses A0",
        fontsize=8.5, va="top")
ax.text(21.3, yB + 1.87, "start 16,\nfinish 21 > 20", ha="left", va="center", fontsize=8.3, color=RED)
ax.set_xlim(-4.6, H + 0.6)
ax.set_ylim(-2.9, 11.0)
ax.axis("off")
ax.set_title("Example 1 — the frame cannot arrive in time (no GCL, idle links, just transmission).   "
             "Compute-only generation prescribes  B0 after A1",
             fontsize=10.5, loc="left")
ax.text(H / 2 - 2, -1.7, "Compute-only check passes: A1 done by 14 ≤ B0's latest start 15.   "
                        "But A1's frame needs two 1 ms hops and arrives at 16 at the earliest: no schedule realizes \"B0 after A1\".\n"
                        "At runtime B0 reads A0's frame: DA = f(B0) − s(A0) = 20 − 0 = 20 instead of the claimed 20 − 10 = 10.",
        ha="center", va="top", fontsize=9.2)
fig.tight_layout()
fig.savefig(OUT / "challenge_1_nogcl.png", dpi=180, bbox_inches="tight")
print("written", OUT / "challenge_1_nogcl.png")
