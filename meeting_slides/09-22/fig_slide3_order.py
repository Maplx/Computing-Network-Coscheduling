"""Slide 3 figure: the freshness order, the three classes, and why only minimal safe JLDs matter."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon, FancyArrowPatch
from pathlib import Path

OUT = Path(__file__).resolve().parent

fig, ax = plt.subplots(figsize=(9.5, 6.2))
ax.set_xlim(0, 10)
ax.set_ylim(0, 10)
ax.axis("off")

# the set of all JLDs of one instance: a diamond, freshness increases upwards
diamond = [(5, 9.3), (9.2, 5), (5, 0.7), (0.8, 5)]
ax.add_patch(Polygon(diamond, closed=True, fc="#f4f4f4", ec="black", lw=1.6))
ax.text(5, 9.65, "freshest JLD", ha="center", va="bottom", fontsize=11)
ax.text(5, 0.35, "stalest JLD", ha="center", va="top", fontsize=11)
ax.annotate("", xy=(0.3, 8.6), xytext=(0.3, 1.4), arrowprops=dict(arrowstyle="->", lw=1.6))
ax.text(0.15, 5, "fresher reads", rotation=90, ha="right", va="center", fontsize=11)

# latency-safe: upward closed (top part of the diamond above a jagged boundary)
safe_boundary = [(1.9, 6.1), (2.9, 5.2), (3.9, 6.3), (4.9, 5.1), (5.9, 6.2), (6.9, 5.0), (7.9, 6.0), (8.4, 5.8)]
safe = [(5, 9.3)] + [(9.2, 5)] + [(8.4, 5.8)] + safe_boundary[::-1] + [(1.9, 6.1), (1.9, 6.1), (0.8, 5)]
safe = [(5, 9.3), (9.2, 5), (8.4, 5.8)] + safe_boundary[::-1][1:] + [(0.8, 5)]
ax.add_patch(Polygon(safe, closed=True, fc="#c8e6c9", ec="none", alpha=0.95))
ax.text(5, 7.8, "latency-safe JLDs\n(bound holds under EVERY deadline-feasible schedule)\nfresher reads keep safety",
        ha="center", va="center", fontsize=10.5)

# schedulable: downward closed (bottom part below another jagged boundary)
sched_boundary = [(1.4, 4.6), (2.6, 5.7), (3.8, 4.4), (5.0, 6.6), (6.2, 4.6), (7.4, 5.6), (8.6, 4.5)]
sched = [(0.8, 5)] + sched_boundary + [(9.2, 5), (5, 0.7)]
ax.add_patch(Polygon(sched, closed=True, fc="#bbdefb", ec="none", alpha=0.75))
ax.text(5, 2.6, "schedulable JLDs\n(a deadline-feasible schedule exists: CUs + GCL)\nstaler reads keep schedulability",
        ha="center", va="center", fontsize=10.5)

# minimal safe JLDs: dots on the lower boundary of the safe region
mins = [(2.9, 5.2), (4.9, 5.1), (6.9, 5.0)]
for x, y in mins:
    ax.plot(x, y, "o", ms=10, mfc="#c0392b", mec="black", zorder=5)
ax.text(8.55, 5.95, "minimal safe JLDs:\nsafe, and one step staler\nbreaks safety", ha="left", va="center", fontsize=10)
ax.annotate("", xy=(7.05, 5.05), xytext=(8.5, 5.9), arrowprops=dict(arrowstyle="->", lw=1.2))

# a safe & schedulable JLD and the descent to a minimal one
ax.plot(5.0, 6.2, "s", ms=9, mfc="#ffd54f", mec="black", zorder=5)
ax.text(5.25, 6.55, "some safe & schedulable JLD", fontsize=10, ha="left")
ax.add_patch(FancyArrowPatch((5.0, 6.05), (4.95, 5.25), arrowstyle="->", lw=2, color="#c0392b", zorder=6))
ax.text(3.15, 5.75, "make reads staler:\nstill safe, still schedulable", fontsize=9.5, ha="right", va="center", color="#c0392b")

ax.set_title("If any safe JLD is schedulable, a minimal safe JLD is schedulable.\n"
             "So only the minimal safe JLDs need a schedulability check.", fontsize=12)
fig.tight_layout()
fig.savefig(OUT / "slide3_order.png", dpi=180)
print("written")
