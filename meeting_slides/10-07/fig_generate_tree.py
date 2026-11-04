"""Page 9 figure: how GENERATE builds the minimal sets of the chain A (5) -> B (10) -> C (20), L = 18, one JLD at a
time, with the check after every JLD.  Same example as page 7."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

OUT = Path(__file__).resolve().parent
GREEN, RED, BLUE, GREY = "#2e7d32", "#c62828", "#1565c0", "#757575"


def box(ax, x, y, w, h, text, fc="white", ec="black", lw=1.3, fs=9.3):
    ax.add_patch(FancyBboxPatch((x - w / 2, y - h / 2), w, h, boxstyle="round,pad=0.02,rounding_size=0.12",
                                fc=fc, ec=ec, lw=lw, zorder=2))
    ax.text(x, y, text, ha="center", va="center", fontsize=fs, zorder=3)


def arrow(ax, x0, y0, x1, y1, text=None, color="black", ls="-"):
    ax.annotate("", xy=(x1, y1), xytext=(x0, y0), arrowprops=dict(arrowstyle="->", lw=1.5, color=color, ls=ls), zorder=1)
    if text:
        ax.text((x0 + x1) / 2, (y0 + y1) / 2, text, fontsize=8.5, ha="center", va="center", color=color,
                bbox=dict(fc="white", ec="none", pad=1.2), zorder=4)


fig, ax = plt.subplots(figsize=(13.5, 8.6))

# root
box(ax, 5.0, 9.3, 7.0, 0.9, "Requirement of the sink job (page 5):  C0 needs a source job A1 or later", fc="#fff8e1", ec="#f9a825", lw=1.8)
box(ax, 5.0, 8.0, 7.6, 0.9, "Hand it to task B.  C0 can wait for B0 or B1 (Follows).  Try the oldest first.", fs=9.3)
arrow(ax, 5.0, 8.85, 5.0, 8.45)

# branch 1 (left)
xl, xr = 2.4, 7.6
arrow(ax, 4.0, 7.55, xl, 6.95, "1st: B0")
box(ax, xl, 6.5, 4.4, 0.9, "add (B0, C0)\nCHECK → not rejected", fc="#e3f2fd", ec=BLUE)
arrow(ax, xl, 6.05, xl, 5.6)
box(ax, xl, 5.0, 4.4, 1.2, "B0 now has the requirement: source A1 or later.\nB0 can wait for A0 or A1.  A0 does not meet it,\nA1 does → take A1.")
arrow(ax, xl, 4.4, xl, 3.95)
box(ax, xl, 3.5, 4.4, 0.9, "add (A1, B0)\nCHECK → not rejected", fc="#e3f2fd", ec=BLUE)
arrow(ax, xl, 3.05, xl, 2.6)
box(ax, xl, 1.95, 4.4, 1.3, "Every requirement served (B1 inherits A1).\nMinimal set 1:  (A1, B0), (B0, C0)\n→ exact scheduler", fc="#e8f5e9", ec=GREEN, lw=1.8)

# branch 2 (right)
arrow(ax, 6.0, 7.55, xr, 6.95, "2nd: B1")
box(ax, xr, 6.5, 4.4, 0.9, "add (B1, C0)\nCHECK → not rejected", fc="#e3f2fd", ec=BLUE)
arrow(ax, xr, 6.05, xr, 5.6)
box(ax, xr, 5.0, 4.4, 1.2, "B1 now has the requirement: source A1 or later.\nB0 is decided first.  It has no requirement:\nit takes the oldest job it can wait for, A0.")
arrow(ax, xr, 4.4, xr, 3.95)
box(ax, xr, 3.5, 4.4, 0.9, "add (A0, B0)\nCHECK → not rejected", fc="#e3f2fd", ec=BLUE)
arrow(ax, xr, 3.05, xr, 2.6)
box(ax, xr, 1.95, 4.4, 1.3, "Then B1: it can wait for A0, A1, A2; the oldest that\nmeets it is A1.  add (A1, B1), CHECK → not rejected.\nMinimal set 2:  (A0, B0), (A1, B1), (B1, C0)", fc="#e8f5e9", ec=GREEN, lw=1.8)

# what a rejection would do
box(ax, 5.0, 0.55, 9.4, 0.8,
    "If a CHECK had said \"certainly not\" (e.g. at (A1, B0)): the branch under B0 is dead, and a fresher choice for B0 would only be stronger\n"
    "→ back to C0's next choice, B1.   If every branch dies: no DA-guaranteed set is schedulable.",
    fc="#ffebee", ec=RED, lw=1.6, fs=9.0)

ax.text(0.1, 10.2, "GENERATE on the page-7 chain.  Blue = a JLD is added and the CHECK runs at once.  Green = a complete minimal DA-guaranteed set.",
        fontsize=10, ha="left", va="center")
ax.set_xlim(-0.1, 10.1)
ax.set_ylim(0.05, 10.6)
ax.axis("off")
fig.savefig(OUT / "generate_tree.png", dpi=170, bbox_inches="tight")
print("written", OUT / "generate_tree.png")
