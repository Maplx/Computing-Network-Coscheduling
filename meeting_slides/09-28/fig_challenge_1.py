"""Challenge, example 1: the frame itself cannot arrive in time.
A on ECU1 (T=10, C=4) -> B on ECU2 (T=20, C=5), stream A->B in queue q3 of the link, gate every 5 ms at offset 3, 1 ms slot.
Compute-only generation prescribes B0 after A1; A1's frame arrives at 19 but B0 must start by 15, so no schedule
realizes it; at runtime B0 starts at 14 and reads A0's frame: DA 19 instead of the claimed 10."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from pathlib import Path

OUT = Path(__file__).resolve().parent
H = 24
RED, GRY = "#c0392b", "#888888"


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


def gates(ax, y, starts, frames):
    ax.plot([-0.3, H + 0.3], [y, y], color="black", lw=1.4)
    for g in starts:
        ax.add_patch(Rectangle((g, y + 0.1), 1, 1.0, fc="#dfe9f5", ec="#5b7fa6", lw=1.0, zorder=2))
    for g, (label, col) in frames.items():
        ax.add_patch(Rectangle((g, y + 0.18), 1, 0.85, fc="white", ec=col, lw=1.4, zorder=3))
        ax.text(g + 0.5, y + 0.6, label, ha="center", va="center", fontsize=8.2, color=col, zorder=4)


def arrow(ax, x0, y0, x1, y1, col="black", ls="-", lw=1.4):
    ax.annotate("", xy=(x1, y1), xytext=(x0, y0), arrowprops=dict(arrowstyle="->", lw=lw, color=col, ls=ls))


fig, ax = plt.subplots(figsize=(11.5, 5.4))
yA, yG, yB = 6.4, 3.6, 0.6
row(ax, yA, 10, "A", {0: (0, "solid"), 1: (10, "solid")}, 4, 3)
ax.text(-0.5, yA + 0.6, "A  (ECU1)\nT=10, C=4", ha="right", va="center", fontsize=8.5)
gates(ax, yG, [3, 8, 13, 18, 23], {8: ("A0", GRY), 18: ("A1", "black")})
ax.text(-0.5, yG + 0.6, "switch egress port → ECU2\nqueue q3 (stream A→B)\ngate opens every 5 ms", ha="right", va="center", fontsize=8.3)
arrow(ax, 4, yA + 0.18, 8.5, yG + 1.1, col=GRY)
arrow(ax, 14, yA + 0.18, 18.5, yG + 1.1)
ax.text(8.7, yG + 1.35, "A0 ready 4, at the switch 5 → gate 8 → arrives 9", fontsize=8.3, color=GRY)
ax.text(18.7, yG + 1.35, "A1 ready 14, at the switch 15 → gate 18 → arrives 19", fontsize=8.3)
row(ax, yB, 20, "B", {0: (14, "solid")}, 5, 2)
ax.add_patch(Rectangle((19, yB + 0.18), 5, 0.85, fc="none", ec=RED, lw=1.3, ls="--", zorder=3))
ax.text(21.5, yB + 0.6, "B0", ha="center", va="center", fontsize=9.5, color=RED)
arrow(ax, 9, yG + 0.1, 14, yB + 1.1, col=GRY)
arrow(ax, 19, yG + 0.1, 19, yB + 1.1, col=RED, ls="--")
ax.text(-0.5, yB + 0.6, "B  (ECU2)\nT=20, C=5", ha="right", va="center", fontsize=8.5)
ax.text(14.2, yB - 0.55, "B0 starts at 14 as designed: A1's frame is not there,\nthe buffer holds A0's frame  →  B0 actually uses A0",
        fontsize=8.5, va="top")
ax.text(19.2, yB + 1.25, "wait for A1: start 19, finish 24 > deadline 20", fontsize=8.3, color=RED)
ax.set_xlim(-4.6, H + 0.6)
ax.set_ylim(-2.7, 9.0)
ax.axis("off")
ax.set_title("Example 1 — the frame itself cannot arrive in time.   Compute-only generation prescribes  B0 after A1",
             fontsize=10.5, loc="left")
ax.text(H / 2 - 2, -1.6, "No schedule realizes \"B0 after A1\": A1's frame arrives at 19, B0 must start by 15.\n"
                        "At runtime B0 reads A0's frame: DA = f(B0) − s(A0) = 19 − 0 = 19 instead of the claimed 20 − 10 = 10.",
        ha="center", va="top", fontsize=9.2)
fig.tight_layout()
fig.savefig(OUT / "challenge_1.png", dpi=180, bbox_inches="tight")
print("written")
