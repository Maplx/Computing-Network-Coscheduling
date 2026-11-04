"""Generate the data-driven figures of the 10-28 deck from the deployed schedule big3i and run TBBIG3I_1:
  fig_gantt_big3i.tex       one hyperperiod of the compute schedule (11 cores) and the frame departures (3 paths)
  fig_results_big3i_a.tex   job chains within / outside the bound, lidar chains T, L, R (pgfplots, 24 rows)
  fig_results_big3i_b.tex   the same for the IMU / wheel-speed chains I, V (14 rows)
Sources: jld_pruning/cosynth/testbed_out/big3/deploy/big3i/tb.json and .../runs/TBBIG3I_1/analysis.txt.
Run from anywhere: python gen_figs.py"""
import json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
BIG3 = os.path.join(HERE, "..", "..", "..", "jld_pruning", "cosynth", "testbed_out", "big3")
DEP, RUN = os.environ.get("DEP", "big3iw6"), os.environ.get("RUN", "TBBIG3IW6_1")      # 10-28 evening: deployment big3iw6, run TBBIG3IW6_1
j = json.load(open(os.path.join(BIG3, "deploy", DEP, "tb.json")))
T, F, S = j["tasks"], j["flows"], j["sched_us"]
an = open(os.path.join(BIG3, "runs", RUN, "analysis.txt"), errors="replace").read()
NCYC = int(re.search(r"cycles analysed: \d+\.\.\d+ \((\d+)\)", an).group(1))


def tex(s):
    return s.replace("_", "\\_")


# ---------------------------------------------------------------- Gantt (TikZ): compute rows + network rows
# row order chosen so that every label drawn ABOVE a short box falls into a gap of the row above it
rows = [("es3:c4", "ES3 core 4"), ("es3:c5", "ES3 core 5"), ("es3:c2", "ES3 core 2"), ("es3:c3", "ES3 core 3"),
        ("es2:c6", "ES2 core 6"), ("es2:c4", "ES2 core 4"), ("es2:c1", "ES2 core 1"), ("es2:c5", "ES2 core 5"),
        ("es2:c3", "ES2 core 3"), ("es2:c2", "ES2 core 2"), ("es1:c1", "ES1 core 1"),
        ("net:es3>es2", "links ES3 $\\to$ ES2"), ("net:es2>es1", "links ES2 $\\to$ ES1"), ("net:>es3", "links $\\to$ ES3")]
HOSTFILL = {"es3": "green!25", "es2": "orange!28", "es1": "blue!20"}
PATHFILL = {"net:es3>es2": "blue!45", "net:es2>es1": "red!45", "net:>es3": "green!45!black!50"}
FLOWLABEL = {"f_rof_top_g_grid": "top cloud 3\\,MB", "f_occ_out_g_plan": "obstacles 1\\,MB", "f_g_grid_g_plan": "grid 92\\,KB"}
FLOWBELOW = {"f_g_grid_g_plan"}       # label under the box (the row below is free there)
NOLABEL = {"imu", "vvc", "gyro", "sf", "t2a"}          # 1-ms jobs of ES2 core 2: listed in the caption instead
ABOVE = {"dec_left", "dec_right", "g_lidarpost_left", "g_lidarpost_right"}   # 2-ms jobs: label above the box
X, Y, H = 0.15, 0.44, 0.16    # cm per ms, cm per row, half box height
ny = len(rows)
L = [f"% one hyperperiod of the synthesized schedule of deployment {DEP} (tb.json): jobs per core, frames per path; x in ms",
     "\\resizebox{\\textwidth}{!}{%",
     f"\\begin{{tikzpicture}}[font=\\scriptsize, x={X}cm, y={Y}cm]"]
for i, (cu, lab) in enumerate(rows):
    y = ny - 1 - i
    L.append(f"\\node[anchor=east, font=\\footnotesize] at (-1,{y}) {{{lab}}}; \\draw[gray!30] (0,{y}) -- (100,{y});")
