"""Page 9 figure: GENERATE with the CHECK inside, as short pseudocode.  Code on the left, plain-word comments on the right."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

OUT = Path(__file__).resolve().parent
BLUE, GREY = "#1565c0", "#616161"

# (code, comment, style)
LINES = [
    ("Input   chains E = (τ1 → … → τn), each with its bound L;  Follows(e, l) for every", "", "head"),
    ("        edge e and consumer job l;  the timing table without JLDs", "", "head"),
    ("Output  OUT = the minimal DA-guaranteed JLD sets that CHECK does not reject", "", "head"),
    ("", "", ""),
    ("Ψ ← ∅;   OUT ← ∅", "Ψ = the one JLD set being built;  OUT collects the finished ones", ""),
    ("for each chain E, for each job l of its sink task τn:  req(l) ← θ(l)", "the requirement of a sink job (page 5)", ""),
    ("JOBS ← empty list", "the order in which the consumer jobs are decided", ""),
    ("for each chain E = (τ1 → … → τn):", "", ""),
    ("    for q = n, n−1, …, 2:", "sink task first, down to τ2 (τ1 has no consumer job)", ""),
    ("        for l = 0, 1, …, last:", "oldest job first", ""),
    ("            append the job τq,l to JOBS", "τq,l = the l-th job of task τq, e.g. τB,0 = B0", ""),
    ("SEARCH(1)", "start with the first job in JOBS", ""),
    ("", "", ""),
    ("SEARCH(i)", "i = position in JOBS", "head"),
    ("    i > |JOBS|:  add a copy of Ψ to OUT;  return", "Ψ is complete: one minimal DA-guaranteed set", ""),
    ("    j ← JOBS[i]", "", ""),
    ("    for each p in CHOICES(j), oldest first:", "one branch per p: all start from the same Ψ", ""),
    ("        add the JLD (p, j) to Ψ", "unless an earlier job of j's task already covers it", ""),
    ("        CHECK(Ψ);  rejected:  remove it;  return", "this branch is dead; a fresher p is stronger, dead too", "chk"),
    ("        req(p) ← max(req(p), req(j))", "pass the requirement of j on to p", ""),
    ("        SEARCH(i + 1)", "", ""),
    ("        remove (p, j) from Ψ;  give p its old req back", "back to the Ψ of before, then the next p", ""),
    ("    no p left:  return", "the search ends only when SEARCH(1) returns", ""),
    ("", "", ""),
    ("CHOICES(j) = among the producer jobs that j may wait for (Follows),", "", "head"),
    ("             not older than what the previous job of j's task waits for:", "later jobs never wait for older data", "head"),
    ("    j has no req               ->  the oldest one", "it still reads real data", ""),
    ("    the producer is the source ->  the oldest one with index ≥ req(j)", "none: dead end", ""),
    ("    otherwise                  ->  each one that can still reach req(j),", "several choices only here:", ""),
    ("                                   unless the one before it already", "this is where branches come from", ""),
    ("                                   reaches req(j) with no new JLD", "(then the older one is enough)", ""),
]

fig, ax = plt.subplots(figsize=(14, 10.2))
y = 0.98
for code, comment, style in LINES:
    color = BLUE if style == "chk" else (GREY if style == "note" else "black")
    weight = "bold" if style == "head" else "normal"
    ax.text(0.0, y, code, fontsize=11, family="monospace", va="top", color=color, fontweight=weight,
            style="italic" if style == "note" else "normal")
    if comment:
        ax.text(0.615, y, comment, fontsize=10.5, va="top", color=BLUE if style == "chk" else GREY, style="italic")
    y -= 0.0357
ax.set_xlim(0, 1)
ax.set_ylim(0, 1)
ax.axis("off")
fig.savefig(OUT / "generate_pseudocode.png", dpi=170, bbox_inches="tight")
print("written", OUT / "generate_pseudocode.png")
