"""The check on the running example, shown as ORDERS instead of time bars: for each shared link and after each added
JLD, which frames are known to be sent before which, and which pairs are still open.  All orders come from the checker."""
import itertools
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "jld_pruning" / "cosynth"))
import tsn_merge as M
import tsn_merge_example as E

COLOR = {"f": "#3b6fb6", "g": "#e08a1e", "h": "#4a9d5b"}
LINKS = ["S1>S2", "S2>S3", "S3>E4"]
STEPS = [(None, "no JLD yet"), (("f", 0, 0), "+ (A0, B0)"), (("h", 0, 0), "+ (E0, F0)"), (("g", 0, 0), "+ (C0, D0)")]
RULE_COL = {"flow": "#9e9e9e", "rule1": "#2e7d32", "rule2": "#1565c0", "time": "#424242"}

inst = E.instance()
tr = []
c = M.Checker(inst, trace=tr)
origin = {}          # (a, b) -> which rule recorded "a before b"


def name(row):
    return row.split("@")[0].replace(".", "")


def snapshot():
    """per link: rows, known orders with their origin, open pairs, and the earliest start of every frame."""
    for ev in tr:                                   # where did every recorded order come from
        if ev[0] == "always":
            origin.setdefault((ev[2], ev[3]), "rule1")
        elif ev[0] == "first":
            origin.setdefault((ev[1], ev[2]), "rule2")
    out = {}
    for link in LINKS:
        rows = sorted((x for x in c.tb.est if x.endswith("@" + link)), key=lambda x: (c.tb.est[x], x))
        known, open_ = {}, []
        for a, b in itertools.combinations(rows, 2):
            for x, y in ((a, b), (b, a)):
                fx, fy = x.split(".")[0], y.split(".")[0]
                if fx == fy and x < y:
                    known[(x, y)] = "flow"
                elif (x, y) in c.decided:
                    known[(x, y)] = origin.get((x, y), "rule2")           # copied along the shared path
                elif c.tb.est[y] + c.tb.dur[y] > c.tb.lst[x]:               # y first is impossible by the times alone
                    known.setdefault((x, y), "time")
            if (a, b) not in known and (b, a) not in known:
                open_.append((a, b))
        out[link] = dict(rows=rows, known=known, open=open_, est={x: c.tb.est[x] for x in rows})
    return out


snaps = []
for jld, title in STEPS:
    if jld:
        c.add_jld(*jld)
    ok = c.run()
    snaps.append((title, ok, snapshot()))
for title, ok, snap in snaps:
    print(title, "not rejected" if ok else "REJECTED")
    for link in LINKS:
        d = snap[link]
        print("   ", E.LINK_NAME[link], "| known:", ", ".join(f"{name(a)}<{name(b)}[{o}]" for (a, b), o in sorted(d["known"].items())),
              "| open:", ", ".join(f"{name(a)}?{name(b)}" for a, b in d["open"]), "| earliest:", {name(x): v for x, v in d["est"].items()})

NOTE = ["Rule 2(a): f0 surely reaches SW1 before g1,\nso f0 before g1 on all three ports.\nRule 1 on SW2>SW3: h0 before g1.",
        "Nothing new.",
        "Rule 1 on SW3>ECU4: h0 before g1,\nand g1 cannot start there before 17.",
        "Rule 1 on SW1>SW2: g0 before f0;\nRule 2(b) copies it to all three ports.\nQueue 0 is now g0, f0, g1."]