L.append(f"\\draw[gray!60] (0,{ny - 1 + 0.6}) -- (0,-0.6); \\draw[gray!60] (100,{ny - 1 + 0.6}) -- (100,-0.6);")
L.append(f"\\foreach \\x in {{0,10,...,100}} {{\\draw[gray!45] (\\x,-0.6) -- (\\x,{ny - 1 + 0.6}); \\node[anchor=north, font=\\footnotesize] at (\\x,-0.6) {{\\x}};}}")
L.append(f"\\draw[gray!70, dashed] (-1,{ny - 1 - 10.5}) -- (101,{ny - 1 - 10.5});")   # between compute and network rows
L.append("\\node[anchor=north, font=\\footnotesize] at (50,-1.25) {time in the hyperperiod (ms), $H = 100$\\,ms};")
rowidx = {cu: ny - 1 - i for i, (cu, _) in enumerate(rows)}
for k, v in sorted(S.items(), key=lambda kv: kv[1]):
    if "@" in k:
        continue
    t = k.split(".")[0]
    y = rowidx[T[t]["cu"]]
    a, c = v / 1000, T[t]["C"] / 1000
    fill = HOSTFILL[T[t]["cu"].split(":")[0]]
    L.append(f"\\draw[fill={fill}, draw=black!60] ({a:g},{y}-{H}) rectangle ({a + c:g},{y}+{H});")
    if t in NOLABEL:
        continue
    if t in ABOVE:
        L.append(f"\\node[anchor=south, inner sep=0.4pt, font=\\tiny] at ({a + c / 2:g},{y}+{H}) {{{tex(t)}}};")
    else:
        L.append(f"\\node[inner sep=0.3pt, font=\\tiny] at ({a + c / 2:g},{y}) {{{tex(t)}}};")
for k, v in sorted(S.items(), key=lambda kv: kv[1]):
    if "@" not in k:
        continue
    fk, link = k.split("@")
    f = fk.split(".")[0]
    if link != F[f]["route"][0]:
        continue                     # draw the frame on its first link only
    r = "net:es3>es2" if link.startswith("es3>") else ("net:es2>es1" if F[f]["route"][-1] == "s2>es1" else "net:>es3")
    y = rowidx[r]
    a, ln = v / 1000, F[f]["length"] / 1000
    w = max(ln, 0.35)
    L.append(f"\\draw[fill={PATHFILL[r]}, draw=black!60] ({a:g},{y}-{H}) rectangle ({a + w:g},{y}+{H});")
    if f in FLOWLABEL:
        if ln >= 6:
            L.append(f"\\node[inner sep=0.3pt, font=\\tiny] at ({a + ln / 2:g},{y}) {{{FLOWLABEL[f]}}};")
        elif f in FLOWBELOW:
            L.append(f"\\node[anchor=north, inner sep=0.4pt, font=\\tiny] at ({a + w / 2:g},{y}-{H}) {{{FLOWLABEL[f]}}};")
        else:
            L.append(f"\\node[anchor=south, inner sep=0.4pt, font=\\tiny] at ({a + w / 2:g},{y}+{H}) {{{FLOWLABEL[f]}}};")
L.append("\\end{tikzpicture}}")
open(os.path.join(HERE, "fig_gantt_big3i.tex"), "w", newline="\n").write("\n".join(L) + "\n")

# ---------------------------------------------------------------- chain results (pgfplots), run TBBIG3I_1
ch = {}
for l in an.splitlines():
    m = re.match(r"\s+([A-Z][0-9]{2})\s+(\S+->\S+)\s+n=\s*(\d+)\s+min\s+([\d.]+)\s+med\s+([\d.]+)\s+p99\s+([\d.]+)"
                 r"\s+max\s+([\d.]+)\s+L\s+(\d+)\s+violations\s+(\d+)", l)
    if m and m.group(1) not in ch:
        ch[m.group(1)] = dict(n=int(m.group(3)), med=float(m.group(5)), mx=float(m.group(7)), L=int(m.group(8)), out=int(m.group(9)))
assert len(ch) == 38, len(ch)


# chain names on the slides: E1..E38 in the order T01..T08, L01..L08, R01..R08, I01..I07, V01..V07
ORDER = [f"T{i:02d}" for i in range(1, 9)] + [f"L{i:02d}" for i in range(1, 9)] + [f"R{i:02d}" for i in range(1, 9)] \
        + [f"I{i:02d}" for i in range(1, 8)] + [f"V{i:02d}" for i in range(1, 8)]
E = {c: f"E{i + 1}" for i, c in enumerate(ORDER)}

