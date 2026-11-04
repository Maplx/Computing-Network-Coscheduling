import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Circle

fig, axes = plt.subplots(2, 1, figsize=(11, 7.6))

def box(ax, x, y, text, w=1.1, h=0.7, alpha=1.0):
    ax.add_patch(FancyBboxPatch((x - w / 2, y - h / 2), w, h, boxstyle="round,pad=0.02,rounding_size=0.08",
                                fc="#dfe8f5", ec="#2b4c7e", lw=1.6, alpha=alpha))
    ax.text(x, y, text, ha="center", va="center", fontsize=10, alpha=alpha)

def es(ax, x, y, name, tasks, where="below", alpha=1.0):
    ax.add_patch(Circle((x, y), 0.42, fc="#fbe3c9", ec="#a0522d", lw=1.6, alpha=alpha))
    ax.text(x, y, name, ha="center", va="center", fontsize=11, weight="bold", alpha=alpha)
    if where == "below":
        ax.text(x, y - 0.55, tasks, ha="center", va="top", fontsize=9, alpha=alpha, color="#5a3a1a")
    else:
        ax.text(x, y + 0.55, tasks, ha="center", va="bottom", fontsize=9, alpha=alpha, color="#5a3a1a")

def link(ax, x1, y1, x2, y2, alpha=1.0):
    ax.plot([x1, x2], [y1, y2], color="#444444", lw=1.8, alpha=alpha, zorder=0)

def flow(ax, x1, x2, y, label, color, above=True):
    ax.annotate("", xy=(x2, y), xytext=(x1, y),
                arrowprops=dict(arrowstyle="-|>", color=color, lw=1.6, shrinkA=2, shrinkB=2))
    ax.text((x1 + x2) / 2, y + (0.08 if above else -0.08), label, ha="center",
            va="bottom" if above else "top", fontsize=9, color=color)

Y = 2.0
# ---------- panel A ----------
ax = axes[0]
ax.set_title("A. Current cabling: use only the ES1 \u2013 ES3 segment (switches .2 .4 .6 .8); ES2 and switches .1 .3 .5 .7 idle",
             fontsize=10.5, loc="left")
xs = {".1": 1.0, ".3": 2.3, ".5": 3.6, ".7": 4.9, ".8": 6.2, ".6": 7.5, ".4": 8.8, ".2": 10.1}
order = [".1", ".3", ".5", ".7", ".8", ".6", ".4", ".2"]
used = {".8", ".6", ".4", ".2"}
for a, b in zip(order, order[1:]):
    link(ax, xs[a], Y, xs[b], Y, alpha=1.0 if (a in used and b in used) else 0.25)
for s in order:
    box(ax, xs[s], Y, f"SW {s}", alpha=1.0 if s in used else 0.3)
link(ax, xs[".1"], Y + 0.35, xs[".1"], 3.1, alpha=0.25); es(ax, xs[".1"], 3.5, "ES2", "(idle)", alpha=0.3)
link(ax, xs[".2"], Y + 0.35, xs[".2"], 3.1); es(ax, xs[".2"], 3.5, "ES1", "dag  cruise  vs  pv", where="above")
link(ax, xs[".8"], Y - 0.35, xs[".8"], 0.95); es(ax, xs[".8"], 0.55, "ES3", "track  pred  ctrl  gate  sim")
flow(ax, xs[".2"] - 0.55, xs[".8"] + 0.55, 2.62, "f_obj (dag\u2192track) 2000 B,   f_traj (pv\u2192ctrl) 8100 B", "#1f6f3f", above=True)
flow(ax, xs[".8"] + 0.55, xs[".2"] - 0.55, 1.38, "f_pred (pred\u2192cruise) 5800 B,   f_odom (sim\u2192cruise) 2400 B", "#8b1a1a", above=False)
ax.text(0.3, -0.55, "track and pred move from ES2 to ES3; ES3 has three task cores, so they share cores with ctrl / gate / sim (CU contention is exercised).",
        fontsize=8.5, color="#333333")
ax.set_xlim(0.3, 10.9); ax.set_ylim(-0.8, 4.5); ax.axis("off")

# ---------- panel B ----------
ax = axes[1]
ax.set_title("B. One cable moved on site: ES2 on a free port of switch .4 \u2192 three ECUs on the same four switches",
             fontsize=10.5, loc="left")
xs = {".8": 2.2, ".6": 4.6, ".4": 7.0, ".2": 9.4}
for a, b in ((".8", ".6"), (".6", ".4"), (".4", ".2")):
    link(ax, xs[a], Y, xs[b], Y)
for s in xs:
    box(ax, xs[s], Y, f"SW {s}")
link(ax, xs[".2"], Y + 0.35, xs[".2"], 3.1); es(ax, xs[".2"], 3.5, "ES1", "dag  cruise  vs  pv", where="above")
link(ax, xs[".4"], Y + 0.35, xs[".4"], 3.1); es(ax, xs[".4"], 3.5, "ES2", "track  pred", where="above")
link(ax, xs[".8"], Y - 0.35, xs[".8"], 0.95); es(ax, xs[".8"], 0.55, "ES3", "ctrl  gate  sim")
flow(ax, xs[".2"] - 0.55, xs[".4"] + 0.55, 2.62, "f_obj ES1\u2192ES2 (2 switches)", "#1f6f3f", above=True)
flow(ax, xs[".4"] + 0.55, xs[".2"] - 0.55, 1.38, "f_pred ES2\u2192ES1 (2 switches)", "#8b1a1a", above=False)
flow(ax, xs[".2"] - 0.55, xs[".8"] + 0.55, 0.85, "f_traj ES1\u2192ES3 (4 switches)", "#1f6f3f", above=True)
flow(ax, xs[".8"] + 0.55, xs[".2"] - 0.55, 0.45, "f_odom ES3\u2192ES1 (4 switches)", "#8b1a1a", above=False)
ax.set_xlim(0.3, 10.9); ax.set_ylim(-0.8, 4.5); ax.axis("off")

plt.tight_layout()
plt.savefig("topology_4sw.png", dpi=160)
print("saved")
