"""Challenge, example 2: the frame would arrive in time, but its producer is late because it waited
for its own upstream frame.  A (ECU1) -> B (ECU2) -> C (ECU3), all T=20, C=1, deadline 20 (latest start 19).
Link 1 gate opens only at 11; link 2 gates open at 0, 12, 24.  Frame 1 ms.
Single-read test (compute-only windows): B0 earliest finish 1 -> gate 12 -> arrives 13 <= 19  OK.
Chain: A0's frame arrives 12, B0 runs [12,13], misses gate 12, next gate 24 -> arrives 25 > 19: C0 misses its deadline."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from pathlib import Path

OUT = Path(__file__).resolve().parent
H = 27
RED, GRN, GRY = "#c0392b", "#2e7d32", "#888888"


def row(ax, y, name, boxes, C=1):
    ax.plot([-0.3, H + 0.3], [y, y], color="black", lw=1.4)
    for k in (0, 20):
        ax.annotate("", xy=(k, y + 1.3), xytext=(k, y), arrowprops=dict(arrowstyle="->", lw=1.1))
    for x0, label, col, ls in boxes:
        ax.add_patch(Rectangle((x0, y + 0.18), C, 0.85, fc="white", ec=col, lw=1.3, ls=ls, zorder=3))
        ax.text(x0 + C / 2, y + 0.6, label, ha="center", va="center", fontsize=9, color=col, zorder=4)


def gates(ax, y, starts, frames):
    ax.plot([-0.3, H + 0.3], [y, y], color="black", lw=1.4)
    for g in starts:
        ax.add_patch(Rectangle((g, y + 0.1), 1, 1.0, fc="#dfe9f5", ec="#5b7fa6", lw=1.0, zorder=2))
    for g, label, col, ls in frames:
        ax.add_patch(Rectangle((g, y + 0.18), 1, 0.85, fc="white", ec=col, lw=1.4, ls=ls, zorder=3))
        ax.text(g + 0.5, y + 0.6, label, ha="center", va="center", fontsize=8.2, color=col, zorder=4)


def arrow(ax, x0, y0, x1, y1, col="black", ls="-", lw=1.4):
    ax.annotate("", xy=(x1, y1), xytext=(x0, y0), arrowprops=dict(arrowstyle="->", lw=lw, color=col, ls=ls))


fig, ax = plt.subplots(figsize=(12, 7.2))
yA, yG1, yB, yG2, yC = 11.2, 8.6, 6.0, 3.4, 0.8
# A
row(ax, yA, "A", [(0, "A0", "black", "-")])
ax.text(-0.5, yA + 0.6, "A  (ECU1)\nT=20, C=1", ha="right", va="center", fontsize=8.5)
# link 1
gates(ax, yG1, [11], [(11, "A0", "black", "-")])
ax.text(-0.5, yG1 + 0.6, "SW1 → ECU2, q3\ngate opens at 11", ha="right", va="center", fontsize=8.5)
arrow(ax, 1, yA + 0.18, 11.5, yG1 + 1.1)
ax.text(12.3, yG1 + 1.45, "A0 ready 1, at SW1 2 → waits for gate 11 → arrives 12", fontsize=8.3)
# B: ghost (single-read assumption) and actual
row(ax, yB, "B", [(0, "B0", GRY, "--"), (12, "B0", "black", "-")])
ax.text(-0.5, yB + 0.6, "B  (ECU2)\nT=20, C=1", ha="right", va="center", fontsize=8.5)
arrow(ax, 12, yG1 + 0.1, 12, yB + 1.1)
ax.text(0.2, yB + 1.45, "single-read view: B0 could finish at 1", fontsize=8.3, color=GRY)
ax.text(12.3, yB + 1.45, "reality: B0 starts at 12 (its input just arrived), finishes 13", fontsize=8.3)
# link 2
gates(ax, yG2, [0, 12, 24], [(12, "B0", GRY, "--"), (24, "B0", RED, "-")])
ax.text(-0.5, yG2 + 0.6, "SW2 → ECU3, q3\ngate opens at 0, 12, 24", ha="right", va="center", fontsize=8.5)
arrow(ax, 1, yB + 0.18, 12.5, yG2 + 1.1, col=GRY, ls="--")
arrow(ax, 13, yB + 0.18, 24.5, yG2 + 1.1, col=RED)
ax.text(14.0, yG2 - 0.55, "reality: at SW2 14, gate 12 closed → gate 24 → arrives 25", fontsize=8.3, color=RED, va="top")
ax.text(2.0, yG2 - 0.55, "single-read view: at SW2 2 → gate 12 → arrives 13 ≤ 19  ✓", fontsize=8.3, color=GRY, va="top")
# C
row(ax, yC, "C", [(13, "C0", GRY, "--"), (25, "C0", RED, "--")])
ax.text(-0.5, yC + 0.6, "C  (ECU3)\nT=20, C=1", ha="right", va="center", fontsize=8.5)
arrow(ax, 13, yG2 + 0.1, 13, yC + 1.1, col=GRY, ls="--")
arrow(ax, 25, yG2 + 0.1, 25, yC + 1.1, col=RED)
ax.text(19.6, yC - 0.55, "C0 cannot start before 25 > deadline 20  ✗", fontsize=8.8, color=RED, va="top")
ax.plot([20, 20], [yC - 0.2, yC + 1.35], color=RED, lw=0.9, ls=":")
ax.text(20.2, yC - 0.3, "d(C0) = 20", fontsize=7.8, color=RED, va="top")
ax.set_xlim(-4.6, H + 0.6)
ax.set_ylim(-2.6, 13.6)
ax.axis("off")
ax.set_title("Example 2 — the producer is late because it waited for its own upstream frame.   JLD$_G$:  B0 after A0's frame,  C0 after B0's frame",
             fontsize=10.5, loc="left")
ax.text(H / 2 - 2.3, -1.5, "Per-dependency test (what a compute-only window can see): A0 → B0 arrives 12 ≤ 19 ✓,  B0 → C0 arrives 13 ≤ 19 ✓.\n"
                          "Chained: B0 waits for A0's frame, finishes 13, misses gate 12, its frame arrives 25: C0 misses its deadline.  "
                          "Only the earliest timetable of the whole chain reveals it.",
        ha="center", va="top", fontsize=9.2)
fig.tight_layout()
fig.savefig(OUT / "challenge_2.png", dpi=180, bbox_inches="tight")
print("written")
