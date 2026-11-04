"""Slide figure: "B0 after A0" versus "B0 uses exactly A0's data".

A has period 10 and runs 2 ms (A0 in [0, 2], A1 in [10, 12], one fixed placement for the picture).
B has period 20 and runs 3 ms, so B0 may start anywhere from 0 to 17.
The figure shows the start times of B0 that each statement allows.

  python fig_jld_after_vs_exact.py   ->  jld_after_vs_exact.png
"""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

OUT = Path(__file__).resolve().parent / "jld_after_vs_exact.png"
BLUE, ORANGE, GREY, RED = "#3b6fb6", "#e08a1e", "#9a9a9a", "#c62828"
A0_END, A1_END, B_LAST = 2, 12, 17          # A0 finishes, A1 finishes, latest start of B0

fig, ax = plt.subplots(figsize=(10.4, 4.5))


def row(y, label, sub=None):
    ax.text(-0.5, y + (0.13 if sub else 0), label, ha="right", va="center", fontsize=11, fontweight="bold")
    if sub:
        ax.text(-0.5, y - 0.27, sub, ha="right", va="center", fontsize=8.6, color="#444444")
    ax.plot([0, 20], [y - 0.42, y - 0.42], color="#cccccc", lw=0.8, zorder=1)


def span(y, a, b, color, text, hatch=None):
    ax.add_patch(Rectangle((a, y - 0.3), b - a, 0.6, fc=color, ec="black", lw=0.8, alpha=0.85, hatch=hatch, zorder=3))
    ax.text((a + b) / 2, y, text, ha="center", va="center", fontsize=9.6, color="white", fontweight="bold", zorder=4)


# the producer
row(4, "A  (period 10)")
span(4, 0, 2, GREY, "A0")
span(4, 10, 12, GREY, "A1")

# allowed start times of B0
row(2.8, '"B0 after A0"', "one constraint")
span(2.8, A0_END, A1_END, BLUE, "B0 reads A0")
span(2.8, A1_END, B_LAST, ORANGE, "B0 reads A1")

row(1.6, '"B0 uses exactly A0"', "two constraints")
span(1.6, A0_END, A1_END, BLUE, "B0 reads A0")
ax.add_patch(Rectangle((A1_END, 1.3), B_LAST - A1_END, 0.6, fc="none", ec=RED, lw=1.2, ls="--", hatch="xx", zorder=2))
ax.text((A1_END + B_LAST) / 2, 1.6, "forbidden", ha="center", va="center", fontsize=9.4, color=RED, fontweight="bold",
        bbox=dict(fc="white", ec="none", pad=1.5), zorder=4)

row(0.4, '"B0 after A1"', "one constraint")
span(0.4, A1_END, B_LAST, ORANGE, "B0 reads A1")

for x in (A0_END, A1_END):
    ax.plot([x, x], [-0.1, 4.4], color="#555555", lw=0.9, ls=":", zorder=0)
ax.text(A0_END, 4.55, "A0's data is there", ha="center", va="bottom", fontsize=8.6, color="#333333")
ax.text(A1_END, 4.55, "A1's data is there", ha="center", va="bottom", fontsize=8.6, color="#333333")
ax.plot([B_LAST, B_LAST], [-0.1, 3.2], color="#555555", lw=0.9, ls=":", zorder=0)
ax.text(B_LAST + 0.15, 3.25, "latest start of B0", ha="left", va="bottom", fontsize=8.6, color="#333333")

for t in range(0, 21, 2):
    ax.text(t, -0.35, str(t), ha="center", va="top", fontsize=8.4, color="#555555")
    ax.plot([t, t], [-0.2, -0.1], color="#888888", lw=0.8)
ax.text(10, -1.0, "start time of B0", ha="center", va="top", fontsize=9.4)

ax.text(20.6, 2.2, 'the part "exactly A0" forbids\nis where B0 reads fresher data:\nsmaller data age', ha="left", va="center",
        fontsize=9.2, color=RED)
ax.set_xlim(-6.2, 27.5)
ax.set_ylim(-1.5, 5.1)
ax.axis("off")
fig.savefig(OUT, dpi=170, bbox_inches="tight")
print("written", OUT)
