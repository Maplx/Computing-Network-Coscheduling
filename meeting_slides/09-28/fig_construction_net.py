"""The construction on the extended chain A -> N -> B -> C (A 5, B 10, C 20, WCET 1, L = 18),
gated hop to ECU2: gate every 5 ms at offset 4, frame 1 ms (N_k arrives at 5, 10, 15, 20).
Candidate lists: B0 {N0} (N1 arrives 10 > latest start 9), B1 {N0, N1, N2}, C0 {B0, B1}, N_k {A_k}.
Only one branch survives; the result is the single minimal safe JLD_G that the GCL keeps."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from pathlib import Path

OUT = Path(__file__).resolve().parent
H = 20
GATES = [4, 9, 14, 19]
PUR, RED, GRY, BLU = "#8e44ad", "#c0392b", "#888888", "#5b7fa6"


def row(ax, y, T, name, w=1.4):
    ax.plot([-0.3, H + 0.3], [y, y], color="black", lw=1.3)
    for k in range(H // T + 1):
        ax.annotate("", xy=(k * T, y + 1.15), xytext=(k * T, y), arrowprops=dict(arrowstyle="->", lw=1.0))
    p = {}
    for k in range(H // T):
        x0 = k * T + 0.25
        ax.add_patch(Rectangle((x0, y + 0.18), w, 0.78, fc="white", ec="black", lw=1.1, zorder=3))
        ax.text(x0 + w / 2, y + 0.57, f"{name}{k}", ha="center", va="center", fontsize=8.8, zorder=4)
        p[k] = x0 + w / 2
    return p


def gates(ax, y):
    ax.plot([-0.3, H + 0.3], [y, y], color="black", lw=1.3)
    p = {}
    for k, g in enumerate(GATES):
        ax.add_patch(Rectangle((g, y + 0.1), 1, 0.95, fc="#dfe9f5", ec=BLU, lw=1.0, zorder=2))
        ax.add_patch(Rectangle((g, y + 0.18), 1, 0.78, fc="white", ec="black", lw=1.1, zorder=3))
        ax.text(g + 0.5, y + 0.57, f"N{k}", ha="center", va="center", fontsize=8.2, zorder=4)
        p[k] = g + 0.5
    return p


def tag(ax, x, y, text):
    ax.text(x, y, text, ha="left", va="center", fontsize=8.2, color=PUR,
            bbox=dict(boxstyle="round,pad=0.22", fc="white", ec=PUR, lw=1.0), zorder=5)


def panel(ax, title, c0=None, b=None, new=(), tags=None, note=None, fixed=False):
    yA, yN, yB, yC = 8.6, 5.9, 3.2, 0.5
    pa = row(ax, yA, 5, "A")
    pn = gates(ax, yN)
    pb = row(ax, yB, 10, "B", w=1.6)
    pc = row(ax, yC, 20, "C", w=1.6)
    ax.text(-0.5, yA + 0.57, "A (ECU1)", ha="right", va="center", fontsize=8.3)
    ax.text(-0.5, yN + 0.57, "N: gate to ECU2\narrives 5, 10, 15, 20", ha="right", va="center", fontsize=8.3)
    ax.text(-0.5, yB + 0.57, "B (ECU2)", ha="right", va="center", fontsize=8.3)
    ax.text(-0.5, yC + 0.57, "C (ECU2)", ha="right", va="center", fontsize=8.3)
    if fixed:
        for k in range(4):
            col = RED if f"N{k}" in new else BLU
            ax.annotate("", xy=(pn[k], yN + 1.05), xytext=(pa[k] + 0.4, yA + 0.18),
                        arrowprops=dict(arrowstyle="->", lw=1.2 if col == RED else 0.9, color=col))
        ax.text(0.2, yN + 1.35, "fixed: N$_k$ after A$_k$", fontsize=8.2, color=BLU)
    if c0 is not None:
        col = RED if "C0" in new else "black"
        ax.annotate("", xy=(pb[c0], yB + 0.18), xytext=(pc[0], yC + 0.96), arrowprops=dict(arrowstyle="->", lw=1.6, color=col))
        ax.text((pc[0] + pb[c0]) / 2 + 1.2, yC + 1.55, f"C0 after B{c0}", fontsize=8.8, color=col)
    for j, i in (b or {}).items():
        col = RED if f"B{j}" in new else "black"
        ax.annotate("", xy=(pn[i], yN + 0.18), xytext=(pb[j], yB + 0.96), arrowprops=dict(arrowstyle="->", lw=1.6, color=col))
        ax.text(pb[j] + (2.4 if j == 0 else 1.3), yB + (1.15 if j == 0 else 1.9), f"B{j} after N{i}", fontsize=8.8, color=col)
    pos = {"C0": (pc[0] + 1.0, yC + 0.57), "B0": (pb[0] + 1.0, yB + 0.57), "B1": (pb[1] + 1.0, yB + 0.57),
           "N1": (pn[1] + 0.7, yN + 0.57)}
    for job, text in (tags or {}).items():
        tag(ax, pos[job][0], pos[job][1], text)
    ax.set_xlim(-0.6, 20.8)
    ax.set_ylim(-2.6 if note else -0.4, 10.2)
    ax.axis("off")
    ax.set_title(title, fontsize=9.6, loc="left")
    if note:
        ax.text(10, -0.75, note, ha="center", va="top", fontsize=8.8)


fig, axes = plt.subplots(3, 1, figsize=(12.5, 13.0), gridspec_kw=dict(height_ratios=[0.95, 1.0, 1.15], hspace=0.5))

panel(axes[0], "Start.  Candidate lists (releases, deadlines, gates):  B0 {N0}   (N1 arrives at 10, B0 must start by 9),   "
               "B1 {N0, N1, N2},   C0 {B0, B1},   N$_k$ {A$_k$}.\n"
               "Only the sink job C0 has a demand:  source ≥ A1   (θ = ⌊(20 − 18)/5⌋ + 1 = 1)",
      tags={"C0": "demand: source ≥ A1"})

panel(axes[1], "Step 1, job C0 (case 3).   B0 is NOT allowed: its only frame N0 carries A0 < A1, it cannot reach the demand.   "
               "B1 is allowed (N2 could carry A2; B0 alone stays at A0).\n"
               "One branch:  C0 after B1;  the demand moves onto B1.       "
               "(compute-only lists would also open the branch C0 after B0 — it has no feasible schedule)",
      c0=1, new=("C0",), tags={"B1": "demand: source ≥ A1"})

panel(axes[2], "Step 2, edge N → B.   B0 has no demand (case 1): oldest → N0.   "
               "B1 has the demand (case 3): N1 reaches A1 and N0 alone does not → N1;  N2 excluded (N1 already reaches).\n"
               "Step 3, edge A → N (case 2, one candidate each): N$_k$ after A$_k$;  N1 carries A1 ≥ A1 ✓",
      c0=1, b={0: 0, 1: 1}, new=("B0", "B1", "N1"), fixed=True,
      note="Candidate:  B0 after N0,  B1 after N1,  C0 after B1.   Check: C0's source = A1 ≥ A1 ✓;  "
           "C0 one step staler (B0) → source A0 ✗;  B1 one step staler (N0) → A0 ✗;  B0 cannot move.\n"
           "⇒ the single minimal safe JLD$_G$ on this GCL — the red box of the previous slides.")

fig.suptitle("The construction on the extended chain A → N → B → C (periods 5 / 10 / 20, WCET 1, L = 18, gate every 5 ms at offset 4):  "
             "1 candidate built, minimal safe and realizable", fontsize=10.5, y=0.995)
fig.savefig(OUT / "construction_net.png", dpi=180, bbox_inches="tight")
print("written")
