"""Flowchart of the construction (one procedure, branching included)."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Polygon
from pathlib import Path

OUT = Path(__file__).resolve().parent
fig, ax = plt.subplots(figsize=(15, 9.4))
ax.set_xlim(0, 15)
ax.set_ylim(0, 9.4)
ax.axis("off")

GREY, YEL, BLUE, GRN, RED = "#eeeeee", "#fff8e1", "#e3f2fd", "#c8e6c9", "#fdecea"


def box(x, y, w, h, text, fc="white", fs=9.4, sub=None, align="left"):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.12",
                                fc=fc, ec="black", lw=1.3, zorder=2))
    if align == "center":
        ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fs, zorder=3, linespacing=1.35)
    elif sub:
        ax.text(x + 0.16, y + h - 0.1, text, ha="left", va="top", fontsize=fs, zorder=3, linespacing=1.35)
        ax.text(x + w - 0.14, y + 0.09, sub, ha="right", va="bottom", fontsize=8.4, style="italic",
                color="#555555", zorder=3)
    else:
        ax.text(x + 0.16, y + h / 2, text, ha="left", va="center", fontsize=fs, zorder=3, linespacing=1.35)


def diamond(x, y, w, h, text, fs=9.4):
    ax.add_patch(Polygon([(x, y + h / 2), (x + w / 2, y + h), (x + w, y + h / 2), (x + w / 2, y)],
                         closed=True, fc="white", ec="black", lw=1.3, zorder=2))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fs, zorder=3)


def arrow(x0, y0, x1, y1, text=None, tx=None, ty=None, color="black", lw=1.4, ls="-"):
    ax.annotate("", xy=(x1, y1), xytext=(x0, y0),
                arrowprops=dict(arrowstyle="->", lw=lw, color=color, ls=ls, shrinkA=0, shrinkB=0), zorder=1)
    if text:
        ax.text(tx, ty, text, fontsize=8.8, ha="center", va="center", color=color,
                bbox=dict(fc="white", ec="none", pad=1.0), zorder=4)


CX, W = 0.4, 6.6
MX = CX + W / 2
# ---- 1 input --------------------------------------------------------------------
box(CX, 8.5, W, 0.8, "Input:  per consumer job its allowed producers (oldest → freshest);\n"
                     "the bound L of every chain", fc=GREY)
# ---- 2 start --------------------------------------------------------------------
box(CX, 7.35, W, 0.95, "Start:  JLD$_G$ empty;  demand table = sink jobs only:\n"
                       "“source ≥ θ”,  θ = ⌊(d(sink) − L) / T$_{source}$⌋ + 1",
    fc=GREY, sub="O(#sink jobs)")
arrow(MX, 8.5, MX, 8.3)
# ---- 3 next job -----------------------------------------------------------------
box(CX, 6.4, W, 0.7, "Take the next consumer job\n"
                     "(tasks sinks → sources;  on an edge, oldest job first)")
arrow(MX, 7.35, MX, 7.1)
# ---- 4 compute S ----------------------------------------------------------------
box(CX, 5.6, W, 0.55, "Compute its allowed choices S   (three cases → right)", fc=YEL)
ax.text(CX + W - 0.14, 5.69, "O(w · #chains)", ha="right", va="bottom", fontsize=8.4,
        style="italic", color="#555555", zorder=3)
arrow(MX, 6.4, MX, 6.15)
# ---- 5 S empty? -----------------------------------------------------------------
diamond(MX - 1.3, 4.65, 2.6, 0.7, "S empty?")
arrow(MX, 5.6, MX, 5.35)
box(CX + W - 1.75, 4.7, 1.75, 0.6, "dead end: back to\nthe previous job", fc=RED, fs=8.6, align="center")
arrow(MX + 1.3, 5.0, CX + W - 1.75, 5.0, "yes", MX + 1.5, 5.2)
# ---- 6 branch -------------------------------------------------------------------
box(CX, 3.2, W, 1.2, "For each p ∈ S   (|S| > 1 = branch; each branch continues on its own):\n"
                     "   set the precedence of this job to p\n"
                     "   move the job’s demand onto p  (p must now have source ≥ that index;\n"
                     "   if p already has a demand for the same source task, keep the fresher)", fc=YEL,
    sub="one complete branch: O(J · w · #chains)")
arrow(MX, 4.65, MX, 4.4, "no", MX + 0.3, 4.53)
# ---- 7 all assigned? ------------------------------------------------------------
diamond(MX - 1.5, 2.35, 3.0, 0.75, "all jobs assigned?")
arrow(MX, 3.2, MX, 3.1)
lx = CX - 0.22
ax.plot([MX - 1.5, lx, lx], [2.725, 2.725, 6.75], color="black", lw=1.4)
arrow(lx, 6.75, CX, 6.75)
ax.text(lx + 0.4, 2.9, "no", fontsize=8.8, ha="center", va="center", bbox=dict(fc="white", ec="none", pad=1.0))
# ---- 8 candidate -----------------------------------------------------------------
box(MX - 1.2, 1.6, 2.4, 0.5, "one candidate JLD$_G$", fc=BLUE, fs=9.2, align="center")
arrow(MX, 2.35, MX, 2.1, "yes", MX + 0.35, 2.23)
# ---- 9 final check --------------------------------------------------------------
box(CX, 0.1, W, 1.25, "Final check of every candidate:\n"
                      "forward pass → each sink’s true source;  keep iff every demand holds\n"
                      "and any one precedence made one step staler breaks a demand", fc=BLUE,
    sub="O(J · #chains) per candidate")
arrow(MX, 1.6, MX, 1.35, "all candidates", MX + 0.85, 1.48)

# ---- right: the three cases ---------------------------------------------------------
RX, RW = 7.6, 7.2
ax.text(RX, 9.15, "Allowed choices S of the current consumer job", fontsize=10.5, va="center", weight="bold")
box(RX, 7.6, RW, 1.25,
    "Case 1 — the job has no demand\n"
    "S = { the oldest legal producer }\n"
    "(legal = in its list, and not older than the previous job’s precedence)", fc=YEL)
box(RX, 6.05, RW, 1.25,
    "Case 2 — the producer task is the chain’s source task\n"
    "S = { the oldest legal producer with index ≥ demand }\n"
    "(none → S empty)", fc=YEL)
box(RX, 3.6, RW, 2.2,
    "Case 3 — otherwise\n"
    "S = every producer p that is (i) legal, and\n"
    "   (ii)  p can still reach the demand   (its freshest possible source ≥ demand)\n"
    "   (iii) the producer just before p would NOT reach the demand on its own\n"
    "         (else that older one suffices and p could not be minimal)\n"
    "Only here can |S| > 1  →  this is where the branches come from", fc=YEL)
arrow(CX + W, 5.875, RX, 5.875, lw=1.2, ls="--", color="#777777")
# ---- output + cost summary ----------------------------------------------------------
box(RX, 0.1, RW, 1.05,
    "Total O(K · J · w · #chains),   K = #candidates ≥ #minimal safe\n"
    "J = #consumer jobs,  w = max #allowed producers per consumer job (≈ T$_c$/T$_p$ + 2)", fc=GRN)
fig.savefig(OUT / "slide_algo_flow.png", dpi=180, bbox_inches="tight")
print("written")
