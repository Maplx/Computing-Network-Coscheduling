"""Page 8 figure: the method top-down.  Two separate procedures, generate and check, and the loop between them."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

OUT = Path(__file__).resolve().parent
GREEN, RED, BLUE, GREY = "#2e7d32", "#c62828", "#1565c0", "#616161"


def box(ax, x, y, w, h, text, fc="white", ec="black", lw=1.4, fs=10, bold=False):
    ax.add_patch(FancyBboxPatch((x - w / 2, y - h / 2), w, h, boxstyle="round,pad=0.02,rounding_size=0.15",
                                fc=fc, ec=ec, lw=lw, zorder=2))
    ax.text(x, y, text, ha="center", va="center", fontsize=fs, zorder=3, fontweight="bold" if bold else "normal")


def arrow(ax, x0, y0, x1, y1, text=None, color="black", tx=None, ty=None, fs=9):
    ax.annotate("", xy=(x1, y1), xytext=(x0, y0), arrowprops=dict(arrowstyle="->", lw=1.6, color=color), zorder=1)
    if text:
        ax.text(tx if tx is not None else (x0 + x1) / 2, ty if ty is not None else (y0 + y1) / 2, text,
                fontsize=fs, ha="center", va="center", color=color, bbox=dict(fc="white", ec="none", pad=1.5), zorder=4)


fig, ax = plt.subplots(figsize=(13.5, 8.4))

# ---- input and preparation
box(ax, 5.0, 9.3, 9.6, 0.8, "Input: tasks and edges, mapping to ECUs, routes, frame lengths and queues, chains with bounds L", fs=10)
box(ax, 5.0, 8.0, 9.6, 1.1, "Preparation, no JLD yet:  timing table of all jobs and frames  →  Follows (which producer jobs each\n"
    "consumer job can wait for)  →  threshold of every sink job (the source job it needs at least, page 5)", fs=9.5)
arrow(ax, 5.0, 8.9, 5.0, 8.55)

# ---- generate
box(ax, 2.6, 6.0, 4.8, 2.2,
    "GENERATE  (one JLD at a time)\n\n"
    "take the requirement of a sink job and hand it\ndown toward the source: at every task choose\n"
    "the OLDEST producer job that can still meet it\n→ one new JLD",
    fc="#e8f5e9", ec=GREEN, lw=2.0, fs=9.8)
arrow(ax, 3.4, 7.45, 2.6, 7.1)

# ---- check
box(ax, 7.6, 6.0, 4.6, 2.2,
    "CHECK  (the JLDs added so far)\n\n"
    "write the new JLD into the timing table,\npush the times, apply Rule 1 and Rule 2\nuntil nothing changes\n"
    "→ \"certainly not schedulable\"  or  \"not rejected\"",
    fc="#e3f2fd", ec=BLUE, lw=2.0, fs=9.8)
arrow(ax, 5.0, 6.35, 5.3, 6.35, "new JLD", tx=5.15, ty=6.62)
arrow(ax, 5.3, 5.65, 5.0, 5.65, "not rejected:\nnext requirement", color=GREEN, tx=5.15, ty=5.2, fs=8.5)

# ---- rejected branch
box(ax, 7.6, 3.55, 4.6, 1.3,
    "REJECTED: this choice is dead, and so is every fresher\nchoice for the same job (it would be stronger).\n→ back to the previous job, take its next choice.",
    fc="#ffebee", ec=RED, lw=1.8, fs=9.3)
arrow(ax, 7.6, 4.9, 7.6, 4.2, "certainly not", color=RED, tx=8.4, ty=4.55)
arrow(ax, 5.3, 3.55, 3.0, 4.9, "another choice", color=RED, tx=4.6, ty=4.55)

# ---- complete set -> scheduler
box(ax, 2.6, 3.55, 4.8, 1.0, "all requirements served:\na complete minimal DA-guaranteed set", fc="white", fs=9.8)
arrow(ax, 2.6, 4.9, 2.6, 4.05)
box(ax, 2.6, 1.6, 4.8, 1.3, "EXACT SCHEDULER on that set\n(jobs, frames, FIFO)\n→ a schedule, or none", fs=9.8)
arrow(ax, 2.6, 3.05, 2.6, 2.25)
box(ax, 7.6, 1.6, 4.6, 1.3, "OUTPUT\nthe JLDs, the start of every job,\nthe start of every frame on every link → GCL", fc="#fff8e1", ec="#f9a825", lw=1.8, fs=9.8)
arrow(ax, 5.0, 1.6, 5.3, 1.6, "schedule found", tx=5.15, ty=1.95)
# no schedule: back to GENERATE for the next minimal set, drawn as a loop along the left edge
ax.plot([0.2, -0.15], [1.6, 1.6], color=GREY, lw=1.6, zorder=1)
ax.plot([-0.15, -0.15], [1.6, 6.0], color=GREY, lw=1.6, zorder=1)
ax.annotate("", xy=(0.2, 6.0), xytext=(-0.15, 6.0), arrowprops=dict(arrowstyle="->", lw=1.6, color=GREY), zorder=1)
ax.text(-0.3, 3.8, "no schedule: next minimal set", rotation=90, ha="center", va="center", fontsize=8.5, color=GREY)

ax.text(0.1, 10.1, "Two separate procedures.  GENERATE decides which JLD to add next; CHECK decides whether the JLDs added so far can still be scheduled.\n"
        "They alternate: every new JLD is checked at once.  Only complete sets that were never rejected reach the exact scheduler.",
        fontsize=10, ha="left", va="center")
ax.set_xlim(-0.55, 10.3)
ax.set_ylim(0.6, 10.6)
ax.axis("off")
fig.savefig(OUT / "method_flow.png", dpi=170, bbox_inches="tight")
print("written", OUT / "method_flow.png")