# ---------------------------------------------------------------- chain table (two columns of 19), from tb.json
cl = j["chains"] if isinstance(j["chains"], list) else [dict(name=k, **v) for k, v in j["chains"].items()]
cl = {c["name"]: c for c in cl}
ARROW = "$\\to$"
short = lambda t: t[2:] if t.startswith("g_") else t      # g_ prefixes dropped so that two columns fit the slide
rows_t = [E[c] + " & " + tex(ARROW.join(short(t) for t in cl[c]["tasks"])) + " & " + str(cl[c]["L"] // 1000) + " \\\\" for c in ORDER]
half = len(rows_t) // 2
tab = [f"% the 38 cause-effect chains of {DEP} (tb.json): name on the slides, tasks, bound L (ms)",
       "\\begin{tabular}{@{}l l r@{}}", "\\toprule", "chain & tasks & $L$ (ms) \\\\", "\\midrule"] + rows_t[:half] + ["\\bottomrule", "\\end{tabular}",
       "\\hfill",
       "\\begin{tabular}{@{}l l r@{}}", "\\toprule", "chain & tasks & $L$ (ms) \\\\", "\\midrule"] + rows_t[half:] + ["\\bottomrule", "\\end{tabular}"]
open(os.path.join(HERE, "fig_chains_big3i.tex"), "w", newline="\n").write("\n".join(tab) + "\n")


def panel(names, height, fname):
    # label of a row with violations = "n outside (x %)", written in white at the END of the blue part (nodes near coords with
    # anchor=east), i.e. inside the bar just left of the red part: no room needed to the right of the axis, and the label is
    # drawn with the plot, so it is on top of the bar (plain \node commands inside an axis are drawn BEFORE the bars)
    big = lambda c: ch[c]["out"] / ch[c]["n"] > 0.25        # short blue part: the label goes to the right of the bar
    inside = " ".join(f"({ch[c]['n'] - ch[c]['out']},{c}) [{ch[c]['out']} outside ({ch[c]['out'] / ch[c]['n'] * 100:.1f}\\,\\%)]"
                      if ch[c]["out"] and not big(c) else f"({ch[c]['n'] - ch[c]['out']},{c}) []" for c in names)
    outside = " ".join(f"({ch[c]['out']},{c}) [{ch[c]['out']} outside ({ch[c]['out'] / ch[c]['n'] * 100:.1f}\\,\\%)]" if big(c)
                       else f"({ch[c]['out']},{c}) []" for c in names)
    ticks = ",".join(f"{E[c]}\\,({ch[c]['L']})" for c in names)
    P = [f"% run {RUN}, chains {names[0]}..{names[-1]}: job chains (one per sink job, {NCYC} hyperperiods) within / outside the bound",
         "\\begin{tikzpicture}",
         f"\\begin{{axis}}[xbar stacked, bar width=4pt, width=6.6cm, height={height}cm, xmin=0, xmax={2 * NCYC}, clip=false,",
         "  y dir=reverse, ytick=data, symbolic y coords={" + ",".join(names) + "}, yticklabels={" + ticks + "},",
         "  enlarge y limits=0.04, xtick={0,100,...,400}, xlabel={job chains in the analysed window (one per sink job)},",
         "  tick label style={font=\\tiny}, label style={font=\\tiny}, axis line style={gray!60}, xmajorgrids, grid style={gray!20},",
         "  legend style={at={(0,1.01)}, anchor=south west, legend columns=2, font=\\tiny, draw=none, /tikz/every even column/.append style={column sep=4pt}},",
         "  legend image code/.code={\\draw[#1] (0cm,-0.08cm) rectangle (0.25cm,0.08cm);}]",
         "\\addplot[fill=blue!65, draw=none, nodes near coords, point meta=explicit symbolic,",
         "  every node near coord/.style={anchor=east, font=\\tiny, text=white, inner sep=0.5pt, xshift=-1pt}]",
         f"  coordinates {{{inside}}};",
         "\\addplot[fill=red!75!orange, draw=none, nodes near coords, point meta=explicit symbolic,",
         "  every node near coord/.style={anchor=east, font=\\tiny, text=white, inner sep=0.5pt, xshift=-1pt}]",
         f"  coordinates {{{outside}}};",
         "\\legend{within the bound ($\\mathrm{DA} \\le L$), outside the bound ($\\mathrm{DA} > L$)}",
         "\\end{axis}", "\\end{tikzpicture}"]
    open(os.path.join(HERE, fname), "w", newline="\n").write("\n".join(P) + "\n")


TLR = [f"T{i:02d}" for i in range(1, 9)] + [f"L{i:02d}" for i in range(1, 9)] + [f"R{i:02d}" for i in range(1, 9)]
IV = [f"I{i:02d}" for i in range(1, 8)] + [f"V{i:02d}" for i in range(1, 8)]
panel(TLR, 5.7, "fig_results_big3i_a.tex")
panel(IV, 3.7, "fig_results_big3i_b.tex")
zero = sorted(c for c in ch if ch[c]["out"] == 0)
print("chains with 0 outside:", len(zero), zero)
print("chains with outside > 0:", {c: (ch[c]["out"], round(ch[c]["out"] / ch[c]["n"] * 100, 1), ch[c]["mx"], ch[c]["L"]) for c in sorted(ch) if ch[c]["out"]})
print("wrote fig_gantt_big3i.tex, fig_results_big3i_a.tex, fig_results_big3i_b.tex, fig_chains_big3i.tex")
