"""Page 7 figure: the minimal DA-guaranteed JLD sets of a 3-task chain, with the network drawn.

Chain A (5) -> B (10) -> C (20), execution times 1, L = 18, hyperperiod 20.  A on ECU1, B on ECU2, C on ECU3;
both edges are flows of one frame per producer job, 1 ms per link, two links each (ECU -> SW -> ECU).
Left: the two minimal sets, each drawn as the earliest schedule that realizes it (jobs and frames).
Right: all 10 JLD sets ordered by freshness; green = DA-guaranteed (6), red box = minimal (2)."""
import itertools
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

OUT = Path(__file__).resolve().parent
H, W = 20, 1                       # hyperperiod, execution time / frame length
GREEN, RED, GREY, BLUE = "#2e7d32", "#c62828", "#9e9e9e", "#1565c0"


# ------------------------------------------------------------------ left: timelines
def task_row(ax, y, T, name, starts, used=()):
    """baseline, release arrows, one box per job at its start time."""
    ax.plot([-0.3, H + 0.3], [y, y], color="black", lw=1.4)
    for k in range(H // T + 1):
        ax.annotate("", xy=(k * T, y + 1.05), xytext=(k * T, y), arrowprops=dict(arrowstyle="->", lw=1.0))
    for k, s in enumerate(starts):
        fc = "#ffe0b2" if (name, k) in used else "white"
        ax.add_patch(Rectangle((s, y + 0.15), W, 0.75, fc=fc, ec="black", lw=1.2, zorder=3))
        ax.text(s + W / 2, y + 0.52, f"{name}{k}", ha="center", va="center", fontsize=8.5, zorder=4)


def link_row(ax, y, label, frames, used=()):
    """frames = {(flow, k): start}; a thin baseline and a box per frame."""
    ax.plot([-0.3, H + 0.3], [y, y], color=GREY, lw=1.0)
    ax.text(-0.5, y + 0.3, label, ha="right", va="center", fontsize=8.5, color="#424242")
    for (f, k), s in frames.items():
        fc = "#bbdefb" if (f, k) in used else "#eeeeee"
        ec = BLUE if (f, k) in used else GREY
        ax.add_patch(Rectangle((s, y + 0.08), W, 0.5, fc=fc, ec=ec, lw=1.0, zorder=3))
        ax.text(s + W / 2, y + 0.33, f"{f}{k}", ha="center", va="center", fontsize=7.5, zorder=4, color="#212121")


def jld_arrow(ax, x_from, y_from, x_to, y_to, text, tx, ty):
    ax.annotate("", xy=(x_to, y_to), xytext=(x_from, y_from), arrowprops=dict(arrowstyle="->", lw=1.6, color="black"))
    ax.text(tx, ty, text, fontsize=8.5, ha="left", va="center")


def choice(ax, title, sB, sC, jlds, notes=()):
    """sB: starts of B0, B1;  sC: start of C0;  jlds: list of (producer job, consumer job) pairs drawn."""
    yA, ya1, ya2, yB, yb1, yb2, yC = 9.0, 7.6, 6.7, 5.0, 3.6, 2.7, 1.0
    sA = [k * 5 for k in range(4)]
    a1 = {("a", k): sA[k] + W for k in range(4)}            # first link right after the producer job
    a2 = {("a", k): sA[k] + 2 * W for k in range(4)}        # second link after the first
    b1 = {("b", k): sB[k] + W for k in range(2)}
    b2 = {("b", k): sB[k] + 2 * W for k in range(2)}
    usedA = {("A", int(p[1])) for p, c in jlds if p[0] == "A"}
    usedB = {("B", int(p[1])) for p, c in jlds if p[0] == "B"} | {("B", int(c[1])) for p, c in jlds if c[0] == "B"}
    usedC = {("C", int(c[1])) for p, c in jlds if c[0] == "C"}
    used_a = {("a", int(p[1])) for p, c in jlds if p[0] == "A"}
    used_b = {("b", int(p[1])) for p, c in jlds if p[0] == "B"}
    task_row(ax, yA, 5, "A", sA, usedA)
    link_row(ax, ya1, "ECU1→SW", a1, used_a)
    link_row(ax, ya2, "SW→ECU2", a2, used_a)
    task_row(ax, yB, 10, "B", sB, usedB)
    link_row(ax, yb1, "ECU2→SW", b1, used_b)
    link_row(ax, yb2, "SW→ECU3", b2, used_b)
    task_row(ax, yC, 20, "C", [sC], usedC)
    ax.text(-0.5, yA + 0.5, "A (ECU1)", ha="right", va="center", fontsize=9)
    ax.text(-0.5, yB + 0.5, "B (ECU2)", ha="right", va="center", fontsize=9)
    ax.text(-0.5, yC + 0.5, "C (ECU3)", ha="right", va="center", fontsize=9)
    for p, c in jlds:                                      # arrow from the frame's arrival to the consumer's start
        k, l = int(p[1]), int(c[1])
        if p[0] == "A":
            x0, y0, x1, y1 = a2[("a", k)] + W, ya2 + 0.08, sB[l], yB + 0.9
        else:
            x0, y0, x1, y1 = b2[("b", k)] + W, yb2 + 0.08, sC, yC + 0.9
        ax.annotate("", xy=(x1, y1), xytext=(x0, y0), arrowprops=dict(arrowstyle="->", lw=1.6, color="black"))
    for x, y, text, ha in notes:
        ax.text(x, y, text, fontsize=8.5, ha=ha, va="center", color="#212121")
    ax.set_xlim(-3.2, H + 0.6)
    ax.set_ylim(-0.4, 10.6)
    ax.axis("off")
    ax.set_title(title, fontsize=10, loc="left")


fig = plt.figure(figsize=(17, 8.2))
gs = fig.add_gridspec(2, 2, width_ratios=[1.25, 1.0], wspace=0.04, hspace=0.18)

ax = fig.add_subplot(gs[0, 0])
choice(ax, "Choice 1:  (A1, B0), (B0, C0).   B1 inherits A1.\n"
           "Worst-case data age of C0: deadline of C0 − release of A1 = 20 − 5 = 15 < 18.",
       sB=[8, 10], sC=11, jlds=[("A1", "B0"), ("B0", "C0")],
       notes=[(19.3, 5.5, "a1 arrives at 8 → B0 at 8 (latest start 9)", "right"),
              (19.3, 1.5, "b0 arrives at 11 → C0 at 11", "right")])

ax = fig.add_subplot(gs[1, 0])
choice(ax, "Choice 2:  (A0, B0), (A1, B1), (B1, C0).\n"
           "Worst-case data age of C0: deadline of C0 − release of A1 = 20 − 5 = 15 < 18.",
       sB=[3, 10], sC=13, jlds=[("A0", "B0"), ("A1", "B1"), ("B1", "C0")],
       notes=[(5.2, 4.5, "a0 arrives at 3 → B0 at 3", "left"),
              (19.3, 4.5, "B1 released at 10, a1 arrived at 8 → B1 at 10", "right"),
              (19.3, 0.3, "b1 arrives at 13 → C0 at 13", "right")])

# ------------------------------------------------------------------ right: all JLD sets by freshness
# a set is written by what it guarantees: B0 after A?, B1 after A?, C0 after B?;  every job reads real data
# Follows from the table: B0 may wait for A0, A1;  B1 for A0, A1, A2 (a3 arrives at 18, B1 must start by 17 so that
# its own frame is delivered within the hyperperiod);  C0 for B0, B1.  Later jobs do not wait for older producers.
nodes = [(b0, b1, c0) for b0 in (0, 1) for b1 in range(b0, 3) for c0 in (0, 1)]
leq = lambda g, h: all(x <= y for x, y in zip(g, h))
source = lambda g: g[0] if g[2] == 0 else g[1]          # the A job that C0's data is guaranteed to come from
guaranteed = {g: source(g) >= 1 for g in nodes}          # C0 needs A1 or later
weakest = {g for g in nodes if guaranteed[g] and not any(h != g and leq(h, g) and guaranteed[h] for h in nodes)}
covers = [(g, h) for g in nodes for h in nodes if g != h and leq(g, h)
          and not any(k != g and k != h and leq(g, k) and leq(k, h) for k in nodes)]
rank = {g: sum(g) for g in nodes}
by_rank = defaultdict(list)
for g in nodes:
    by_rank[rank[g]].append(g)
pos = {}
for r, gs_ in by_rank.items():
    gs_.sort()
    for i, g in enumerate(gs_):
        pos[g] = ((i - (len(gs_) - 1) / 2) * 3.1, r)

ax = fig.add_subplot(gs[:, 1])
for g, h in covers:
    ax.plot([pos[g][0], pos[h][0]], [pos[g][1], pos[h][1]], color="#bdbdbd", lw=1.1, zorder=1)
for g in nodes:
    x, y = pos[g]
    fc = "#c8e6c9" if guaranteed[g] else "#eeeeee"
    ec, lw = (RED, 3.0) if g in weakest else ((GREEN, 1.6) if guaranteed[g] else (GREY, 1.2))
    ax.add_patch(Rectangle((x - 1.35, y - 0.36), 2.7, 0.72, fc=fc, ec=ec, lw=lw, zorder=2))
    ax.text(x, y, f"B0 after A{g[0]}\nB1 after A{g[1]}\nC0 after B{g[2]}", ha="center", va="center", fontsize=7.6, zorder=3)
ax.annotate("", xy=(-7.2, 5.4), xytext=(-7.2, -0.4), arrowprops=dict(arrowstyle="->", lw=1.6))
ax.text(-8.0, 2.5, "fresher", rotation=90, ha="center", va="center", fontsize=10)
ax.set_xlim(-8.7, 8.0)
ax.set_ylim(-0.8, 5.8)
ax.axis("off")
ax.set_title(f"All {len(nodes)} JLD sets of this chain.  Higher = fresher data.\n"
             f"Green: DA-guaranteed ({sum(guaranteed.values())}).   Red box: the {len(weakest)} minimal DA-guaranteed sets = choice 1 and choice 2.",
             fontsize=10, loc="left")

fig.suptitle("Chain A (5) → B (10) → C (20), execution time 1, L = 18.   A, B, C on three ECUs, one frame per job, 1 ms per link.   "
             "Arrows: the job waits for the frame.", fontsize=11, x=0.01, ha="left")
fig.savefig(OUT / "minimal_net.png", dpi=170, bbox_inches="tight")
print("written", OUT / "minimal_net.png", "| nodes", len(nodes), "guaranteed", sum(guaranteed.values()), "minimal", sorted(weakest))
