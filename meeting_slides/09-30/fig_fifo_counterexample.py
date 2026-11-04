"""Why the same JLD_G is realizable on a generic network but not on TSN with one queue.

Hardware: ECU1 (CU1) -> link l1 -> SW1 -> link l2 -> ECU2 (CU2).  Links otherwise idle.
Tasks (period 10, one period): A on CU1 (C=1), D on CU1 (C=3); B on CU2 (C=1, d=10), E on CU2 (C=3, d=10).  All deadlines = period = 10.
Frames: f = A0's data, 3 ms on the wire; g = D0's data, 1 ms.  Same PCP => same queue.
JLD_G: B0 after N^A_0 (f must arrive by 9), E0 after N^D_0 (g must arrive by 7).
"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from pathlib import Path

OUT = Path(__file__).resolve().parent
BLUE, ORANGE, RED, GREEN, GREY = "#5b7fa6", "#e67e22", "#c0392b", "#2e7d32", "#9e9e9e"
ROWS = ["CU1 (ECU1)", "link ECU1→SW1", "queue at SW1\n(port → ECU2)", "link SW1→ECU2", "CU2 (ECU2)"]
SP = 1.3
Y = {name: 4 * SP - i * SP for i, name in enumerate(ROWS)}   # row centre lines
H = 0.62
T0, T1 = -0.2, 11.6


def bar(ax, y, t0, t1, color, label, *, fill=True, dashed=False, hatch=None, text_color="black", fs=8.5, h=H):
    if t1 <= t0:
        return
    fc = color if fill else "white"
    ec = color if (fill or dashed) else "black"
    ax.add_patch(Rectangle((t0, y - h / 2), t1 - t0, h, fc=fc if fill else "white", ec=ec,
                           lw=1.3, ls="--" if dashed else "-", hatch=hatch, alpha=0.95 if fill else 1, zorder=3))
    ax.text((t0 + t1) / 2, y, label, ha="center", va="center", fontsize=fs, color=text_color, zorder=4)


def queue_bar(ax, y, t0, t1, color, label, h=H, above=False):
    """time a frame spends waiting inside the switch queue (enqueue -> dequeue)."""
    if t1 > t0:
        ax.add_patch(Rectangle((t0, y - h / 2), t1 - t0, h, fc="white", ec=color, lw=1.3, hatch="////", zorder=3))
        ax.text((t0 + t1) / 2, y, label, ha="center", va="center", fontsize=8, color=color, zorder=4,
                bbox=dict(boxstyle="round,pad=0.12", fc="white", ec="none"))
    else:                                                   # zero wait: enters and leaves at once
        ax.plot([t0, t0], [y - h / 2, y + h / 2], color=color, lw=2.2, zorder=3)
        if above:
            ax.text(t0, y + h / 2 + 0.05, label + " (no wait)", ha="center", va="bottom", fontsize=7.5, color=color, zorder=4)
        else:
            ax.text(t0 + 0.12, y, label, ha="left", va="center", fontsize=7.5, color=color, zorder=4)


def arrival(ax, t, color, ok, label, level):
    """frame leaves link l2 at t: arrow down to CU2 + arrival stamp (level 0 = lower, 1 = upper)."""
    y_from, y_to = Y[ROWS[3]] - H / 2, Y[ROWS[4]] + H / 2
    ax.annotate("", xy=(t, y_to + 0.02), xytext=(t, y_from - 0.02),
                arrowprops=dict(arrowstyle="->", lw=1.4, color=GREEN if ok else RED))
    yl = y_to + (0.62 if level else 0.22) * (y_from - y_to)
    ax.text(t + 0.08, yl, label, ha="left", va="center", fontsize=8,
            color=GREEN if ok else RED, fontweight="bold")


def frame(ax, title, spec, verdict, verdict_color, note):
    rows = [r for r in ROWS if not (spec.get("noqueue") and r == ROWS[2])]
    for name in rows:
        ax.plot([T0, T1], [Y[name], Y[name]], color="#cccccc", lw=0.8, zorder=1)
        ax.text(T0 - 0.15, Y[name], name, ha="right", va="center", fontsize=8.5)
    for t in range(0, 12):
        ax.plot([t, t], [-0.45, 4 * SP + 0.5], color="#eeeeee", lw=0.6, zorder=0)
        ax.text(t, -0.95, str(t), ha="center", va="top", fontsize=7.5, color="#666666")
    # compute jobs on CU1 (same in every panel)
    for (lab, t0, t1, col) in spec.get("cu1", [("A", 0, 1, BLUE), ("D", 1, 4, ORANGE)]):
        bar(ax, Y[ROWS[0]], t0, t1, col, lab, fill=False)
    # link 1
    for (lab, t0, t1, col, held) in spec["l1"]:
        if held:
            bar(ax, Y[ROWS[1]] + 0.5, t0, t1, col, lab, fill=False, dashed=True, text_color=col, fs=7.5, h=H * 0.5)
        else:
            bar(ax, Y[ROWS[1]], t0, t1, col, lab)
    # queue
    if spec.get("noqueue"):                                 # generic network: frames just wait at the switch
        for (lab, t0, t1, col) in spec["queue"]:
            if t1 > t0:
                bar(ax, Y[ROWS[3]] + 0.5, t0, t1, col, lab, fill=False, dashed=True, text_color=col, fs=7.5, h=H * 0.5)
    elif "queues2" in spec:                                 # two queues: two half-height lanes
        yq = Y[ROWS[2]]
        for (lane_lab, entries, dy) in spec["queues2"]:
            ax.text(T1 + 0.05, yq + dy, lane_lab, ha="left", va="center", fontsize=7.5)
            for (lab, t0, t1, col) in entries:
                queue_bar(ax, yq + dy, t0, t1, col, lab, h=H * 0.45)
    else:
        for (lab, t0, t1, col) in spec["queue"]:
            queue_bar(ax, Y[ROWS[2]], t0, t1, col, lab, above=(t1 <= t0 and spec.get("zero_above", False)))
    # link 2 + arrivals
    for (lab, t0, t1, col, due) in spec["l2"]:
        bar(ax, Y[ROWS[3]], t0, t1, col, lab)
        arrival(ax, t1, col, t1 <= due, f"{lab.split()[0]} arrives {t1} ({'≤' if t1 <= due else '>'} {due})",
                level=1 if lab.startswith("g") else 0)
    # due lines
    for (t, col, lab) in spec["due"]:
        ax.plot([t, t], [Y[ROWS[4]] - H / 2 - 0.05, Y[ROWS[3]] + H / 2 + 0.05], color=col, lw=1.2, ls=":", zorder=2)
        ax.text(t, Y[ROWS[4]] - H / 2 - 0.1, lab, ha="center", va="top", fontsize=7.5, color=col)
    # CU2 jobs
    for (lab, t0, t1, col, ok) in spec["cu2"]:
        bar(ax, Y[ROWS[4]], t0, t1, col, lab, fill=False, dashed=not ok, text_color=RED if not ok else "black")
    ax.set_xlim(T0 - 2.6, T1 + 1.2)
    ax.set_ylim(-1.75, 4 * SP + 1.25)
    ax.axis("off")
    ax.text(T0 - 2.6, 4 * SP + 1.15, title, ha="left", va="top", fontsize=10, fontweight="bold")
    ax.text(T1 + 1.15, 4 * SP + 0.85, verdict, ha="right", va="center", fontsize=10.5, fontweight="bold", color=verdict_color)
    ax.text((T0 + T1) / 2 - 1.2, -1.35, note, ha="center", va="top", fontsize=8.3, color="#333333")


fig, axes = plt.subplots(2, 2, figsize=(17, 11.6))
fig.subplots_adjust(hspace=0.32, wspace=0.12, top=0.85, bottom=0.03, left=0.02, right=0.99)

DUE = [(7, ORANGE, "g due 7\n= d(E) − C(E)"), (9, BLUE, "f due 9\n= d(B) − C(B)")]

# (a) generic network --------------------------------------------------------------------
frame(axes[0, 0], "(a)  Generic network (link = plain resource, no queue): any ready frame, any order",
      dict(l1=[("f (3 ms)", 1, 4, BLUE, False), ("g", 4, 5, ORANGE, False)],
           queue=[("f waits at SW1 4→6", 4, 6, BLUE)], noqueue=True,
           l2=[("g", 5, 6, ORANGE, 7), ("f (3 ms)", 6, 9, BLUE, 9)],
           due=DUE,
           cu2=[("E", 6, 9, ORANGE, True), ("B", 9, 10, BLUE, True)]),
      "feasible", GREEN,
      "A first.  f reaches SW1 at 4 but is held until 6; g reaches SW1 at 5 and is sent first (g overtakes f inside the switch).")

# (b) TSN one queue, A first ---------------------------------------------------------------
frame(axes[0, 1], "(b)  TSN, ONE queue, A first: f is enqueued first",
      dict(l1=[("f (3 ms)", 1, 4, BLUE, False), ("g", 4, 5, ORANGE, False)],
           queue=[("f", 4, 4, BLUE), ("g waits 5→7 (behind f)", 5, 7, ORANGE)],
           l2=[("f (3 ms)", 4, 7, BLUE, 9), ("g", 7, 8, ORANGE, 7)],
           due=DUE,
           cu2=[("E [8,11] > d=10", 8, 11, ORANGE, False)]),
      "E misses", RED,
      "FIFO: f is at the head of the queue, so when the gate opens f goes first; closing the gate would hold g too.\n"
      "Other FIFO order with A first (g first): f must wait at ECU1 until g has left link 1, f on link 1 [5,8], arrives 11 > 9.")

# (c) TSN one queue, D first ---------------------------------------------------------------
frame(axes[1, 0], "(c)  TSN, ONE queue, D first (the other compute order): g is enqueued first",
      dict(cu1=[("D", 0, 3, ORANGE), ("A", 3, 4, BLUE)],
           l1=[("g", 3, 4, ORANGE, False), ("f (3 ms)", 4, 7, BLUE, False)],
           queue=[("g", 4, 4, ORANGE), ("f", 7, 7, BLUE)],
           l2=[("g", 4, 5, ORANGE, 7), ("f (3 ms)", 7, 10, BLUE, 9)],
           due=DUE,
           cu2=[("E", 5, 8, ORANGE, True), ("B [10,11] > d=10", 10, 11, BLUE, False)]),
      "B misses", RED,
      "D first: A ends at 4 at the earliest, f then needs 3 + 3 ms of wire and arrives at 10 > 9.\n"
      "This order is dead on EVERY network model (generic too), so swapping the compute order does not help.")

# (d) TSN two queues ----------------------------------------------------------------------
frame(axes[1, 1], "(d)  TSN, TWO queues (different PCP), A first: GCL opens q_g at 5, q_f at 6",
      dict(l1=[("f (3 ms)", 1, 4, BLUE, False), ("g", 4, 5, ORANGE, False)],
           queues2=[("q_f", [("f waits 4→6 (gate closed)", 4, 6, BLUE)], +0.22),
                    ("q_g", [("g", 5, 5, ORANGE)], -0.22)],
           l2=[("g", 5, 6, ORANGE, 7), ("f (3 ms)", 6, 9, BLUE, 9)],
           due=DUE,
           cu2=[("E", 6, 9, ORANGE, True), ("B", 9, 10, BLUE, True)]),
      "feasible", GREEN,
      "Same order as (a).  Overtaking is possible only because f and g sit in different queues: the GCL picks a queue, never a frame.")

fig.suptitle("Same JLD$_G$ = {B$_0$ after A$_0$'s frame f,  E$_0$ after D$_0$'s frame g}.   A (C=1) and D (C=3) share CU1, both released at 0, deadlines 10.\n"
             "f is 3 ms on the wire, g is 1 ms; f must arrive by 9 (B: C=1, d=10), g by 7 (E: C=3, d=10); links carry nothing else.\n"
             "Realizable on a generic network (a) and with two queues (d).  With ONE queue no compute table works: A first gives the two FIFO orders of (b), D first (c) is dead everywhere.",
             fontsize=10.5, y=0.99)
fig.savefig(OUT / "fifo_counterexample.png", dpi=170, bbox_inches="tight")
print("written", OUT / "fifo_counterexample.png")