def draw_cell(ax, d, red=None):
    """frames of one link left to right in an order that respects the known orders; arrows = known, dashed = open."""
    rows, pos, placed = list(d["rows"]), {}, []
    while rows:
        x = next(r for r in rows if not any((y, r) in d["known"] for y in rows if y != r))
        placed.append(x)
        rows.remove(x)
    for i, x in enumerate(placed):
        pos[x] = i * 1.5
        ax.add_patch(FancyBboxPatch((pos[x] - 0.42, -0.26), 0.84, 0.52, boxstyle="round,pad=0.02,rounding_size=0.08",
                                    fc=COLOR[x[0]], ec="#c62828" if x == red else "black", lw=3.0 if x == red else 1.0, zorder=3))
        ax.text(pos[x], 0, name(x), ha="center", va="center", color="white", fontsize=11, fontweight="bold", zorder=4)
    for (a, b), o in d["known"].items():            # only the orders not implied by two others
        if any((a, m) in d["known"] and (m, b) in d["known"] for m in placed if m not in (a, b)):
            continue
        span = (pos[b] - pos[a]) / 1.5
        near = span == 1
        ax.add_patch(FancyArrowPatch((pos[a] + (0.44 if near else 0.15), 0.0 if near else 0.28), (pos[b] - (0.44 if near else 0.15), 0.0 if near else 0.28),
                                     connectionstyle=f"arc3,rad={0 if near else -0.45}", arrowstyle="-|>", mutation_scale=13, lw=2.0,
                                     color=RULE_COL[o], zorder=2))
    for a, b in d["open"]:
        x0, x1 = sorted((pos[a], pos[b]))
        ax.add_patch(FancyArrowPatch((x0 + 0.1, -0.3), (x1 - 0.1, -0.3), connectionstyle="arc3,rad=0.5", arrowstyle="-",
                                     lw=1.2, ls=(0, (3, 3)), color="#c62828", zorder=1))
        ax.text((x0 + x1) / 2, -0.62 - 0.12 * (x1 - x0), "?", ha="center", va="center", color="#c62828", fontsize=10)
    ax.set_xlim(-0.8, 5.3)
    ax.set_ylim(-1.35, 1.15)
    ax.axis("off")


ncol = len(snaps) + 1
fig, axes = plt.subplots(len(LINKS), ncol, figsize=(20, 7.6))
for ci, (title, ok, snap) in enumerate(snaps):
    for ri, link in enumerate(LINKS):
        ax = axes[ri][ci]
        draw_cell(ax, snap[link])
        if ci == 0:
            ax.text(-0.75, 1.0, E.LINK_NAME[link], fontsize=11, fontweight="bold", ha="left", va="center")
        if ri == 0:
            ax.set_title(title, fontsize=12.5, fontweight="bold", pad=14)
        if ri == len(LINKS) - 1:
            ax.text(2.2, -1.5, NOTE[ci], fontsize=9.6, ha="center", va="top")
# last column: the bound of C -> D is tightened to 20, D1 needs C1, the JLD (C1, D1) is rejected
last = snaps[-1][2]
g1 = next(x for x in last["S3>E4"]["rows"] if name(x) == "g1")
ok5 = c.add_jld("g", 1, 1) and c.run()
print("+ (C1, D1):", "not rejected" if ok5 else "REJECTED", "| g1 earliest on SW3>ECU4 before adding it:", last["S3>E4"]["est"][g1])
for ri, link in enumerate(LINKS):
    ax = axes[ri][ncol - 1]
    draw_cell(ax, last[link], red=g1 if link == "S3>E4" else None)
    if ri == 0:
        ax.set_title("+ (C1, D1)", fontsize=12.5, fontweight="bold", pad=14, color="#c62828")
    if ri == len(LINKS) - 1:
        ax.text(2.2, -1.5, "New JLD: D1 waits for g1 (the frame of C1).\n"
                "On this link g1 is sent after f0 and after h0.\n"
                "f0 and h0 start at 10 at the earliest and take\n"
                "3 + 4, so g1 starts at 17 and arrives at 18.\n"
                "D1 (deadline 20, runs 3) must start by 17.\n"
                "18 > 17: REJECTED, certainly not schedulable.",
                fontsize=9.6, ha="center", va="top", color="#c62828")
handles = [plt.Line2D([0], [0], color=RULE_COL["flow"], lw=2, label="same flow, frames in order"),
           plt.Line2D([0], [0], color=RULE_COL["rule2"], lw=2, label="Rule 2: order in the queue (FIFO)"),
           plt.Line2D([0], [0], color=RULE_COL["rule1"], lw=2, label="Rule 1: holds in every order that fits on this link"),
           plt.Line2D([0], [0], color=RULE_COL["time"], lw=2, label="the time windows alone"),
           plt.Line2D([0], [0], color="#c62828", lw=1.2, ls=(0, (3, 3)), label="? still open: both orders fit")]
fig.legend(handles=handles, loc="lower center", ncol=5, fontsize=9.8, frameon=False, bbox_to_anchor=(0.5, -0.03))
fig.suptitle("The check on the example, as orders: an arrow x → y means \"x is sent before y on this link\".  One column per added JLD.",
             fontsize=12, x=0.01, ha="left", y=1.0)
fig.subplots_adjust(hspace=0.15, wspace=0.05, bottom=0.2, top=0.9)
fig.savefig(HERE / "check_orders.png", dpi=170, bbox_inches="tight")
print("written", HERE / "check_orders.png")
