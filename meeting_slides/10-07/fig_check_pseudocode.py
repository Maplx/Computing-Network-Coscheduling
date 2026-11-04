"""Page 10 figure: CHECK as short pseudocode.  Code on the left, plain-word comments on the right."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

OUT = Path(__file__).resolve().parent
BLUE, GREY = "#1565c0", "#616161"

# (code, comment, style)
LINES = [
    ("CHECK(Ψ)", "", "head"),
    ("Input   for every job, and for every frame on every link of its route:  its earliest and latest start;", "", "head"),
    ("        the relations \"y starts after x finishes\" known so far:  jobs of one task in order, a frame after its", "", "head"),
    ("        producer job, hop after hop, frames of one flow in order, the JLDs of Ψ but the newest, orders found by the rules", "", "head"),
    ("Output  \"certainly not schedulable\"  or  \"not rejected\"", "", "head"),
    ("", "", ""),
    ("add the relation of the newest JLD (p, j):  j starts after the frame of p finishes its last hop", "", ""),
    ("                                            (local edge: after p finishes)", "", ""),
    ("PROPAGATE", "", ""),
    ("some earliest > latest:  return \"certainly not\"", "", "chk"),
    ("repeat:", "", ""),
    ("    changed ← false", "", ""),
    ("    for each link (and each CU, with jobs instead of frames):", "RULE 1", "rule"),
    ("        ORDERS ← every order in which the frames on this link can be sent one after another,", "", ""),
    ("                 each starting between its earliest and its latest, respecting the known relations", "", ""),
    ("        ORDERS empty:  return \"certainly not\"", "", "chk"),
    ("        for each frame x on the link:  earliest(x) ← min over ORDERS;  latest(x) ← max over ORDERS", "", ""),
    ("        for each x, y with x before y in every order:  add the relation \"y starts after x finishes\"", "", ""),
    ("        something changed:  changed ← true;  PROPAGATE", "", ""),
    ("    for each two frames x, y of different flows in the same queue:", "RULE 2", "rule"),
    ("        (a) latest arrival of x at the first shared switch < earliest arrival of y:", "x is surely queued first", ""),
    ("                add \"y after x\" on the first shared port", "", ""),
    ("        (b) \"y after x\" known on one shared port:", "", ""),
    ("                add it on every shared port, and \"y arrives no earlier than x\" at that switch", "", ""),
    ("        (c) x and y enter that switch over the same link:", "", ""),
    ("                \"y after x\" on that link  ⇔  \"y after x\" in the queue;  add the one that is missing", "", ""),
    ("        something added:  changed ← true;  PROPAGATE", "", ""),
    ("    some earliest > latest:  return \"certainly not\"", "", "chk"),
    ("until not changed", "", ""),
    ("return \"not rejected\"", "not \"schedulable\": the exact scheduler still runs on Ψ", "chk"),
    ("", "", ""),
    ("PROPAGATE:  repeat until nothing changes, for every relation \"y starts after x finishes\":", "", "head"),
    ("            earliest(y) ← max(earliest(y), earliest(x) + length(x));   latest(x) ← min(latest(x), latest(y) − length(x))", "", ""),
    ("            length = execution time of a job, transmission time of a frame", "", "note"),
]

fig, ax = plt.subplots(figsize=(16, 11.7))
y = 0.985
for code, comment, style in LINES:
    color = BLUE if style == "chk" else (GREY if style == "note" else "black")
    weight = "bold" if style in ("head", "rule") else "normal"
    ax.text(0.0, y, code, fontsize=10.4, family="monospace", va="top", color=color, fontweight=weight,
            style="italic" if style == "note" else "normal")
    if comment:
        ax.text(0.665, y, comment, fontsize=10, va="top", color=GREY, style="italic", fontweight="bold" if style == "rule" else "normal")
    y -= 0.0303
ax.set_xlim(0, 1)
ax.set_ylim(0, 1)
ax.axis("off")
fig.savefig(OUT / "check_pseudocode.png", dpi=170, bbox_inches="tight")
print("written", OUT / "check_pseudocode.png")
