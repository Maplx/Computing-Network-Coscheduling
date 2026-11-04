"""The three schedules of the FIFO counterexample (setup in fig_fifo_setup.py).

Same JLD_G {B0 after N^A_{2,0}, D0 after N^C_{2,0}}, same compute table A [0,1], C [1,4] on CU1.
  fifo_generic.png  : link = plain resource, any ready frame in any order  -> feasible
  fifo_f_first.png  : TSN, one FIFO queue, f enqueued first                 -> D misses
  fifo_g_first.png  : TSN, one FIFO queue, g enqueued first                 -> B misses
  fifo_schedules.png: the three stacked.
The other compute order (C before A) makes A end at 4 at the earliest, so f (3 + 3 ms of wire) arrives at 10 > 9
on ANY network: swapping the compute order does not help.
"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from pathlib import Path

OUT = Path(__file__).resolve().parent
BLUE, ORANGE, RED, GREEN = "#5b7fa6", "#e67e22", "#c0392b", "#2e7d32"
ROWS = ["CU1 (ECU1)", "link ECU1→SW1", "queue at SW1\n(port → ECU2)", "link SW1→ECU2", "CU2 (ECU2)"]
SP = 1.3
Y = {name: 4 * SP - i * SP for i, name in enumerate(ROWS)}
H = 0.62
T0, T1 = -0.2, 13.2
DUE = [(7, ORANGE, "g due 7\n= d(D) − C(D)"), (9, BLUE, "f due 9\n= d(B) − C(B)")]
CU1 = [("A", 0, 1, BLUE), ("C", 1, 4, ORANGE)]


def bar(ax, y, t0, t1, color, label, *, fill=True, dashed=False, text_color="black", fs=8.5, h=H):
    if t1 <= t0:
        return
    ax.add_patch(Rectangle((t0, y - h / 2), t1 - t0, h, fc=color if fill else "white",
                           ec=color if (fill or dashed) else "black", lw=1.3, ls="--" if dashed else "-", zorder=3))
    ax.text((t0 + t1) / 2, y, label, ha="center", va="center", fontsize=fs, color=text_color, zorder=4)


def queue_mark(ax, y, t0, t1, color, label):
    """time a frame spends inside the FIFO queue (enqueue -> dequeue); zero wait = a tick."""
    if t1 > t0:
        ax.add_patch(Rectangle((t0, y - H / 2), t1 - t0, H, fc="white", ec=color, lw=1.3, hatch="////", zorder=3))
        ax.text((t0 + t1) / 2, y, label, ha="center", va="center", fontsize=8, color=color, zorder=4,
                bbox=dict(boxstyle="round,pad=0.12", fc="white", ec="none"))
    else:
        ax.plot([t0, t0], [y - H / 2, y + H / 2], color=color, lw=2.2, zorder=3)
        ax.text(t0 + 0.12, y, label, ha="left", va="center", fontsize=7.5, color=color, zorder=4)


def arrival(ax, t, ok, label, level):
    y_from, y_to = Y[ROWS[3]] - H / 2, Y[ROWS[4]] + H / 2
    col = GREEN if ok else RED
    ax.annotate("", xy=(t, y_to + 0.02), xytext=(t, y_from - 0.02), arrowprops=dict(arrowstyle="->", lw=1.4, color=col))
    ax.text(t + 0.08, y_to + (0.62 if level else 0.22) * (y_from - y_to), label, ha="left", va="center",
            fontsize=8, color=col, fontweight="bold")


def panel(ax, title, spec, verdict, verdict_color, note):
    rows = [r for r in ROWS if not (spec.get("noqueue") and r == ROWS[2])]
    for name in rows:
        ax.plot([T0, T1], [Y[name], Y[name]], color="#cccccc", lw=0.8, zorder=1)
        ax.text(T0 - 0.15, Y[name], name, ha="right", va="center", fontsize=8.5)
    for t in range(0, 14):
        ax.plot([t, t], [-0.45, 4 * SP + 0.5], color="#eeeeee", lw=0.6, zorder=0)
        ax.text(t, -0.95, str(t), ha="center", va="top", fontsize=7.5, color="#666666")
    for (lab, t0, t1, col) in spec.get("cu1", CU1):
        bar(ax, Y[ROWS[0]], t0, t1, col, lab, fill=False)
    for (lab, t0, t1, col, held) in spec["l1"]:
        if held:
            bar(ax, Y[ROWS[1]] + 0.5, t0, t1, col, lab, fill=False, dashed=True, text_color=col, fs=7.5, h=H * 0.5)
        else:
            bar(ax, Y[ROWS[1]], t0, t1, col, lab)
    if spec.get("noqueue"):
        for (lab, t0, t1, col) in spec["queue"]:
            bar(ax, Y[ROWS[3]] + 0.5, t0, t1, col, lab, fill=False, dashed=True, text_color=col, fs=7.5, h=H * 0.5)
    else:
        for (lab, t0, t1, col) in spec["queue"]:
            queue_mark(ax, Y[ROWS[2]], t0, t1, col, lab)
    ends = [t1 for (_, _, t1, _, _) in spec["l2"]]
    for (lab, t0, t1, col, due) in spec["l2"]:
        bar(ax, Y[ROWS[3]], t0, t1, col, lab)
        close = any(abs(t1 - e) < 2.5 for e in ends if e != t1)
        arrival(ax, t1, t1 <= due, f"{lab.split()[0]} arrives {t1} ({'≤' if t1 <= due else '>'} {due})",
                level=1 if (lab.startswith("g") or not close) else 0)
    for (t, col, lab) in DUE:
        ax.plot([t, t], [Y[ROWS[4]] - H / 2 - 0.05, Y[ROWS[3]] + H / 2 + 0.05], color=col, lw=1.2, ls=":", zorder=2)
        ax.text(t, Y[ROWS[4]] - H / 2 - 0.1, lab, ha="center", va="top", fontsize=7.5, color=col)
    for (lab, t0, t1, col, ok) in spec["cu2"]:
        bar(ax, Y[ROWS[4]], t0, t1, col, lab, fill=False, dashed=not ok, text_color=RED if not ok else "black")
    ax.set_xlim(T0 - 2.6, T1 + 0.4)
    ax.set_ylim(-1.85, 4 * SP + 1.25)
    ax.axis("off")
    ax.text(T0 - 2.6, 4 * SP + 1.15, title, ha="left", va="top", fontsize=10.5, fontweight="bold")
    ax.text(T1 + 0.35, 4 * SP + 0.85, verdict, ha="right", va="center", fontsize=11, fontweight="bold", color=verdict_color)
    ax.text((T0 + T1) / 2 - 1.2, -1.4, note, ha="center", va="top", fontsize=8.5, color="#333333")


PANELS = {
    "fifo_generic": (
        "(a)  Generic network: the link is a plain resource, any ready frame may be sent in any order",
        dict(l1=[("f (3 ms)", 1, 4, BLUE, False), ("g", 4, 5, ORANGE, False)],
             queue=[("f waits at SW1 4→6", 4, 6, BLUE)], noqueue=True,
             l2=[("g", 5, 6, ORANGE, 7), ("f (3 ms)", 6, 9, BLUE, 9)],
             cu2=[("D", 6, 9, ORANGE, True), ("B", 9, 10, BLUE, True)]),
        "feasible", GREEN,
        "f reaches SW1 at 4 and is held until 6; g reaches SW1 at 5 and is sent first (g overtakes f inside the switch).  Both consumers meet their deadline."),
    "fifo_f_first": (
        "(b)  TSN, one FIFO queue, f enqueued first",
        dict(l1=[("f (3 ms)", 1, 4, BLUE, False), ("g", 4, 5, ORANGE, False)],
             queue=[("f", 4, 4, BLUE), ("g waits 5→7 (behind f)", 5, 7, ORANGE)],
             l2=[("f (3 ms)", 4, 7, BLUE, 9), ("g", 7, 8, ORANGE, 7)],
             cu2=[("D [8,11] ends after d=10", 8, 11, ORANGE, False)]),
        "D misses", RED,
        "f is at the head of the queue: when the gate opens, f goes first.  Closing the gate to hold f would hold g as well.  g arrives at 8, D cannot finish by 10."),
    "fifo_g_first": (
        "(c)  TSN, one FIFO queue, g enqueued first (f held at ECU1 until g has left link 1)",
        dict(l1=[("f held at ECU1 1→5", 1, 5, BLUE, True), ("g", 4, 5, ORANGE, False), ("f (3 ms)", 5, 8, BLUE, False)],
             queue=[("g", 5, 5, ORANGE), ("f", 8, 8, BLUE)],
             l2=[("g", 5, 6, ORANGE, 7), ("f (3 ms)", 8, 11, BLUE, 9)],
             cu2=[("D", 6, 9, ORANGE, True), ("B [11,12]\n> d=10", 11, 12, BLUE, False)]),
        "B misses", RED,
        "The only other FIFO order.  g is ready at 4, so f can enter the queue after g only by leaving ECU1 at 5; f then arrives at 11.\n"
        "Other compute order (C before A): A ends at 4 at the earliest and f arrives at 10 > 9 on ANY network.  No compute table helps."),
}

# separate files
for name, (title, spec, verdict, vcol, note) in PANELS.items():
    fig, ax = plt.subplots(figsize=(14, 4.6))
    panel(ax, title, spec, verdict, vcol, note)
    fig.savefig(OUT / f"{name}.png", dpi=170, bbox_inches="tight")
    plt.close(fig)
    print("written", OUT / f"{name}.png")

# combined
fig, axes = plt.subplots(3, 1, figsize=(14, 13.5))
fig.subplots_adjust(hspace=0.35, top=0.93, bottom=0.02, left=0.02, right=0.99)
for ax, (title, spec, verdict, vcol, note) in zip(axes, PANELS.values()):
    panel(ax, title, spec, verdict, vcol, note)
fig.suptitle("Same JLD$_G$ = {B$_0$ after $N^A_{2,0}$ (frame f),  D$_0$ after $N^C_{2,0}$ (frame g)},  same compute table A [0,1], C [1,4] on CU1.\n"
             "f is 3 ms on the wire and must arrive by 9; g is 1 ms and must arrive by 7.  Links carry nothing else.  "
             "Feasible on a generic network; on TSN with one FIFO queue both possible orders fail.",
             fontsize=10.5, y=0.985)
fig.savefig(OUT / "fifo_schedules.png", dpi=170, bbox_inches="tight")
print("written", OUT / "fifo_schedules.png")
